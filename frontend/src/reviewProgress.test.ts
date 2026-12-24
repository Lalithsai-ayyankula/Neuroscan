import { expect, test } from 'vitest'
import { reviewProgress } from './reviewProgress'

test('counts come from the entire organization even with a partial preview', () => {
  expect(reviewProgress({reviews:60,completed_reviews:109,deferred_reviews:8},[]))
    .toEqual({total:169,completed:109,open:52,deferred:8})
})
test('zero and all completed are real totals', () => {
  expect(reviewProgress({reviews:0,completed_reviews:0,deferred_reviews:0},null)?.total).toBe(0)
  expect(reviewProgress({reviews:0,completed_reviews:7,deferred_reviews:0},null)?.total).toBe(7)
})
test('legacy results require a complete consistent page', () => {
  expect(reviewProgress({reviews:1},[{status:'resolved'},{status:'deferred'}]))
    .toEqual({completed:1,open:0,deferred:1,total:2})
  expect(reviewProgress({reviews:0},Array(50).fill({status:'resolved'}))).toBeNull()
  expect(reviewProgress({reviews:2},[{status:'open'}])).toBeNull()
  expect(reviewProgress({reviews:0},null)).toBeNull()
})
test('invalid totals are never treated as zero', () => {
  expect(reviewProgress({reviews:3,completed_reviews:-1,deferred_reviews:0},[])).toBeNull()
  expect(reviewProgress({reviews:0,completed_reviews:1,deferred_reviews:2},[])).toBeNull()
})
