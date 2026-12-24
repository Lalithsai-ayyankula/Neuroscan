import { describe, expect, it } from 'vitest'
import { resolvePlatformRoute } from './platformRoutes'

describe('platform route resolution', () => {
  it.each([
    ['/worklist', 'worklist'],
    ['/intake/mri', 'single-mri'],
    ['/intake/mri/bulk', 'bulk-mri'],
    ['/intake/reports', 'bulk-reports'],
    ['/processing', 'processing'],
    ['/processing/job-123', 'processing'],
    ['/studies', 'studies'],
    ['/studies/study-123', 'study'],
    ['/studies/study-123/imaging', 'study-imaging'],
    ['/studies/study-123/reports', 'study-reports'],
    ['/reviews/neurosync', 'neurosync'],
    ['/reviews/human', 'human-review'],
    ['/research/dataset', 'dataset'],
    ['/research/model-performance', 'model-performance'],
    ['/research/quality', 'quality'],
    ['/exports', 'exports'],
    ['/intelligence/general', 'intelligence-general'],
    ['/studies/study-123/intelligence', 'intelligence-study'],
    ['/settings', 'settings'],
    ['/about', 'about'],
  ] as const)('resolves %s to the named %s route', (path, id) => {
    expect(resolvePlatformRoute(path)?.id).toBe(id)
  })

  it('keeps study-bound context explicit and distinct from general intelligence', () => {
    const studyRoute = resolvePlatformRoute('/studies/study-123/intelligence')
    const generalRoute = resolvePlatformRoute('/intelligence/general')

    expect(studyRoute?.params.studyId).toBe('study-123')
    expect(generalRoute?.params.studyId).toBeUndefined()
    expect(resolvePlatformRoute('/studies//intelligence')).toBeNull()
  })

  it('resolves processing job IDs from the URL rather than transient component state', () => {
    expect(resolvePlatformRoute('/processing/job-123')?.params.jobId).toBe('job-123')
  })

  it('does not resolve unknown or incomplete routes', () => {
    expect(resolvePlatformRoute('/missing-route')).toBeNull()
    expect(resolvePlatformRoute('/studies/study-123/unknown')).toBeNull()
  })
})
