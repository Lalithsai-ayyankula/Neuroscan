export type ReviewFlaggingSummary = {
  rule_version: string
  threshold: number
  description: string
  total_images: number
  flagged: number
  unflagged: number
  total_valid: number
  unavailable: number
}

export function validReviewFlaggingSummary(
  value: unknown,
): ReviewFlaggingSummary | null {
  if (!value || typeof value !== 'object') return null
  const summary = value as Record<string, unknown>
  const counts = [
    summary['total_images'],
    summary['flagged'],
    summary['unflagged'],
    summary['total_valid'],
    summary['unavailable'],
  ]
  if (
    typeof summary['rule_version'] !== 'string' ||
    typeof summary['description'] !== 'string' ||
    typeof summary['threshold'] !== 'number' ||
    !Number.isFinite(summary['threshold']) ||
    summary['threshold'] < 0 ||
    summary['threshold'] > 1 ||
    counts.some((count) => typeof count !== 'number' || !Number.isSafeInteger(count) || count < 0)
  ) {
    return null
  }
  const typed = value as ReviewFlaggingSummary
  if (
    typed.flagged + typed.unflagged !== typed.total_valid ||
    typed.total_valid + typed.unavailable !== typed.total_images
  ) {
    return null
  }
  return typed
}

export function reviewFlagDonutStyle(summary: ReviewFlaggingSummary) {
  if (summary.total_valid === 0) {
    return 'conic-gradient(#e8edf0 0deg 360deg)'
  }
  const flaggedDegrees = (summary.flagged / summary.total_valid) * 360
  return `conic-gradient(var(--ws-error) 0deg ${flaggedDegrees}deg, var(--ws-teal) ${flaggedDegrees}deg 360deg)`
}
