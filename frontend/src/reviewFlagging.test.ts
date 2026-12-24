import { describe, expect, it } from 'vitest'
import {
  reviewFlagDonutStyle,
  validReviewFlaggingSummary,
} from './reviewFlagging'

const summary = {
  rule_version: 'low-confidence-review-v1',
  threshold: 0.6,
  description: 'Uncalibrated softmax heuristic.',
  total_images: 10,
  flagged: 3,
  unflagged: 2,
  total_valid: 5,
  unavailable: 5,
}

describe('dashboard review flag analytics', () => {
  it('uses only valid flagged and unflagged results for the donut', () => {
    const validated = validReviewFlaggingSummary(summary)
    if (!validated) throw new Error('Expected the valid summary to be accepted')

    expect(validated.total_valid).toBe(5)
    expect(reviewFlagDonutStyle(validated)).toContain('216deg')
    expect(reviewFlagDonutStyle(validated)).toContain('var(--ws-teal)')
  })

  it('rejects aggregates whose counts do not reconcile', () => {
    expect(
      validReviewFlaggingSummary({ ...summary, total_valid: 6 }),
    ).toBeNull()
    expect(
      validReviewFlaggingSummary({ ...summary, total_images: 9 }),
    ).toBeNull()
  })

  it('renders a neutral empty donut when there are no valid flag results', () => {
    const empty = validReviewFlaggingSummary({
      ...summary,
      total_images: 2,
      flagged: 0,
      unflagged: 0,
      total_valid: 0,
      unavailable: 2,
    })
    if (!empty) throw new Error('Expected the empty summary to be accepted')

    expect(reviewFlagDonutStyle(empty)).toBe(
      'conic-gradient(#e8edf0 0deg 360deg)',
    )
  })

  it('rejects invalid configured thresholds', () => {
    expect(
      validReviewFlaggingSummary({ ...summary, threshold: Number.NaN }),
    ).toBeNull()
    expect(
      validReviewFlaggingSummary({ ...summary, threshold: 1.1 }),
    ).toBeNull()
  })
})
