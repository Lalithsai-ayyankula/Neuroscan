import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  BrainCircuit,
  Copy,
  Download,
  Image as ImageIcon,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
} from 'lucide-react'
import type { PlatformRecord } from './PlatformWorklists'
import { shortId } from './format'

type ImagePart = 'preview' | 'overlay'
type ImageState =
  | { status: 'loading' }
  | { status: 'ready'; url: string }
  | { status: 'error'; message: string }
type ImageStates = Record<ImagePart, ImageState>

type MriResult = {
  predicted_class?: string
  confidence?: number
  probabilities?: Record<string, number>
  probability_type?: string
  model_version?: string
  inference_ms?: number
  margin?: number
  entropy_bits?: number
  summary?: string
  summary_source?: string
  explanation?: string
}

export type MriReviewRecord = PlatformRecord & {
  result?: MriResult | null
  quality?: Record<string, unknown> | null
  model_version?: string | null
  assessment?: unknown
  fields?: Record<string, unknown> | null
  text?: string | null
  method?: string | null
  status?: string | null
  missing?: string[] | null
  confidence?: number | null
}

type Props = {
  record: MriReviewRecord
  loadImage: (recordId: string, part: ImagePart) => Promise<Blob>
  onBack: () => void
  onNewAnalysis: () => void
  canDownloadOriginal: boolean
  onDownloadOriginal: () => void
  toast: (message: string) => void
}

const loadingImages: ImageStates = {
  preview: { status: 'loading' },
  overlay: { status: 'loading' },
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function percent(value: number) {
  return `${(value * 100).toFixed(1)}%`
}

function displayDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function metadataValue(value: unknown) {
  return typeof value === 'string' && value.trim() ? value : null
}

function AssetFigure({
  part,
  label,
  alt,
  image,
  zoom,
  onRetry,
  onImageError,
}: {
  part: ImagePart
  label: string
  alt: string
  image: ImageState
  zoom: number
  onRetry: (part: ImagePart) => void
  onImageError: (part: ImagePart) => void
}) {
  return (
    <figure className="mri-asset">
      <figcaption>
        <span>{label}</span>
        <ImageIcon aria-hidden="true" />
      </figcaption>
      <div className="mri-asset-viewport" aria-busy={image.status === 'loading'}>
        {image.status === 'loading' ? (
          <div className="mri-asset-message" role="status">
            <span className="mri-loading-mark" aria-hidden="true" />
            <span>Loading {label.toLowerCase()}…</span>
          </div>
        ) : image.status === 'error' ? (
          <div className="mri-asset-message mri-asset-error" role="alert">
            <strong>{label} unavailable</strong>
            <span>{image.message}</span>
            <button className="mri-control" type="button" onClick={() => onRetry(part)}>
              <RefreshCw aria-hidden="true" />
              Retry {part === 'preview' ? 'preview' : 'Grad-CAM'}
            </button>
          </div>
        ) : (
          <div
            className="mri-image-stage"
            style={{ width: `${zoom * 100}%`, height: `${zoom * 100}%` }}
          >
            <img
              src={image.url}
              alt={alt}
              onError={() => onImageError(part)}
            />
          </div>
        )}
      </div>
    </figure>
  )
}

export function PlatformMriReview({
  record,
  loadImage,
  onBack,
  onNewAnalysis,
  canDownloadOriginal,
  onDownloadOriginal,
  toast,
}: Props) {
  const [images, setImages] = useState<ImageStates>(loadingImages)
  const [attempt, setAttempt] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [mode, setMode] = useState<'compare' | ImagePart>('compare')
  const result = record.result ?? null
  const probabilityEntries = Object.entries(result?.probabilities ?? {})
  const probabilityType = result?.probability_type
  const modelVersion = result?.model_version ?? record.model_version
  const quality = record.quality ?? {}
  const width = quality.width
  const height = quality.height
  const metadata = record.metadata ?? {}
  const modality = metadataValue(metadata.modality)
  const studyDate = metadataValue(metadata.study_date)
  const extension = metadataValue(metadata.ext)
  const checkpoint = metadataValue(modelVersion)

  useEffect(() => {
    let active = true
    const urls: string[] = []
    const read = async (part: ImagePart) => {
      try {
        const blob = await loadImage(record.id, part)
        if (!blob.size) throw new Error('The image response was empty.')
        const url = URL.createObjectURL(blob)
        urls.push(url)
        if (active) setImages((current) => ({ ...current, [part]: { status: 'ready', url } }))
        else URL.revokeObjectURL(url)
      } catch (error) {
        if (active) {
          setImages((current) => ({
            ...current,
            [part]: {
              status: 'error',
              message: error instanceof Error ? error.message : 'The image request failed.',
            },
          }))
        }
      }
    }
    void read('preview')
    void read('overlay')
    return () => {
      active = false
      urls.forEach((url) => URL.revokeObjectURL(url))
    }
  }, [attempt, loadImage, record.id])

  const retry = (part?: ImagePart) => {
    setImages((current) => ({
      ...current,
      ...(part ? { [part]: { status: 'loading' as const } } : loadingImages),
    }))
    setAttempt((value) => value + 1)
  }
  const imageError = (part: ImagePart) => {
    setImages((current) => ({
      ...current,
      [part]: { status: 'error', message: 'The returned image could not be displayed.' },
    }))
  }

  const className = metadataValue(result?.predicted_class)
  const confidence = result?.confidence
  const hasPrediction = Boolean(className)
  const probabilityLabel =
    probabilityType === 'uncalibrated softmax'
      ? 'Uncalibrated softmax probabilities'
      : probabilityType
        ? `Probability type: ${probabilityType}`
        : 'Probability calibration status unavailable'
  const visibleImages: ImagePart[] =
    mode === 'compare' ? ['preview', 'overlay'] : [mode]

  return (
    <div className="mri-review">
      <section className="mri-context" aria-label="MRI record context">
        <div className="mri-context-heading">
          <div>
            <span className="mri-eyebrow">MRI record</span>
            <h2>{record.name || record.locator || shortId(record.id)}</h2>
          </div>
          <span className={`mri-state mri-state-${record.state || 'unknown'}`}>
            {record.state || 'Status unavailable'}
          </span>
        </div>
        <dl className="mri-context-grid">
          <div>
            <dt>Record ID</dt>
            <dd title={record.id}>{shortId(record.id)}{' '}
              <button type="button" className="link" onClick={async ()=>{
                try {
                  await navigator.clipboard.writeText(record.id)
                  toast('Full record ID copied')
                } catch {
                  window.prompt('Copy the full record ID', record.id)
                }
              }}>Copy full ID</button>
            </dd>
          </div>
          {record.study && (
            <div>
              <dt>Workspace study</dt>
              <dd title={record.study}>{shortId(record.study)}</dd>
            </div>
          )}
          {record.study_id && (
            <div>
              <dt>Source study ID</dt>
              <dd>{record.study_id}</dd>
            </div>
          )}
          {record.accession && (
            <div>
              <dt>Accession</dt>
              <dd>{record.accession}</dd>
            </div>
          )}
          {modality && (
            <div>
              <dt>Modality</dt>
              <dd>{modality}</dd>
            </div>
          )}
          {studyDate && (
            <div>
              <dt>Study date</dt>
              <dd>{studyDate}</dd>
            </div>
          )}
          {extension && (
            <div>
              <dt>Source format</dt>
              <dd>{extension}</dd>
            </div>
          )}
          {isFiniteNumber(width) && isFiniteNumber(height) && (
            <div>
              <dt>Image dimensions</dt>
              <dd>{width} × {height} px</dd>
            </div>
          )}
          {record.created && (
            <div>
              <dt>Record created</dt>
              <dd>{displayDate(record.created)}</dd>
            </div>
          )}
        </dl>
        <nav className="mri-workflow-links" aria-label="Related study workflows">
          {record.study && (
            <>
              <Link to={`/studies/${encodeURIComponent(record.study)}`}>
                Study overview <ArrowRight aria-hidden="true" />
              </Link>
              <Link to={`/studies/${encodeURIComponent(record.study)}/reports`}>
                Study reports <ArrowRight aria-hidden="true" />
              </Link>
              <Link to={`/studies/${encodeURIComponent(record.study)}/intelligence`}>
                Clinical Intelligence <BrainCircuit aria-hidden="true" />
              </Link>
            </>
          )}
          <Link to="/reviews/neurosync">NeuroSync review <ArrowRight aria-hidden="true" /></Link>
          <Link to="/reviews/human">Human review <ArrowRight aria-hidden="true" /></Link>
        </nav>
        {canDownloadOriginal && (
          <div className="mri-context-actions">
            <button className="mri-control" type="button" onClick={onDownloadOriginal}>
              <Download aria-hidden="true" />
              Download original file
            </button>
          </div>
        )}
      </section>

      <div className="mri-review-toolbar">
        <button className="mri-control" type="button" onClick={() => onBack()}>
          <ArrowLeft aria-hidden="true" />
          Back to studies
        </button>
        <div className="mri-view-controls" role="group" aria-label="MRI image view">
          <button
            className="mri-control"
            type="button"
            aria-label="Zoom out"
            disabled={zoom <= 1}
            onClick={() => setZoom((value) => Math.max(1, value - 0.25))}
          >
            <Minus aria-hidden="true" />
          </button>
          <span aria-live="polite">{Math.round(zoom * 100)}%</span>
          <button
            className="mri-control"
            type="button"
            aria-label="Zoom in"
            disabled={zoom >= 3}
            onClick={() => setZoom((value) => Math.min(3, value + 0.25))}
          >
            <Plus aria-hidden="true" />
          </button>
          <button
            className="mri-control"
            type="button"
            aria-label="Reset view"
            onClick={() => setZoom(1)}
          >
            <RotateCcw aria-hidden="true" />
            Reset
          </button>
        </div>
        <button className="mri-control" type="button" onClick={() => retry()}>
          <RefreshCw aria-hidden="true" />
          Retry images
        </button>
      </div>

      <div className="mri-mode-tabs" role="group" aria-label="Image comparison mode">
        {([
          ['compare', 'Compare'],
          ['preview', 'MRI preview'],
          ['overlay', 'Grad-CAM overlay'],
        ] as const).map(([value, label]) => (
          <button
            key={value}
            className="mri-mode-button"
            type="button"
            aria-pressed={mode === value}
            onClick={() => setMode(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <section className="mri-viewer-section" aria-labelledby="mri-viewer-title">
        <div className="mri-section-heading">
          <div>
            <span className="mri-eyebrow">Image review</span>
            <h2 id="mri-viewer-title">MRI preview and model attribution</h2>
          </div>
          <p>Fit-to-container view preserves the preview aspect ratio.</p>
        </div>
        <div className={`mri-viewer-grid ${visibleImages.length === 1 ? 'single' : ''}`}>
          {visibleImages.map((part) => (
            <AssetFigure
              key={part}
              part={part}
              label={part === 'preview' ? 'MRI preview' : 'Grad-CAM overlay'}
              alt={
                part === 'preview'
                  ? `MRI preview for record ${shortId(record.id)}`
                  : `Blended Grad-CAM overlay for record ${shortId(record.id)}`
              }
              image={images[part]}
              zoom={zoom}
              onRetry={retry}
              onImageError={imageError}
            />
          ))}
        </div>
        <p className="mri-caution">
          The preview is a backend-generated image, not a validated DICOM/PACS viewer. Grad-CAM
          visualizes model attribution only; it does not prove model reasoning or identify a lesion
          or anatomical location.
        </p>
      </section>

      <div className="mri-analysis-grid">
        <section className="mri-panel" aria-labelledby="mri-prediction-title">
          <div className="mri-section-heading">
            <div>
              <span className="mri-eyebrow">Model output</span>
              <h2 id="mri-prediction-title">Prediction</h2>
            </div>
            <span className={`mri-result-badge ${hasPrediction ? 'available' : ''}`}>
              {hasPrediction ? 'Available' : 'Unavailable'}
            </span>
          </div>
          {hasPrediction ? (
            <>
              <div className="mri-prediction">
                <span>Predicted class</span>
                <strong>{className}</strong>
                {isFiniteNumber(confidence) && (
                  <small>
                    Top-class value: {percent(confidence)}
                    {probabilityType === 'uncalibrated softmax' ? ' · uncalibrated' : ''}
                  </small>
                )}
              </div>
              <div className="mri-probability-heading">
                <h3>Class probability distribution</h3>
                <span>{probabilityLabel}</span>
              </div>
              {probabilityEntries.length ? (
                <ul className="mri-probability-list">
                  {probabilityEntries.map(([label, value]) => {
                    const valid = isFiniteNumber(value) && value >= 0 && value <= 1
                    return (
                      <li key={label}>
                        <div>
                          <span>{label}</span>
                          <strong>{valid ? percent(value) : 'Invalid value returned'}</strong>
                        </div>
                        {valid && (
                          <span
                            className="mri-probability-track"
                            role="meter"
                            aria-label={`${label} model probability`}
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={Math.round(value * 100)}
                          >
                            <span style={{ width: percent(value) }} />
                          </span>
                        )}
                      </li>
                    )
                  })}
                </ul>
              ) : (
                <p className="mri-muted">Probability values were not returned for this record.</p>
              )}
            </>
          ) : (
            <p className="mri-muted">
              No model prediction is available in this record response. Record processing state:
              {' '}{record.state || 'not returned'}.
            </p>
          )}
          {record.error && <p className="mri-record-error" role="status">{record.error}</p>}
        </section>

        <section className="mri-panel" aria-labelledby="mri-technical-title">
          <div className="mri-section-heading">
            <div>
              <span className="mri-eyebrow">Provenance</span>
              <h2 id="mri-technical-title">Analysis information</h2>
            </div>
          </div>
          <dl className="mri-context-grid mri-technical-grid">
            <div>
              <dt>Processing state</dt>
              <dd>{record.state || 'Not returned'}</dd>
            </div>
            {record.stage && (
              <div>
                <dt>Processing stage</dt>
                <dd>{record.stage}</dd>
              </div>
            )}
            {isFiniteNumber(result?.inference_ms) && (
              <div>
                <dt>Inference time</dt>
                <dd>{result.inference_ms} ms</dd>
              </div>
            )}
            {isFiniteNumber(result?.margin) && (
              <div>
                <dt>Top-two softmax margin</dt>
                <dd>{percent(result.margin)} · uncalibrated</dd>
              </div>
            )}
            {isFiniteNumber(result?.entropy_bits) && (
              <div>
                <dt>Output entropy</dt>
                <dd>{result.entropy_bits.toFixed(3)} bits</dd>
              </div>
            )}
            {isFiniteNumber(quality.mean_brightness) && (
              <div>
                <dt>Mean image brightness</dt>
                <dd>{quality.mean_brightness.toFixed(1)}</dd>
              </div>
            )}
            {isFiniteNumber(quality.contrast_sd) && (
              <div>
                <dt>Image contrast standard deviation</dt>
                <dd>{quality.contrast_sd.toFixed(1)}</dd>
              </div>
            )}
            {typeof quality.uniform === 'boolean' && (
              <div>
                <dt>Uniform image</dt>
                <dd>{quality.uniform ? 'Yes' : 'No'}</dd>
              </div>
            )}
            {checkpoint && (
              <div className="mri-checkpoint">
                <dt>Model checkpoint SHA-256</dt>
                <dd title={checkpoint}>{checkpoint}</dd>
              </div>
            )}
            <div>
              <dt>Human review status</dt>
              <dd>Not included in this record response</dd>
            </div>
          </dl>
          {result?.explanation && <p className="mri-muted">{result.explanation}</p>}
          <p className="mri-muted">
            Preprocessing details are not included in this record response. No review decision or
            report-to-image linkage is inferred here.
          </p>
          {record.assessment != null && (
            <details className="mri-assessment">
              <summary>Quality assurance assessment</summary>
              <p>
                An available judge assessment evaluates report wording; a human review decision is
                recorded separately.
              </p>
              <pre>{JSON.stringify(record.assessment, null, 2)}</pre>
            </details>
          )}
        </section>
      </div>

      {result?.summary && (
        <section className="mri-panel mri-research-summary" aria-labelledby="mri-summary-title">
          <div className="mri-section-heading">
            <div>
              <span className="mri-eyebrow">Research-use only</span>
              <h2 id="mri-summary-title">Analysis summary</h2>
            </div>
            <div className="mri-summary-actions">
              {result.summary_source && <span className="mri-summary-source">{result.summary_source}</span>}
              <a
                className="mri-control"
                href={
                  'data:text/plain;charset=utf-8,' +
                  encodeURIComponent(result.summary + '\n\nSummary source: ' + (result.summary_source ?? 'Not returned'))
                }
                download={`NeuroScan-${shortId(record.id)}.txt`}
              >
                <Download aria-hidden="true" />
                Download report
              </a>
              <button
                className="mri-control"
                type="button"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(result.summary ?? '')
                    toast('Summary copied')
                  } catch {
                    toast('Clipboard unavailable')
                  }
                }}
              >
                <Copy aria-hidden="true" />
                Copy
              </button>
              <button className="primary" type="button" onClick={onNewAnalysis}>
                <Plus aria-hidden="true" />
                New Analysis
              </button>
            </div>
          </div>
          <p className="mri-summary-text">{result.summary}</p>
        </section>
      )}

      {(record.fields || record.method || record.status || record.missing || isFiniteNumber(record.confidence)) && (
        <section className="mri-panel mri-report-panel" aria-labelledby="mri-report-evidence-title">
          <div className="mri-section-heading">
            <div>
              <span className="mri-eyebrow">Source record</span>
              <h2 id="mri-report-evidence-title">Clinical report evidence</h2>
            </div>
          </div>
          <dl className="mri-context-grid mri-technical-grid">
            {record.method && (
              <div>
                <dt>Extraction method</dt>
                <dd>{record.method}</dd>
              </div>
            )}
            {record.status && (
              <div>
                <dt>Extraction status</dt>
                <dd>{record.status}</dd>
              </div>
            )}
            {isFiniteNumber(record.confidence) && (
              <div>
                <dt>Reported source support/confidence</dt>
                <dd>{record.confidence}</dd>
              </div>
            )}
            {record.missing?.length ? (
              <div>
                <dt>Missing fields</dt>
                <dd>{record.missing.join(', ')}</dd>
              </div>
            ) : null}
          </dl>
          <p className="mri-muted">
            Source support is not clinical correctness. OCR confidence, when present, is Tesseract’s
            mean word score out of 100.
          </p>
          <div className="mri-report-evidence">
            <h3>Structured extraction values</h3>
            {record.fields && <pre>{JSON.stringify(record.fields, null, 2)}</pre>}
            {record.text && <blockquote>{record.text}</blockquote>}
          </div>
        </section>
      )}

      <aside className="mri-research-disclaimer" role="note">
        <strong>Research and educational use only</strong>
        <p>
          This research prototype is not a medical diagnosis or a substitute for professional
          review. Model probabilities are uncalibrated when identified as softmax values and must
          not be interpreted as clinical confidence.
        </p>
      </aside>
    </div>
  )
}

