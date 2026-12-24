import {
  BarChart3,
  ArrowRight,
  BrainCircuit,
  FolderSearch,
  ClipboardCheck,
  Clock3,
  CircleHelp,
  Files,
  CheckCircle2,
  Layers,
  RefreshCw,
  Search,
  ScanLine,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { shortId } from './format'
import type { ReviewFlaggingSummary } from './reviewFlagging'
import { reviewProgress, type ProgressCounts } from './reviewProgress'

export type PlatformOverview = {
  user?: { organization?: string; login?: string; role?: string }
  totals: {
    images: number
    reports: number
    studies: number
    patients: number
    duplicates: number
    failed: number
    pending: number
    reviews: number
    completed_reviews?: number
    deferred_reviews?: number
  }
  distribution: PredictionDistribution[]
  missing: { k: string; n: number }[]
  batches: PlatformBatch[]
  local_llm: boolean
  review_flagging: ReviewFlaggingSummary
}

export type PredictionDistribution = { label: string; n: number }

export type PlatformReviewItem = {
  id: string
  item: string
  status: string
  locator?: string | null
  comparison?: string | null
  explanation?: string | null
  reason?: string | null
}

export type PlatformBatch = {
  id: string
  kind: string
  created: string
  cancelled: boolean
  total: number
  completed: number
  failed: number
  duplicates: number
  pending: number
  artifact?: string | null
}

export type PlatformRecord = {
  id: string
  job: string
  study?: string | null
  locator: string
  state: string
  stage: string
  metadata?: Record<string, unknown> | null
  error?: string | null
  created: string
  kind: string
  name?: string | null
  study_id?: string | null
  accession?: string | null
  study_uid?: string | null
  external_id?: string | null
  result?: {
    review_flag?: 'flagged' | 'unflagged' | 'unavailable'
    review_flag_reason?: string
    review_flag_threshold?: number | null
    review_flag_probability?: number | null
    review_flag_rule_version?: string | null
  } | null
}

type MetricCardProps = {
  label: string
  value: string
  detail: string
  tone: 'teal' | 'amber' | 'neutral' | 'red'
  icon: LucideIcon
}

function MetricCard({ label, value, detail, tone, icon: Icon }: MetricCardProps) {
  const unavailable = value === 'Unavailable'
  return (
    <article className={`dashboard-metric tone-${tone}`}>
      <span className="dashboard-metric-icon">
        <Icon aria-hidden="true" />
      </span>
      <span className="dashboard-metric-copy">
        <span>{label}</span>
        <strong className={unavailable ? 'is-unavailable' : undefined}>{value}</strong>
        <small>{detail}</small>
      </span>
    </article>
  )
}

function formatTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function itemType(kind: string) {
  if (kind === 'mri') return 'MRI'
  if (kind === 'reports') return 'Report'
  return kind
}

function batchStatus(batch: PlatformBatch) {
  if (batch.cancelled) return 'Cancelled'
  if (batch.pending > 0) return 'In progress'
  if (batch.failed > 0 && batch.completed > 0) return 'Partial failure'
  if (batch.failed > 0) return 'Failed'
  return 'Completed'
}

const predictionClasses = [
  { key: 'glioma', label: 'Glioma' },
  { key: 'meningioma', label: 'Meningioma' },
  { key: 'notumor', label: 'No Tumor' },
  { key: 'pituitary', label: 'Pituitary' },
]

function normalizedClass(value: string) {
  return value.toLowerCase().replace(/[^a-z]/g, '')
}

function predictionCounts(overview: PlatformOverview) {
  const total = overview.totals.images
  if (!Number.isSafeInteger(total) || total < 0 || !Array.isArray(overview.distribution)) {
    return { entries: [], total: 0, error: 'Prediction counts are unavailable.' }
  }

  const counts = new Map(predictionClasses.map(({ key, label }) => [key, { label, count: 0 }]))
  let other = 0
  let sum = 0
  for (const entry of overview.distribution) {
    if (
      typeof entry.label !== 'string' ||
      !Number.isSafeInteger(entry.n) ||
      entry.n < 0
    ) {
      return { entries: [], total, error: 'Prediction counts are unavailable.' }
    }
    sum += entry.n
    const key = normalizedClass(entry.label)
    const known = counts.get(key)
    if (known) known.count += entry.n
    else other += entry.n
  }

  if (sum !== total) {
    return {
      entries: [],
      total,
      error: 'Prediction counts do not match the successful MRI analysis total.',
    }
  }

  const entries = [...counts.values()]
  if (other > 0) entries.push({ label: 'Other / unknown', count: other })
  return { entries, total, error: '' }
}

function classLabel(value?: string | null) {
  if (!value) return 'Human review required'
  return value.replaceAll('_', ' ')
}

function reviewStatus(status: string) {
  if (status === 'deferred') return 'Deferred'
  if (status === 'resolved') return 'Completed'
  return 'Pending'
}

function DashboardMetrics({ overview, counts }: { overview: PlatformOverview; counts: ProgressCounts | null }) {
  const pendingReviews = overview.totals.reviews
  return (
    <section className="dashboard-metrics" aria-label="Operational summary">
      <MetricCard
        label="Total images analyzed"
        value={overview.totals.images.toLocaleString()}
        detail="Completed MRI analyses"
        tone="teal"
        icon={ScanLine}
      />
      <MetricCard
        label="Completed reviews"
        value={counts?.completed.toLocaleString() ?? '—'}
        detail="Resolved review tasks"
        tone="teal"
        icon={CheckCircle2}
      />
      <MetricCard
        label="Pending human reviews"
        value={pendingReviews.toLocaleString()}
        detail="Open or deferred tasks"
        tone="amber"
        icon={ClipboardCheck}
      />
      <MetricCard
        label="Studies"
        value={overview.totals.studies?.toLocaleString() ?? 'Unavailable'}
        detail="Distinct linked studies"
        tone="neutral"
        icon={FolderSearch}
      />
    </section>
  )
}

function PredictionDistributionPanel({
  overview,
  onRefresh,
}: {
  overview: PlatformOverview
  onRefresh: () => void
}) {
  const distribution = predictionCounts(overview)
  return (
    <section className="card worklist-panel dashboard-analytics-panel">
      <div className="worklist-panel-heading">
        <div>
          <h2>Prediction distribution</h2>
          <p>Predicted classes from completed MRI analyses.</p>
        </div>
        <Link className="link" to="/research/model-performance">Compare models <BarChart3 aria-hidden="true" /></Link>
      </div>
      {distribution.error ? (
        <div className="dashboard-unavailable" role="status">
          <CircleHelp aria-hidden="true" />
          <p>{distribution.error}</p>
          <button className="link" type="button" onClick={onRefresh}>
            Refresh data
          </button>
        </div>
      ) : (
        <div className="dashboard-prediction-list">
          {distribution.entries.map(({ label, count }) => {
            const percent = distribution.total > 0 ? (count / distribution.total) * 100 : 0
            return (
              <div className="dashboard-prediction-row" key={label}>
                <div className="dashboard-prediction-label">
                  <span>{label}</span>
                  <strong>{count.toLocaleString()} {distribution.total > 0 && <span className="prediction-share">{percent.toFixed(1)}%</span>}</strong>
                </div>
                <div
                  className="dashboard-prediction-track"
                  role="progressbar"
                  aria-label={`${label} predictions`}
                  aria-valuemin={0}
                  aria-valuemax={Math.max(distribution.total, 1)}
                  aria-valuenow={count}
                >
                  <span style={{ width: `${percent}%` }} />
                </div>
              </div>
            )
          })}
          {distribution.total === 0 && (
            <p className="dashboard-panel-note">No MRI analyses have completed yet.</p>
          )}
          <p className="dashboard-panel-note">
            Based on {distribution.total.toLocaleString()} completed MRI {distribution.total === 1 ? 'analysis' : 'analyses'}.
          </p>
        </div>
      )}
    </section>
  )
}

function ReviewProgressPanel({counts,loading,onRefresh}: {
  counts: ProgressCounts | null
  loading: boolean
  onRefresh: () => void
}) {
  return (
    <section className="card worklist-panel dashboard-analytics-panel">
      <div className="worklist-panel-heading">
        <div>
          <h2>Review progress</h2>
          <p>Current review tasks across your organization.</p>
        </div>
        <Link className="link" to="/reviews/human">Open queue <ArrowRight aria-hidden="true" /></Link>
      </div>
      {counts ? (
        <div className="review-progress">
          <div className="review-completion">
            <strong>{counts.total ? (100 * counts.completed / counts.total).toFixed(1) + '%' : '—'}</strong>
            <span>{counts.completed.toLocaleString()} of {counts.total.toLocaleString()} completed</span>
          </div>
          <progress aria-label="Completed review tasks" max={counts.total || 1} value={counts.completed} />
          <dl>
            <div><dt><CheckCircle2 aria-hidden="true"/>Completed</dt><dd>{counts.completed.toLocaleString()}</dd></div>
            <div><dt><ClipboardCheck aria-hidden="true"/>Open</dt><dd>{counts.open.toLocaleString()}</dd></div>
            <div><dt><Clock3 aria-hidden="true"/>Deferred</dt><dd>{counts.deferred.toLocaleString()}</dd></div>
          </dl>
          <p className="dashboard-panel-note">{!counts.total ? 'No review tasks yet.' :
            counts.completed === counts.total ? 'All review tasks are resolved.' :
            'Pending reviews include both open and deferred tasks.'}</p>
        </div>
      ) : (
        <div className="dashboard-unavailable" role="status">
          {loading ? 'Loading review counts…' : <>
            <p>Complete review totals could not be verified. Check the workspace connection and API version.</p>
            <button type="button" className="link" onClick={onRefresh}>Refresh data</button>
          </>}
        </div>
      )}
    </section>
  )
}

function PendingReviewsPanel({
  overview,
  items,
  loading,
  error,
  onRefresh,
  onInspectRecord,
}: {
  overview: PlatformOverview
  items: PlatformReviewItem[] | null
  loading: boolean
  error: string
  onRefresh: () => void
  onInspectRecord: (id: string) => void
}) {
  const pendingItems = items?.filter((item) => item.status !== 'resolved').slice(0, 3) ?? []
  return (
    <section className="card worklist-panel dashboard-review-panel">
      <div className="worklist-panel-heading">
        <div>
          <h2>Pending reviews</h2>
          <p>Latest unresolved tasks from the human-review queue.</p>
        </div>
        <Link className="link" to="/reviews/human">
          Open queue <ArrowRight aria-hidden="true" />
        </Link>
      </div>
      {error ? (
        <div className="worklist-inline-error" role="alert">
          <span>Review preview unavailable: {error}</span>
          <button className="link" type="button" onClick={onRefresh}>
            Retry
          </button>
        </div>
      ) : loading || items === null ? (
        <p className="worklist-empty" role="status" aria-busy="true">
          Loading review tasks…
        </p>
      ) : pendingItems.length ? (
        <div className="dashboard-review-list">
          {pendingItems.map((item) => (
            <article className="dashboard-review-row" key={item.id}>
              <div>
                <strong>{item.locator || `Record ${shortId(item.item)}`}</strong>
                <span>{item.explanation || item.reason || classLabel(item.comparison)}</span>
              </div>
              <span className={`dashboard-review-status status-${item.status}`}>
                {reviewStatus(item.status)}
              </span>
              <button className="link" type="button" onClick={() => onInspectRecord(item.item)}>
                Find record <ArrowRight aria-hidden="true" />
              </button>
            </article>
          ))}
          {overview.totals.reviews > pendingItems.length && (
            <p className="dashboard-panel-note">
              Showing {pendingItems.length} of {overview.totals.reviews.toLocaleString()} unresolved
              tasks. Open the queue for the full list.
            </p>
          )}
        </div>
      ) : overview.totals.reviews > 0 ? (
        <p className="worklist-empty">
          The queue preview returned no unresolved tasks. Open the queue to review the current list.
        </p>
      ) : (
        <p className="worklist-empty">No unresolved human reviews.</p>
      )}
    </section>
  )
}



export function WorklistDashboard({
  overview,
  overviewError,
  overviewLoading,
  recentRecords,
  recentRecordsError,
  recentRecordsLoading,
  reviewItems,
  reviewItemsError,
  reviewItemsLoading,
  canWrite,
  onRefresh,
  onOpenStudy,
  onInspectRecord,
  onInspectReviewRecord,
}: {
  overview: PlatformOverview | null
  overviewError: string
  overviewLoading: boolean
  recentRecords: PlatformRecord[] | null
  recentRecordsError: string
  recentRecordsLoading: boolean
  reviewItems: PlatformReviewItem[] | null
  reviewItemsError: string
  reviewItemsLoading: boolean
  canWrite: boolean
  onRefresh: () => void
  onOpenStudy: (id: string) => void
  onInspectRecord: (id: string) => void
  onInspectReviewRecord: (id: string) => void
}) {
  const batches = overview?.batches ?? []
  const counts = overview ? reviewProgress(overview.totals, reviewItemsError || reviewItemsLoading ? null : reviewItems) : null
  const records = recentRecords?.slice(0, 6) ?? []
  const actions = [
    ...(canWrite
      ? [
          { label: 'New MRI analysis', to: '/intake/mri', icon: ScanLine },
          { label: 'Bulk MRI upload', to: '/intake/mri/bulk', icon: Layers },
          { label: 'Clinical report upload', to: '/intake/reports', icon: Files },
        ]
      : []),
    { label: 'Open studies', to: '/studies', icon: ArrowRight },
    { label: 'NeuroSync review', to: '/reviews/neurosync', icon: BrainCircuit },
    { label: 'Human review', to: '/reviews/human', icon: ClipboardCheck },
  ]

  return (
    <div className="platform-worklist">
      {overviewError ? (
        <section className="worklist-loading" role="status" aria-busy={overviewLoading}>
          <TriangleAlert aria-hidden="true" />
          <span>Workspace summary unavailable: {overviewError}</span>
          <button className="secondary" type="button" onClick={onRefresh}>
            <RefreshCw aria-hidden="true" />
            Retry
          </button>
        </section>
      ) : overview ? (
        <>
          <DashboardMetrics overview={overview} counts={counts} />
          <div className="dashboard-analytics-grid" aria-label="Analytics overview">
            <PredictionDistributionPanel overview={overview} onRefresh={onRefresh} />
            <ReviewProgressPanel counts={counts} loading={reviewItemsLoading} onRefresh={onRefresh} />
          </div>
        </>
      ) : (
        <section className="worklist-loading" role="status" aria-busy="true">
          <span className="worklist-loading-mark" aria-hidden="true" />
          <span>Loading workspace summary…</span>
          {!overviewLoading && (
            <button className="secondary" type="button" onClick={onRefresh}>
              Retry
            </button>
          )}
        </section>
      )}

      <div className="worklist-activity-grid">
        <section className="card worklist-panel">
          <div className="worklist-panel-heading">
            <div>
              <h2>Recent study activity</h2>
              <p>Most recently created records.</p>
            </div>
            <Link className="link" to="/studies">
              All studies <ArrowRight aria-hidden="true" />
            </Link>
          </div>
          {recentRecordsError ? (
            <div className="worklist-inline-error" role="alert">
              <span>{recentRecordsError}</span>
              <button className="link" type="button" onClick={onRefresh}>
                Retry
              </button>
            </div>
          ) : recentRecordsLoading || recentRecords === null ? (
            <p className="worklist-empty" role="status" aria-busy="true">
              Loading recent records…
            </p>
          ) : records.length ? (
            <div className="worklist-recent-list">
              {records.map((record) => {
                const identifier =
                  record.study_id ??
                  record.accession ??
                  record.study_uid ??
                  (record.study ? `Study ${shortId(record.study)}` : 'Unlinked')
                const studyId = record.study
                return (
                  <article className="worklist-recent-row" key={record.id}>
                    <span className="worklist-record-icon" aria-hidden="true">
                      {record.kind === 'mri' ? <ScanLine /> : <Files />}
                    </span>
                    <div className="worklist-recent-main">
                      <strong>{identifier}</strong>
                      <span>
                        {record.external_id ? `Patient ${record.external_id} · ` : ''}
                        {record.name || record.locator}
                      </span>
                    </div>
                    <div className="worklist-recent-meta">
                      <span className={`worklist-state state-${record.state}`}>
                        {record.state}
                      </span>
                      <small>{itemType(record.kind)}</small>
                      {record.kind === 'mri' && record.result && (
                        <small className={`worklist-flag-state flag-${record.result.review_flag ?? 'unavailable'}`}>
                          {record.result.review_flag === 'flagged'
                            ? 'Low-confidence review flag'
                            : record.result.review_flag === 'unflagged'
                              ? 'No low-confidence flag'
                              : 'Flag unavailable'}
                        </small>
                      )}
                    </div>
                    <time dateTime={record.created}>{formatTime(record.created)}</time>
                    <button
                      className="link"
                      type="button"
                      onClick={() => studyId ? onOpenStudy(studyId) : onInspectRecord(record.id)}
                    >
                      {studyId ? 'Open study' : 'Find record'}
                      <ArrowRight aria-hidden="true" />
                    </button>
                  </article>
                )
              })}
            </div>
          ) : (
            <p className="worklist-empty">
              No records are available yet. New MRI and report activity will appear here.
            </p>
          )}
          <p className="worklist-footnote">
            Dates reflect when records were created. Later study edits are excluded.
          </p>
        </section>

        <section className="card worklist-panel">
          <div className="worklist-panel-heading">
            <div>
              <h2>Processing activity</h2>
              <p>Recent import batches and their reported outcomes.</p>
            </div>
            <Link className="link" to="/processing">
              Processing <ArrowRight aria-hidden="true" />
            </Link>
          </div>
          {overviewError ? (
            <p className="worklist-empty">Batch activity is unavailable until the summary loads.</p>
          ) : overviewLoading && !overview ? (
            <p className="worklist-empty" role="status" aria-busy="true">
              Loading batches…
            </p>
          ) : batches.length ? (
            <div className="worklist-batch-list">
              {batches.slice(0, 5).map((batch) => (
                <article className="worklist-batch-row" key={batch.id}>
                  <div className="worklist-batch-heading">
                    <Link to={`/processing/${encodeURIComponent(batch.id)}`}>
                      Batch {shortId(batch.id)}
                    </Link>
                    <span className={`worklist-state state-${batchStatus(batch).toLowerCase().replaceAll(' ', '-')}`}>
                      {batchStatus(batch)}
                    </span>
                  </div>
                  <div className="worklist-batch-meta">
                    <span>{itemType(batch.kind)}</span>
                    <span>{batch.completed} completed</span>
                    <span>{batch.pending} pending</span>
                    {batch.failed > 0 && <span>{batch.failed} failed</span>}
                    {batch.duplicates > 0 && <span>{batch.duplicates} duplicates</span>}
                  </div>
                  <time dateTime={batch.created}>
                    <Clock3 aria-hidden="true" />
                    {formatTime(batch.created)}
                  </time>
                </article>
              ))}
            </div>
          ) : (
            <p className="worklist-empty">No processing batches have been submitted.</p>
          )}
        </section>
      </div>

      {overview && (
          <PendingReviewsPanel
            overview={overview}
            items={reviewItems}
            loading={reviewItemsLoading}
            error={reviewItemsError}
            onRefresh={onRefresh}
            onInspectRecord={onInspectReviewRecord}
          />
      )}

      <section className="worklist-quick-actions" aria-labelledby="worklist-actions-title">
        <div>
          <h2 id="worklist-actions-title">Quick actions</h2>
          <p>Continue an existing workflow.</p>
        </div>
        <div className="worklist-action-links">
          {actions.map(({ label, to, icon: Icon }) => (
            <Link className="worklist-action-link" key={to} to={to}>
              <Icon aria-hidden="true" />
              <span>{label}</span>
              <ArrowRight aria-hidden="true" />
            </Link>
          ))}
        </div>
      </section>
    </div>
  )
}

function studyLabel(record: PlatformRecord) {
  return (
    record.study_id ??
    record.accession ??
    record.study_uid ??
    (record.study ? `Study ${shortId(record.study)}` : 'Unlinked')
  )
}

export function StudyWorklist({
  records,
  query,
  studyId,
  offset,
  loading,
  error,
  onQueryChange,
  onClearStudy,
  onPageChange,
  onRetry,
  onOpenStudy,
  onInspectRecord,
}: {
  records: PlatformRecord[]
  query: string
  studyId: string
  offset: number
  loading: boolean
  error: string
  onQueryChange: (value: string) => void
  onClearStudy: () => void
  onPageChange: (value: number) => void
  onRetry: () => void
  onOpenStudy: (id: string) => void
  onInspectRecord: (id: string) => void
}) {
  return (
    <section className="card study-worklist">
      <div className="study-worklist-toolbar">
        <label className="search">
          <span className="sr-only">Search studies and records</span>
          <Search aria-hidden="true" />
          <input
            type="search"
            aria-label="Search studies and records"
            placeholder="Search patient, study, item or file"
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
          />
        </label>
        {studyId && (
          <button className="secondary" type="button" onClick={onClearStudy}>
            Clear study filter
          </button>
        )}
      </div>

      {error ? (
        <div className="worklist-load-error" role="alert">
          <div>
            <TriangleAlert aria-hidden="true" />
            <div>
              <strong>Records could not be loaded</strong>
              <p>{error}</p>
            </div>
          </div>
          <button className="secondary" type="button" onClick={onRetry}>
            <RefreshCw aria-hidden="true" />
            Retry
          </button>
        </div>
      ) : loading ? (
        <p className="worklist-empty" role="status" aria-busy="true">
          Loading records…
        </p>
      ) : records.length ? (
        <>
          <p className="study-worklist-caption" aria-live="polite">
            {offset + 1}–{offset + records.length} · newest records first. Each row represents one
            source record; a study may have multiple records.
          </p>
          <div className="study-worklist-scroll">
            <table className="study-worklist-table">
              <caption className="sr-only">Study and source record worklist</caption>
              <thead>
                <tr>
                  <th scope="col">Study / patient</th>
                  <th scope="col">Source record</th>
                  <th scope="col">Type</th>
                  <th scope="col">Workflow</th>
                  <th scope="col">Submitted</th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {records.map((record) => {
                  const studyId = record.study
                  return (
                  <tr key={record.id}>
                    <td data-label="Study / patient">
                      <strong>{studyLabel(record)}</strong>
                      <small>
                        {record.external_id
                          ? `Patient ${record.external_id}`
                          : record.study
                            ? `Study ${shortId(record.study)}`
                            : 'Study not linked'}
                      </small>
                    </td>
                    <td data-label="Source record">
                      <span className="study-worklist-file" title={record.name || record.locator}>
                        {record.name || record.locator}
                      </span>
                      {record.error && <small className="study-worklist-error">{record.error}</small>}
                    </td>
                    <td data-label="Type">
                      <span className="worklist-type">{itemType(record.kind)}</span>
                    </td>
                    <td data-label="Workflow">
                      <span className={`worklist-state state-${record.state}`}>{record.state}</span>
                      <small>{record.stage}</small>
                    </td>
                    <td data-label="Submitted">
                      <time dateTime={record.created}>{formatTime(record.created)}</time>
                    </td>
                    <td data-label="Actions" className="study-worklist-actions">
                      {studyId && (
                        <button
                          className="link"
                          type="button"
                          onClick={() => onOpenStudy(studyId)}
                        >
                          Open study
                          <ArrowRight aria-hidden="true" />
                        </button>
                      )}
                      <button
                        className="secondary"
                        type="button"
                        onClick={() => onInspectRecord(record.id)}
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="study-worklist-empty">
          <Files aria-hidden="true" />
          <h2>{query ? 'No matching records' : 'No records yet'}</h2>
          <p>
            {query
              ? `No records matched “${query}”. Try a patient, study, accession, item or filename.`
              : 'Submit an MRI or clinical report to create the first study record.'}
          </p>
        </div>
      )}

      {!error && !loading && records.length > 0 && (
        <nav className="study-worklist-pagination" aria-label="Record pages">
          <button
            className="secondary"
            type="button"
            disabled={!offset}
            onClick={() => onPageChange(Math.max(0, offset - 50))}
          >
            Previous
          </button>
          <span>Page {1 + offset / 50}</span>
          <button
            className="secondary"
            type="button"
            disabled={records.length < 50}
            onClick={() => onPageChange(offset + 50)}
          >
            Next
          </button>
        </nav>
      )}

      <p className="study-worklist-footnote">
        Each row represents one record. Open a study to check its linked images and reports.
      </p>
    </section>
  )
}
