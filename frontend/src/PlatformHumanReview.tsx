import { AlertCircle, ArrowRight, Check, Clock3, ExternalLink, RotateCcw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { shortId } from './format'

type ReviewStatus = 'resolved' | 'deferred' | 'open'

export type HumanReviewTask = {
  id: string
  item: string
  status: string
  discrepancy?: string | null
  reason?: string | null
  comment?: string | null
  study?: string | null
  locator?: string | null
  metadata?: Record<string, unknown> | null
  comparison?: string | null
  evidence?: Record<string, unknown> | null
  explanation?: string | null
  llm_explanation?: unknown
  source_b?: string | null
}

const comparisonLabels: Record<string, string> = {
  classification: 'MRI classification',
  study_date: 'Study date',
  modality: 'Imaging modality',
  accession: 'Accession',
  study_uid: 'Study identifier',
}

function comparisonLabel(value?: string | null) {
  if (!value) return 'Manual review'
  return comparisonLabels[value] ?? value.replaceAll('_', ' ')
}

function statusLabel(status: string) {
  if (status === 'resolved') return 'Reviewed'
  if (status === 'deferred') return 'Deferred'
  return 'Needs review'
}

function reasonText(task: HumanReviewTask) {
  if (task.explanation?.trim()) return task.explanation
  const reason = task.reason?.trim()
  if (!reason) return 'This item was sent for human review.'
  const parts = reason.split(' / ')
  if (task.comparison && parts[0] === task.comparison && parts.length > 2) {
    return parts.slice(1, -1).join(' / ') || parts[1]
  }
  return reason
}

function TechnicalDetails({ task }: { task: HumanReviewTask }) {
  return (
    <details className="human-review-technical">
      <summary>More details</summary>
      <dl>
        <div>
          <dt>Task ID</dt>
          <dd>{task.id}</dd>
        </div>
        <div>
          <dt>Source item</dt>
          <dd>{task.item}</dd>
        </div>
        {task.metadata && (
          <div>
            <dt>Record metadata</dt>
            <dd>{JSON.stringify(task.metadata)}</dd>
          </div>
        )}
        {task.evidence && (
          <div>
            <dt>Comparison evidence</dt>
            <dd>{JSON.stringify(task.evidence)}</dd>
          </div>
        )}
        {task.llm_explanation != null && (
          <div>
            <dt>Proposed explanation</dt>
            <dd>{JSON.stringify(task.llm_explanation)}</dd>
          </div>
        )}
      </dl>
    </details>
  )
}

function ReviewTaskCard({
  task,
  canReview,
  saving,
  onOpenRecord,
  onSave,
}: {
  task: HumanReviewTask
  canReview: boolean
  saving: boolean
  onOpenRecord: (id: string) => void
  onSave: (task: HumanReviewTask, status: ReviewStatus, comment: string, study?: string) => void
}) {
  const [comment, setComment] = useState(task.comment ?? '')
  const [studyId, setStudyId] = useState('')
  const [noteError, setNoteError] = useState('')

  const save = (status: ReviewStatus) => {
    if (!comment.trim()) {
      setNoteError('Add a short review note before saving.')
      return
    }
    setNoteError('')
    onSave(task, status, comment.trim(), studyId.trim() || undefined)
  }

  return (
    <article className="human-review-task">
      <div className="human-review-task-heading">
        <div>
          <span className={`human-review-status status-${task.status}`}>
            {statusLabel(task.status)}
          </span>
          <h2>{comparisonLabel(task.comparison)}</h2>
          <p>{reasonText(task)}</p>
        </div>
        {task.study && (
          <Link className="human-review-study-link" to={`/studies/${encodeURIComponent(task.study)}`}>
            Open study <ArrowRight aria-hidden="true" />
          </Link>
        )}
      </div>

      <div className="human-review-record">
        <span>Source record</span>
        <strong>{task.locator || `Record ${shortId(task.item)}`}</strong>
      </div>

      <div className="human-review-links">
        <button className="secondary" type="button" onClick={() => onOpenRecord(task.item)}>
          <ExternalLink aria-hidden="true" />
          Open source record
        </button>
        {task.source_b && task.source_b !== task.item && (
          <button className="secondary" type="button" onClick={() => onOpenRecord(task.source_b!)}>
            <ExternalLink aria-hidden="true" />
            Open related source
          </button>
        )}
      </div>

      {canReview ? (
        <section className="human-review-decision" aria-label="Record your review">
          <label htmlFor={`review-note-${task.id}`}>Review note <span>(required)</span></label>
          <textarea
            id={`review-note-${task.id}`}
            value={comment}
            maxLength={2000}
            onChange={(event) => {
              setComment(event.target.value)
              if (event.target.value.trim()) setNoteError('')
            }}
            placeholder="Briefly explain your decision"
            aria-describedby={noteError ? `review-note-error-${task.id}` : `review-note-help-${task.id}`}
            aria-invalid={Boolean(noteError)}
          />
          {noteError ? (
            <p className="human-review-note-error" id={`review-note-error-${task.id}`} role="alert">
              {noteError}
            </p>
          ) : (
            <p className="human-review-note-help" id={`review-note-help-${task.id}`}>
              A short note is saved with the review history.
            </p>
          )}

          {!task.discrepancy && !task.study && (
            <details className="human-review-link-study">
              <summary>Optional: link this record to a study</summary>
              <label htmlFor={`review-study-${task.id}`}>Existing study ID</label>
              <input
                id={`review-study-${task.id}`}
                value={studyId}
                onChange={(event) => setStudyId(event.target.value)}
                placeholder="Paste an existing study UUID"
              />
              <p>Leave this blank if you are not sure which study it belongs to.</p>
            </details>
          )}

          <div className="human-review-decision-actions">
            {task.status !== 'resolved' && (
              <button
                className="primary"
                type="button"
                disabled={saving}
                onClick={() => save('resolved')}
              >
                <Check aria-hidden="true" />
                Mark reviewed
              </button>
            )}
            {task.status !== 'deferred' && task.status !== 'resolved' && (
              <button
                className="secondary"
                type="button"
                disabled={saving}
                onClick={() => save('deferred')}
              >
                <Clock3 aria-hidden="true" />
                Defer for later
              </button>
            )}
            {(task.status === 'deferred' || task.status === 'resolved') && (
              <button
                className="secondary"
                type="button"
                disabled={saving}
                onClick={() => save('open')}
              >
                <RotateCcw aria-hidden="true" />
                Reopen review
              </button>
            )}
          </div>
        </section>
      ) : (
        <p className="human-review-readonly">
          <AlertCircle aria-hidden="true" />
          You can inspect this task, but your account cannot save review decisions.
        </p>
      )}

      <TechnicalDetails task={task} />
    </article>
  )
}

export function PlatformHumanReview({
  tasks,
  loading,
  error,
  canReview,
  saving,
  onRefresh,
  onOpenRecord,
  onSave,
  pager,
}: {
  tasks: HumanReviewTask[]
  loading: boolean
  error: string
  canReview: boolean
  saving: boolean
  onRefresh: () => void
  onOpenRecord: (id: string) => void
  onSave: (task: HumanReviewTask, status: ReviewStatus, comment: string, study?: string) => void
  pager?: ReactNode
}) {
  return (
    <section className="human-review-queue" aria-label="Human review queue">
      <div className="human-review-intro">
        <div>
          <h2>Review items needing attention</h2>
          <p>Open the source, add a note, then mark it reviewed or defer it.</p>
        </div>
        <button className="secondary" type="button" onClick={onRefresh} disabled={loading}>
          Refresh
        </button>
      </div>

      {loading && !tasks.length ? (
        <p className="human-review-state" role="status" aria-busy="true">
          Loading review items…
        </p>
      ) : error ? (
        <div className="human-review-error" role="alert">
          <p>Review items could not be loaded.</p>
          <span>{error}</span>
          <button className="secondary" type="button" onClick={onRefresh}>
            Try again
          </button>
        </div>
      ) : !tasks.length ? (
        <p className="human-review-state">No review items on this page.</p>
      ) : (
        <>
          <p className="human-review-count">
            Showing {tasks.length} {tasks.length === 1 ? 'item' : 'items'} on this page
          </p>
          <div className="human-review-list">
            {tasks.map((task) => (
              <ReviewTaskCard
                key={task.id}
                task={task}
                canReview={canReview}
                saving={saving}
                onOpenRecord={onOpenRecord}
                onSave={onSave}
              />
            ))}
          </div>
          {pager}
        </>
      )}
    </section>
  )
}
