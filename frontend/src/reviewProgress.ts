export type ProgressCounts = { completed: number; open: number; deferred: number; total: number }
type Totals = { reviews: number; completed_reviews?: number; deferred_reviews?: number }

const valid = (count: unknown): count is number =>
  typeof count === 'number' && Number.isSafeInteger(count) && count >= 0

export function reviewProgress(totals: Totals, preview: {status:string}[] | null): ProgressCounts | null {
  const pending = totals.reviews
  let completed = totals.completed_reviews
  let deferred = totals.deferred_reviews
  if (!valid(pending)) return null
  // Older servers return at most 50 tasks. Never extrapolate from a full page.
  if (completed === undefined && deferred === undefined) {
    if (!preview || preview.length >= 50 ||
        preview.some(t => !['resolved','open','deferred'].includes(t.status))) return null
    completed = preview.filter(t => t.status === 'resolved').length
    deferred = preview.filter(t => t.status === 'deferred').length
    if (preview.length - completed !== pending) return null
  }
  if (!valid(completed) || !valid(deferred) || deferred > pending || !valid(pending + completed)) return null
  return { completed, deferred, open: pending - deferred, total: pending + completed }
}
