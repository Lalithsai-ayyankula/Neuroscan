import { matchPath } from 'react-router-dom'

export type PlatformScreen =
  | 'worklist'
  | 'single-mri'
  | 'bulk-mri'
  | 'bulk-reports'
  | 'processing'
  | 'records'
  | 'neurosync'
  | 'human-review'
  | 'dataset'
  | 'model-performance'
  | 'quality'
  | 'exports'
  | 'intelligence-general'
  | 'intelligence-study'
  | 'settings'
  | 'about'

export type PlatformRouteId =
  | 'worklist'
  | 'single-mri'
  | 'bulk-mri'
  | 'bulk-reports'
  | 'processing'
  | 'studies'
  | 'study'
  | 'study-imaging'
  | 'study-reports'
  | 'neurosync'
  | 'human-review'
  | 'dataset'
  | 'model-performance'
  | 'quality'
  | 'exports'
  | 'intelligence-general'
  | 'intelligence-study'
  | 'settings'
  | 'about'

export type PlatformRouteDefinition = {
  id: PlatformRouteId
  path: string
  title: string
  description: string
  screen: PlatformScreen
  section: string
  navigationGroup?: 'Workspace' | 'Clinical Review' | 'Intelligence' | 'Research' | 'Administration'
  navigationLabel?: string
}

export type PlatformRouteMatch = PlatformRouteDefinition & {
  params: Record<string, string | undefined>
}

export const platformRoutes: PlatformRouteDefinition[] = [
  {
    id: 'worklist',
    path: '/worklist',
    title: 'Worklist',
    description: 'Recent imports and workspace activity.',
    screen: 'worklist',
    section: 'Workspace',
    navigationGroup: 'Workspace',
    navigationLabel: 'Worklist',
  },
  {
    id: 'single-mri',
    path: '/intake/mri',
    title: 'Single MRI',
    description: 'Import one MRI image for research processing.',
    screen: 'single-mri',
    section: 'Intake',
    navigationGroup: 'Clinical Review',
    navigationLabel: 'Single MRI',
  },
  {
    id: 'bulk-mri',
    path: '/intake/mri/bulk',
    title: 'Bulk MRI',
    description: 'Submit MRI images and an optional manifest.',
    screen: 'bulk-mri',
    section: 'Intake',
    navigationGroup: 'Clinical Review',
    navigationLabel: 'Bulk MRI',
  },
  {
    id: 'bulk-reports',
    path: '/intake/reports',
    title: 'Bulk reports',
    description: 'Submit clinical reports for extraction.',
    screen: 'bulk-reports',
    section: 'Intake',
    navigationGroup: 'Clinical Review',
    navigationLabel: 'Bulk reports',
  },
  {
    id: 'processing',
    path: '/processing/:jobId?',
    title: 'Processing center',
    description: 'Review import progress, item status, and available actions.',
    screen: 'processing',
    section: 'Workspace',
    navigationGroup: 'Workspace',
    navigationLabel: 'Processing',
  },
  {
    id: 'studies',
    path: '/studies',
    title: 'Studies',
    description: 'Search records and open an explicit study context.',
    screen: 'records',
    section: 'Workspace',
    navigationGroup: 'Workspace',
    navigationLabel: 'Studies',
  },
  {
    id: 'study',
    path: '/studies/:studyId',
    title: 'Study workspace',
    description: 'Records associated with this study.',
    screen: 'records',
    section: 'Studies',
  },
  {
    id: 'study-imaging',
    path: '/studies/:studyId/imaging',
    title: 'Study imaging',
    description:
      'Study-scoped records; MRI results appear where available. Record types are returned unchanged by the platform API.',
    screen: 'records',
    section: 'Studies',
  },
  {
    id: 'study-reports',
    path: '/studies/:studyId/reports',
    title: 'Study reports',
    description:
      'Study-scoped records; report extractions appear where available. The platform API has no separate report-only filter.',
    screen: 'records',
    section: 'Studies',
  },
  {
    id: 'neurosync',
    path: '/reviews/neurosync',
    title: 'NeuroSync',
    description: 'Compare source evidence without treating either source as authoritative.',
    screen: 'neurosync',
    section: 'Review',
    navigationGroup: 'Clinical Review',
    navigationLabel: 'NeuroSync',
  },
  {
    id: 'human-review',
    path: '/reviews/human',
    title: 'Human review',
    description: 'Open the source, add a short note, and record a review decision.',
    screen: 'human-review',
    section: 'Review',
    navigationGroup: 'Clinical Review',
    navigationLabel: 'Human review',
  },
  {
    id: 'dataset',
    path: '/research/dataset',
    title: 'Dataset intelligence',
    description: 'Explore available dataset summaries.',
    screen: 'dataset',
    section: 'Research',
    navigationGroup: 'Research',
    navigationLabel: 'Dataset',
  },
  {
    id: 'model-performance',
    path: '/research/model-performance',
    title: 'Model performance',
    description: 'Review held-out model metrics and class-level performance.',
    screen: 'model-performance',
    section: 'Research',
    navigationGroup: 'Research',
    navigationLabel: 'Model performance',
  },
  {
    id: 'quality',
    path: '/research/quality',
    title: 'Research quality',
    description: 'Quality information available in the platform workspace.',
    screen: 'quality',
    section: 'Research',
    navigationGroup: 'Research',
    navigationLabel: 'Quality',
  },
  {
    id: 'exports',
    path: '/exports',
    title: 'Reports and exports',
    description: 'Generate organization exports and review export batches.',
    screen: 'exports',
    section: 'Workspace',
    navigationGroup: 'Administration',
    navigationLabel: 'Exports',
  },
  {
    id: 'intelligence-general',
    path: '/intelligence/general',
    title: 'Clinical Intelligence',
    description: 'Explore the local reference collection without a patient study attached.',
    screen: 'intelligence-general',
    section: 'Intelligence',
    navigationGroup: 'Intelligence',
    navigationLabel: 'Clinical Intelligence',
  },
  {
    id: 'intelligence-study',
    path: '/studies/:studyId/intelligence',
    title: 'Clinical Intelligence',
    description: 'Ask about evidence associated with this study.',
    screen: 'intelligence-study',
    section: 'Studies',
  },
  {
    id: 'settings',
    path: '/settings',
    title: 'Settings',
    description: 'Workspace account and configuration information.',
    screen: 'settings',
    section: 'Workspace',
    navigationGroup: 'Administration',
    navigationLabel: 'Settings',
  },
  {
    id: 'about',
    path: '/about',
    title: 'About and limitations',
    description: 'Intended use and research limitations.',
    screen: 'about',
    section: 'Workspace',
    navigationGroup: 'Administration',
    navigationLabel: 'About',
  },
]

const navigationGroupOrder: NonNullable<PlatformRouteDefinition['navigationGroup']>[] = [
  'Workspace',
  'Clinical Review',
  'Intelligence',
  'Research',
  'Administration',
]

export const platformNavigationGroups = navigationGroupOrder.map((title) => ({
  title,
  routes: platformRoutes.filter((route) => route.navigationGroup === title),
}))

export function resolvePlatformRoute(pathname: string): PlatformRouteMatch | null {
  for (const route of platformRoutes) {
    const match = matchPath({ path: route.path, end: true }, pathname)
    if (match) return { ...route, params: match.params }
  }
  return null
}
