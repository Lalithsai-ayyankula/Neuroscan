import { expect, test } from 'vitest'
import { candidate, matchesComparison, original } from './headMetrics'

test('aggregate counts match the two evaluation reports',()=>{
  expect(original).toMatchObject({test_sample_count:829,correct:739,missed:17,alarms:3})
  expect(candidate).toMatchObject({test_sample_count:829,correct:754,missed:11,alarms:10})
  expect(candidate.per_class.meningioma.recall).toBeCloseTo(.815)
  expect(candidate.f1_macro).toBeCloseTo(.90787024,7)
  expect(candidate.binary_abnormality.accuracy).toBeCloseTo(808/829)
})
test('different baseline or label order hides comparison',()=>{
  expect(matchesComparison(original)).toBe(true)
  expect(matchesComparison(candidate)).toBe(false)
  expect(matchesComparison({...original,classes:[...original.classes].reverse()})).toBe(false)
})
