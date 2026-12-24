import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  AlertCircle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  RefreshCw,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import type { PlatformRecord } from './PlatformWorklists'

type ReportRecord = PlatformRecord & {
  report_id?: string | null
  fields?: Record<string, unknown> | null
  missing?: string[] | null
  confidence?: number | null
  status?: string | null
  method?: string | null
  error?: string | null
}

type SourceSpan = {
  section: string
  polarity: string
  certainty: string
  documentId: string
  page: number | null
  start: number
  end: number
  measurements: Array<[number, number]>
  extractionMethod: string | null
}

type SourcePage = {
  number: number | null
  start: number
  end: number
  text: string
}

type SpanReadResult = {
  spans: SourceSpan[]
  unavailableEntries: number
  supplied: boolean
}

type TextState =
  | { status: 'loading' }
  | { status: 'ready'; text: string }
  | { status: 'error'; message: string }
  | { status: 'unavailable' }

type Props = {
  record: ReportRecord
  loadText: (itemId: string) => Promise<string>
  onBack: () => void
  canDownloadOriginal: boolean
  onDownloadOriginal: () => void
}

const PAGE_SEPARATOR = '\n\f\n'
const FIELD_LABELS: Record<string, string> = {
  study_id: 'Study identifier',
  accession: 'Accession',
  study_uid: 'Study UID',
  study_date: 'Study date',
  modality: 'Modality',
  classification: 'Classification field as extracted',
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function stringValue(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function numberValue(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function readSpans(fields: Record<string, unknown> | null): SpanReadResult {
  const raw = fields?.source_spans
  if (raw === undefined || raw === null) return { spans: [], unavailableEntries: 0, supplied: false }
  if (!Array.isArray(raw)) return { spans: [], unavailableEntries: 1, supplied: true }
  const spans: SourceSpan[] = []
  let unavailableEntries = 0
  for (const entry of raw) {
    if (!isObject(entry)) {
      unavailableEntries += 1
      continue
    }
    const section = stringValue(entry.section)
    const documentId = stringValue(entry.document_id)
    const start = numberValue(entry.start)
    const end = numberValue(entry.end)
    const page = numberValue(entry.page)
    const measurements: Array<[number, number]> = []
    if (Array.isArray(entry.measurements)) {
      for (const value of entry.measurements) {
        if (!Array.isArray(value) || value.length !== 2) {
          unavailableEntries += 1
          continue
        }
        const first = numberValue(value[0])
        const last = numberValue(value[1])
        if (first === null || last === null || first >= last) {
          unavailableEntries += 1
          continue
        }
        measurements.push([first, last])
      }
    } else if (entry.measurements !== undefined && entry.measurements !== null) {
      unavailableEntries += 1
    }
    const invalidPage =
      entry.page !== undefined &&
      entry.page !== null &&
      (page === null || !Number.isInteger(page) || page < 1)
    if (
      !section ||
      !documentId ||
      start === null ||
      end === null ||
      !Number.isInteger(start) ||
      !Number.isInteger(end) ||
      start >= end ||
      invalidPage
    ) {
      unavailableEntries += 1
      continue
    }
    spans.push({
      section,
      polarity: stringValue(entry.polarity) ?? 'unspecified',
      certainty: stringValue(entry.certainty) ?? 'unspecified',
      documentId,
      page,
      start,
      end,
      measurements,
      extractionMethod: stringValue(entry.extraction_method),
    })
  }
  return { spans, unavailableEntries, supplied: true }
}

function codePointLength(text: string) {
  return Array.from(text).length
}

function codePointIndex(text: string, offset: number): number | null {
  if (!Number.isInteger(offset) || offset < 0) return null
  let codePoints = 0
  let stringIndex = 0
  for (const character of text) {
    if (codePoints === offset) return stringIndex
    stringIndex += character.length
    codePoints += 1
  }
  return codePoints === offset ? stringIndex : null
}

function codePointOffsets(text: string): Uint32Array {
  let length = 0
  for (const _character of text) length += 1
  const offsets = new Uint32Array(length + 1)
  let codePoint = 0
  let stringIndex = 0
  for (const character of text) {
    offsets[codePoint] = stringIndex
    stringIndex += character.length
    codePoint += 1
  }
  offsets[codePoint] = stringIndex
  return offsets
}

function sourcePages(text: string, pdf: boolean): SourcePage[] {
  if (!pdf) return [{ number: null, start: 0, end: codePointLength(text), text }]
  let start = 0
  return text.split(PAGE_SEPARATOR).map((pageText, index, pages) => {
    const pageLength = codePointLength(pageText)
    const page = { number: index + 1, start, end: start + pageLength, text: pageText }
    if (index < pages.length - 1) start = page.end + codePointLength(PAGE_SEPARATOR)
    return page
  })
}

function exactExcerpt(text: string, offsets: Uint32Array, start: number, end: number): string | null {
  if (
    !Number.isInteger(start) ||
    !Number.isInteger(end) ||
    start < 0 ||
    end <= start ||
    end >= offsets.length
  ) {
    return null
  }
  return text.slice(offsets[start], offsets[end])
}

function dateLabel(value: string) {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(parsed)
}

function sectionLabel(value: string) {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function TextExcerpt({
  page,
  range,
}: {
  page: SourcePage
  range: Pick<SourceSpan, 'page' | 'start' | 'end'> | null
}) {
  if (!range) return <>{page.text}</>
  const start = Math.max(page.start, range.start)
  const end = Math.min(page.end, range.end)
  if (start >= end) return <>{page.text}</>
  const localStart = codePointIndex(page.text, start - page.start)
  const localEnd = codePointIndex(page.text, end - page.start)
  if (localStart === null || localEnd === null) return <>{page.text}</>
  return (
    <>
      {page.text.slice(0, localStart)}
      <mark>{page.text.slice(localStart, localEnd)}</mark>
      {page.text.slice(localEnd)}
    </>
  )
}

export function PlatformReportReview({
  record,
  loadText,
  onBack,
  canDownloadOriginal,
  onDownloadOriginal,
}: Props) {
  const [attempt, setAttempt] = useState(0)
  const [textState, setTextState] = useState<TextState>(
    record.report_id ? { status: 'loading' } : { status: 'unavailable' },
  )
  const [pageIndex, setPageIndex] = useState(0)
  const [activeRange, setActiveRange] = useState<Pick<SourceSpan, 'page' | 'start' | 'end'> | null>(null)
  const [showAllSpans, setShowAllSpans] = useState(false)
  const sourceViewerRef = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!record.report_id) return
    let active = true
    loadText(record.id)
      .then((text) => {
        if (active) setTextState({ status: 'ready', text })
      })
      .catch((error: unknown) => {
        if (active) setTextState({ status: 'error', message: String(error) })
      })
    return () => {
      active = false
    }
  }, [attempt, loadText, record.id, record.report_id])

  const fields = record.fields ?? null
  const spanResult = useMemo(() => readSpans(fields), [fields])
  const spans = spanResult.spans
  const visibleSpans = showAllSpans ? spans : spans.slice(0, 8)
  const displayTextState: TextState = record.report_id
    ? textState
    : { status: 'unavailable' }
  const text = displayTextState.status === 'ready' ? displayTextState.text : ''
  const offsets = useMemo(() => codePointOffsets(text), [text])
  const pdf = Boolean(record.method?.startsWith('PDF'))
  const pages = useMemo(
    () => sourcePages(text, pdf),
    [pdf, text],
  )
  const page = pages[Math.min(pageIndex, pages.length - 1)]
  const proposal = isObject(fields?.unverified_proposal) ? fields.unverified_proposal : null
  const proposalQuote = stringValue(proposal?.quote)
  const proposalDocumentId = stringValue(proposal?.document_id)
  const proposalStart = numberValue(proposal?.start)
  const proposalEnd = numberValue(proposal?.end)
  const proposalPageIndex = pages.findIndex(
    (candidate) =>
      proposalStart !== null &&
      proposalEnd !== null &&
      proposalStart >= candidate.start &&
      proposalEnd <= candidate.end,
  )
  const proposalMatchesSource =
    displayTextState.status === 'ready' &&
    proposalDocumentId === record.report_id &&
    proposalQuote !== null &&
    proposalStart !== null &&
    proposalEnd !== null &&
    exactExcerpt(text, offsets, proposalStart, proposalEnd) === proposalQuote &&
    proposalPageIndex >= 0 &&
    (!pdf || pages[proposalPageIndex].number !== null)
  const returnedSummary = stringValue(fields?.summary)
  const summarySource = stringValue(fields?.summary_source)
  const unreadablePages = Array.isArray(fields?.unreadable_pages)
    ? fields.unreadable_pages.filter((value): value is number => numberValue(value) !== null)
    : []
  const conflicts = Array.isArray(fields?.conflicts)
    ? fields.conflicts.filter((value): value is string => typeof value === 'string')
    : []
  const missing = Array.isArray(record.missing)
    ? record.missing.filter((value): value is string => typeof value === 'string')
    : []
  const extractedFields = Object.entries(FIELD_LABELS).flatMap(([key, label]) => {
    const value = stringValue(fields?.[key])
    return value ? [{ key, label, value }] : []
  })
  const filename = record.name || record.locator
  const studyLabel = record.study_id ?? record.accession ?? record.study_uid
  const spanExcerpt = (span: SourceSpan) => {
    if (span.documentId !== record.report_id) return null
    if (pdf) {
      const sourcePage = span.page === null ? null : pages[span.page - 1]
      if (!sourcePage || span.start < sourcePage.start || span.end > sourcePage.end) return null
    }
    return exactExcerpt(text, offsets, span.start, span.end)
  }
  const measurementText = (range: [number, number]) =>
    exactExcerpt(text, offsets, range[0], range[1])
  const selectSpan = (span: SourceSpan) => {
    setActiveRange({ ...span, page: pdf ? span.page : null })
    if (pdf && span.page !== null) setPageIndex(span.page - 1)
    window.requestAnimationFrame(() => sourceViewerRef.current?.scrollIntoView({ block: 'nearest' }))
  }
  const selectProposal = () => {
    if (!proposalMatchesSource || proposalStart === null || proposalEnd === null) return
    setActiveRange({ page: pages[proposalPageIndex].number, start: proposalStart, end: proposalEnd })
    setPageIndex(proposalPageIndex)
    window.requestAnimationFrame(() => sourceViewerRef.current?.scrollIntoView({ block: 'nearest' }))
  }

  return (
    <section className="report-review" aria-labelledby="report-review-title">
      <header className="report-review-heading">
        <button className="secondary" type="button" onClick={onBack}>
          <ArrowLeft aria-hidden="true" />
          Back to studies
        </button>
        <div>
          <h2 id="report-review-title">Clinical report review</h2>
          <p>Review extracted text and source-linked statements without replacing the original report.</p>
        </div>
        {canDownloadOriginal && (
          <button className="secondary report-review-download" type="button" onClick={onDownloadOriginal}>
            <Download aria-hidden="true" />
            Download original report
          </button>
        )}
      </header>

      <section className="report-review-context" aria-label="Report and study context">
        <div className="report-review-context-main">
          <FileText aria-hidden="true" />
          <div>
            <strong>{filename}</strong>
            <span>Record {record.id}</span>
          </div>
        </div>
        <dl className="report-review-context-data">
          <div>
            <dt>Study</dt>
            <dd>{studyLabel ?? (record.study ? `Study ${record.study.slice(0, 8)}` : 'Not linked')}</dd>
          </div>
          <div>
            <dt>Processing</dt>
            <dd>
              <span className={`worklist-state state-${record.state}`}>{record.state}</span>
              <span>{record.stage}</span>
            </dd>
          </div>
          <div>
            <dt>Extraction</dt>
            <dd>{record.status ?? 'Not available'}</dd>
          </div>
          <div>
            <dt>Submitted</dt>
            <dd>{dateLabel(record.created)}</dd>
          </div>
          {record.method && (
            <div>
              <dt>Document processing</dt>
              <dd>{record.method}</dd>
            </div>
          )}
        </dl>
        {record.error && (
          <p className="report-review-record-error" role="alert">
            <AlertCircle aria-hidden="true" />
            {record.error}
          </p>
        )}
      </section>

      <nav className="report-review-workflow-links" aria-label="Study workflows">
        {record.study && (
          <>
            <Link to={`/studies/${encodeURIComponent(record.study)}`}>
              Study overview <ArrowRight aria-hidden="true" />
            </Link>
            <Link to={`/studies/${encodeURIComponent(record.study)}/imaging`}>
              MRI review <ArrowRight aria-hidden="true" />
            </Link>
            <Link to={`/studies/${encodeURIComponent(record.study)}/intelligence`}>
              Clinical Intelligence <ArrowRight aria-hidden="true" />
            </Link>
          </>
        )}
        {!record.study && (
          <Link to="/intelligence/general">
            General Clinical Intelligence <ArrowRight aria-hidden="true" />
          </Link>
        )}
        <Link to="/reviews/neurosync">
          NeuroSync <ArrowRight aria-hidden="true" />
        </Link>
        <Link to="/reviews/human">
          Human review <ArrowRight aria-hidden="true" />
        </Link>
      </nav>

      <div className="report-review-grid">
        <section className="report-review-panel report-review-source" aria-labelledby="report-source-title">
          <div className="report-review-panel-heading">
            <div>
              <h3 id="report-source-title">Extracted report text</h3>
              <p>Text returned by the existing report-text resource; it is not the uploaded source file.</p>
            </div>
            <BookOpen aria-hidden="true" />
          </div>
          <p className="report-review-source-note">
            {canDownloadOriginal
              ? 'The original upload is available as a separate download. This readable text view is the platform extraction.'
              : 'This readable text view is the platform extraction. Original-file downloads are available to administrators.'}
          </p>
          <section
            ref={sourceViewerRef}
            className="report-review-document"
            aria-busy={displayTextState.status === 'loading'}
          >
            {displayTextState.status === 'loading' && (
              <p className="report-review-state" role="status" aria-busy="true">
                <span className="report-review-spinner" aria-hidden="true" />
                Loading extracted report text…
              </p>
            )}
            {displayTextState.status === 'error' && (
              <div className="report-review-state report-review-error" role="alert">
                <AlertCircle aria-hidden="true" />
                <div>
                  <strong>Extracted report text could not be loaded.</strong>
                  <p>{displayTextState.message}</p>
                  <button
                    className="secondary"
                    type="button"
                    onClick={() => {
                      setTextState({ status: 'loading' })
                      setAttempt((value) => value + 1)
                    }}
                  >
                    <RefreshCw aria-hidden="true" />
                    Retry
                  </button>
                </div>
              </div>
            )}
            {displayTextState.status === 'unavailable' && (
              <p className="report-review-state" role="status">
                Report text is not available for this record. Check its processing status or use the existing review queues.
              </p>
            )}
            {displayTextState.status === 'ready' && !text.trim() && (
              <p className="report-review-state" role="status">No extracted text was returned for this report.</p>
            )}
            {displayTextState.status === 'ready' && text.trim() && page && (
              <>
                {pdf && (
                  <div className="report-review-page-controls" aria-label="Extracted PDF page navigation">
                    <button
                      className="secondary"
                      type="button"
                      aria-label="Previous extracted page"
                      disabled={pageIndex === 0}
                      onClick={() => setPageIndex((value) => Math.max(0, value - 1))}
                    >
                      <ChevronLeft aria-hidden="true" />
                      Previous
                    </button>
                    <span aria-live="polite">Page {page.number} of {pages.length}</span>
                    <button
                      className="secondary"
                      type="button"
                      aria-label="Next extracted page"
                      disabled={pageIndex >= pages.length - 1}
                      onClick={() => setPageIndex((value) => Math.min(pages.length - 1, value + 1))}
                    >
                      Next
                      <ChevronRight aria-hidden="true" />
                    </button>
                  </div>
                )}
                {page.number !== null && unreadablePages.includes(page.number) && (
                  <p className="report-review-unreadable" role="status">
                    The extraction response marks this page as unreadable.
                  </p>
                )}
                <pre className="report-review-text">
                  <TextExcerpt
                    page={page}
                    range={
                      activeRange &&
                      (activeRange.page === null || activeRange.page === page.number) &&
                      exactExcerpt(text, offsets, activeRange.start, activeRange.end)
                        ? activeRange
                        : null
                    }
                  />
                </pre>
              </>
            )}
          </section>
          {fields?.ocr_word_confidence !== undefined && numberValue(fields.ocr_word_confidence) !== null && (
            <p className="report-review-ocr-note">
              OCR mean word score: {numberValue(fields.ocr_word_confidence)}/100. This is text-recognition metadata, not clinical confidence.
            </p>
          )}
        </section>

        <div className="report-review-detail-column">
          <section className="report-review-panel" aria-labelledby="report-extraction-title">
            <div className="report-review-panel-heading">
              <div>
                <h3 id="report-extraction-title">Structured extraction</h3>
                <p>Only values returned by the existing report extraction response are shown.</p>
              </div>
            </div>
            {extractedFields.length ? (
              <dl className="report-review-fields">
                {extractedFields.map(({ key, label, value }) => (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="report-review-empty">No supported structured values were returned.</p>
            )}
            {missing.length > 0 && (
              <div className="report-review-caveat">
                <strong>Not populated by extraction</strong>
                <p>{missing.map(sectionLabel).join(' · ')}</p>
              </div>
            )}
            {conflicts.length > 0 && (
              <div className="report-review-caveat report-review-conflict">
                <strong>Conflicting structured values reported</strong>
                <p>{conflicts.map(sectionLabel).join(' · ')}</p>
                <small>The source statements are preserved below; this view does not resolve them.</small>
              </div>
            )}
            {fields?.span_limit_reached === true && (
              <p className="report-review-caveat" role="status">
                The extraction response reports that its source-span limit was reached; additional spans may not be included.
              </p>
            )}
          </section>

          <section className="report-review-panel" aria-labelledby="report-evidence-title">
            <div className="report-review-panel-heading">
              <div>
                <h3 id="report-evidence-title">Source-linked statements</h3>
                <p>Exact text and locations from the extraction response; not independent verification.</p>
              </div>
            </div>
            {spans.length ? (
              <>
                <ul
                  id="report-review-evidence-list"
                  className="report-review-evidence-list"
                  aria-label={`Source-linked statements, ${spans.length} returned`}
                >
                {visibleSpans.map((span, index) => {
                  const excerpt = displayTextState.status === 'ready'
                    ? spanExcerpt(span)
                    : null
                  const excerptMessage = displayTextState.status === 'loading'
                    ? 'Loading the source excerpt…'
                    : displayTextState.status === 'error'
                      ? 'The source excerpt is unavailable until the text request succeeds.'
                      : displayTextState.status === 'unavailable'
                        ? 'Source text is unavailable for this record.'
                        : span.documentId !== record.report_id
                          ? 'The source reference belongs to a different report; excerpt navigation is withheld.'
                          : 'Exact source excerpt is unavailable for the returned offsets or page.'
                  return (
                    <li key={`${span.documentId}:${span.start}:${span.end}:${index}`}>
                      <div className="report-review-evidence-meta">
                        <strong>{sectionLabel(span.section)}</strong>
                        <span className={`report-review-tag ${span.certainty === 'uncertain' ? 'is-uncertain' : ''}`}>
                          {span.certainty === 'uncertain' ? 'Uncertain wording' : `Certainty: ${span.certainty}`}
                        </span>
                        {span.polarity !== 'unspecified' && (
                          <span className="report-review-tag">Polarity: {span.polarity}</span>
                        )}
                      </div>
                      <blockquote>{excerpt ?? excerptMessage}</blockquote>
                      <p className="report-review-provenance">
                        Document {span.documentId}
                        {span.page !== null && ` · page ${span.page}`}
                        {` · characters ${span.start}–${span.end}`}
                        {span.extractionMethod && ` · ${span.extractionMethod}`}
                      </p>
                      {span.measurements.length > 0 && excerpt && (
                        <p className="report-review-measurements">
                          Measurement text: {span.measurements
                            .filter(([start, end]) => start >= span.start && end <= span.end)
                            .map(measurementText)
                            .filter((value): value is string => value !== null)
                            .join(' · ') || 'No exact measurement text is available at the returned offsets.'}
                        </p>
                      )}
                      {excerpt && (
                        <button
                          className="link report-review-source-link"
                          type="button"
                          disabled={displayTextState.status !== 'ready'}
                          onClick={() => selectSpan(span)}
                        >
                          View excerpt in extracted text <ArrowRight aria-hidden="true" />
                        </button>
                      )}
                    </li>
                  )
                })}
                </ul>
                {spans.length > 8 && (
                  <button
                    className="link report-review-source-link"
                    type="button"
                    aria-expanded={showAllSpans}
                    aria-controls="report-review-evidence-list"
                    onClick={() => setShowAllSpans((value) => !value)}
                  >
                    {showAllSpans ? 'Show fewer source spans' : `Show all ${spans.length} source spans`}
                  </button>
                )}
              </>
            ) : (
              <p className="report-review-empty">
                {spanResult.unavailableEntries
                  ? 'No source spans could be displayed from the returned provenance.'
                  : spanResult.supplied
                    ? 'The extraction response contains no source spans.'
                    : 'No source spans were returned for this report.'}
              </p>
            )}
            {spanResult.unavailableEntries > 0 && (
              <p className="report-review-caveat" role="status">
                {spanResult.unavailableEntries} returned provenance value{spanResult.unavailableEntries === 1 ? '' : 's'} could not be displayed because required text or offsets were unavailable.
              </p>
            )}
            <p className="report-review-provenance-note">
              The response provides report IDs and offsets, but no separate stable evidence-span ID.
            </p>
          </section>

          <section className="report-review-panel" aria-labelledby="report-summary-title">
            <div className="report-review-panel-heading">
              <div>
                <h3 id="report-summary-title">Generated summary</h3>
                <p>Not a radiologist-authored finding or a diagnosis.</p>
              </div>
            </div>
            {returnedSummary ? (
              <>
                <p className="report-review-summary-source">
                  Source metadata: {summarySource ?? 'Not returned with this summary.'}
                </p>
                <blockquote>{returnedSummary}</blockquote>
              </>
            ) : (
              <p className="report-review-empty">
                No generated report summary is returned by the current report API. An LLM proposal, when present, is shown separately and is not verified evidence.
              </p>
            )}
            {proposal && (
              <div className="report-review-proposal">
                <strong>Unverified local-model proposal</strong>
                {stringValue(proposal.category) && <span>Proposed category: {stringValue(proposal.category)}</span>}
                {proposalQuote && <blockquote>{proposalQuote}</blockquote>}
                <p>
                  {[stringValue(proposal.method), stringValue(proposal.model)]
                    .filter((value): value is string => value !== null)
                    .join(' · ') || 'Proposal source metadata was not returned.'}
                  {stringValue(proposal.document_id) && ` · document ${stringValue(proposal.document_id)}`}
                  {proposalStart !== null && proposalEnd !== null && ` · characters ${proposalStart}–${proposalEnd}`}
                </p>
                {proposalMatchesSource && (
                  <button className="link" type="button" onClick={selectProposal}>
                    View quoted text in extracted report <ArrowRight aria-hidden="true" />
                  </button>
                )}
                {displayTextState.status === 'ready' && !proposalMatchesSource && (
                  <small>
                    The proposal reference did not match this report ID or its exact text offsets, so source navigation is withheld.
                  </small>
                )}
                <small>This proposal is not a deterministic extraction, verified source span, or human-reviewed conclusion.</small>
              </div>
            )}
          </section>
        </div>
      </div>

      <aside className="report-review-disclaimer">
        <strong>Research and educational use only</strong>
        <p>
          Extracted text and model-proposed information may be incomplete or incorrect. Preserve the source wording, uncertainty, negative statements, and disagreements; verify the uploaded report through the appropriate human-review workflow.
        </p>
      </aside>
    </section>
  )
}
