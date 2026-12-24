import { expect, test } from 'vitest'
import { parseLookup } from './recordLookup'

test('preserves exact identifiers in workspace searches', () => {
  expect(parseLookup('Show records for patient DEMO-P1')).toEqual({kind:'patient',identifier:'DEMO-P1'})
  expect(parseLookup('Study ID: S 123')).toEqual({kind:'study',identifier:'S 123'})
  expect(parseLookup('Find accession Ab-1')?.identifier).toBe('Ab-1')
  expect(parseLookup('Record ID: abc')?.kind).toBe('record')
})
test('ordinary clinical questions stay in chat', () => {
  expect(parseLookup('What does the report say?')).toBeNull()
  expect(parseLookup('Patient findings are uncertain')).toBeNull()
  expect(parseLookup('Patient ID: ')).toBeNull()
})
