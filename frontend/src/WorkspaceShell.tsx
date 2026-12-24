import { useEffect, useRef, type ReactNode, type RefObject } from 'react'
import {
  Activity,
  BrainCircuit,
  ChartColumn,
  ClipboardCheck,
  Download,
  Files,
  FolderSearch,
  Info,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  ScanLine,
  Settings,
  ShieldCheck,
  Sparkles,
  Workflow,
  X,
  type LucideIcon,
} from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import {
  platformNavigationGroups,
  type PlatformRouteId,
  type PlatformRouteMatch,
} from './platformRoutes'

const icons: Record<string, LucideIcon> = {
  Worklist: LayoutDashboard,
  'Single MRI': ScanLine,
  'Bulk MRI': Layers,
  'Bulk reports': Files,
  Processing: Workflow,
  Studies: FolderSearch,
  NeuroSync: BrainCircuit,
  'Human review': ClipboardCheck,
  Dataset: ChartColumn,
  'Model performance': ShieldCheck,
  Quality: Activity,
  Exports: Download,
  'Clinical Intelligence': Sparkles,
  Settings,
  About: Info,
}

type Props = {
  route: PlatformRouteMatch
  user?: { organization?: string; login?: string; role?: string }
  status: 'connecting' | 'connected' | 'unavailable'
  menuOpen: boolean
  onMenuToggle: () => void
  onMenuClose: () => void
  onLogout: () => void
  children: ReactNode
}

export function ResponsiveNavigation({
  open,
  onToggle,
  onClose,
  sidebarRef,
}: {
  open: boolean
  onToggle: () => void
  onClose: () => void
  sidebarRef: RefObject<HTMLElement | null>
}) {
  const toggleRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    const toggle = toggleRef.current
    const panel = sidebarRef.current
    const focusable = panel
      ? Array.from(
          panel.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])',
          ),
        )
      : []
    focusable[0]?.focus()
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose()
        return
      }
      if (event.key !== 'Tab' || !focusable.length) return
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      toggle?.focus()
    }
  }, [open, onClose, sidebarRef])

  return (
    <>
      <button
        className="mobile workspace-menu-toggle"
        type="button"
        ref={toggleRef}
        aria-label={open ? 'Close navigation' : 'Open navigation'}
        aria-expanded={open}
        aria-controls="workspace-sidebar"
        onClick={onToggle}
      >
        {open ? <X /> : <Menu />}
      </button>
      {open && (
        <button
          className="scrim"
          type="button"
          aria-label="Close navigation"
          onClick={onClose}
        />
      )}
    </>
  )
}

export function Sidebar({
  activeRoute,
  sidebarRef,
  onClose,
  onLogout,
}: {
  activeRoute: PlatformRouteId
  sidebarRef: RefObject<HTMLElement | null>
  onClose: () => void
  onLogout: () => void
}) {
  return (
    <aside
      ref={sidebarRef}
      id="workspace-sidebar"
      className="sidebar workspace-sidebar"
      aria-label="Primary navigation"
    >
      <Link className="brand" to="/worklist" onClick={onClose}>
        <BrainCircuit aria-hidden="true" />
        <span>
          NeuroScan <em>AI</em>
        </span>
      </Link>
      <nav aria-label="Workspace navigation">
        {platformNavigationGroups.map((group) => (
          <div className="workspace-nav-group" key={group.title}>
            <div className="group">{group.title}</div>
            {group.routes.map((route) => {
              const label = route.navigationLabel ?? route.title
              const Icon = icons[label] ?? Activity
              const studyPage = activeRoute.startsWith('study')
              const intelligencePage =
                label === 'Clinical Intelligence' && activeRoute === 'intelligence-study'
              return (
                <NavLink
                  key={route.id}
                  to={route.path.replace('/:jobId?', '')}
                  end={route.id !== 'studies'}
                  className={({ isActive }) =>
                    'workspace-nav-link' +
                    (isActive || (route.id === 'studies' && studyPage) || intelligencePage
                      ? ' is-active'
                      : '')
                  }
                  onClick={onClose}
                  aria-current={
                    route.id === activeRoute ||
                    (route.id === 'studies' && studyPage) ||
                    intelligencePage
                      ? 'page'
                      : undefined
                  }
                >
                  <Icon aria-hidden="true" />
                  <span>{label}</span>
                </NavLink>
              )
            })}
          </div>
        ))}
      </nav>
      <div className="side-end">
        <button type="button" onClick={onLogout}>
          <LogOut aria-hidden="true" />
          <span>Sign out</span>
        </button>
      </div>
    </aside>
  )
}

export function Breadcrumbs({ route }: { route: PlatformRouteMatch }) {
  const studyId = route.params.studyId
  if (studyId) {
    return (
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link to="/studies">Studies</Link>
        <span aria-hidden="true">/</span>
        <Link to={`/studies/${encodeURIComponent(studyId)}`}>
          Study {studyId.slice(0, 8)}
        </Link>
        {route.id !== 'study' && (
          <>
            <span aria-hidden="true">/</span>
            <span aria-current="page">{route.title}</span>
          </>
        )}
      </nav>
    )
  }
  return (
    <nav className="breadcrumbs" aria-label="Breadcrumb">
      <span>{route.section}</span>
      <span aria-hidden="true">/</span>
      <span aria-current="page">{route.title}</span>
    </nav>
  )
}

export function StudyContextHeader({ studyId }: { studyId: string }) {
  return (
    <section className="study-context" aria-label="Current study context">
      <div>
        <span className="study-context-label">Study context</span>
        <strong title={studyId}>Study {studyId.slice(0, 8)}</strong>
        <code>{studyId}</code>
      </div>
      <Link className="secondary" to="/studies">
        Change study
      </Link>
    </section>
  )
}

export function GlobalStatus({ status }: { status: Props['status'] }) {
  const label =
    status === 'connected'
      ? 'Workspace connected'
      : status === 'unavailable'
        ? 'Connection issue'
        : 'Connecting'
  return (
    <span className={`global-status status-${status}`} role="status">
      <span aria-hidden="true" />
      {label}
    </span>
  )
}

export function Topbar({
  route,
  user,
  status,
  menuOpen,
  onMenuToggle,
  onMenuClose,
  sidebarRef,
}: Pick<Props, 'route' | 'user' | 'status' | 'menuOpen' | 'onMenuToggle' | 'onMenuClose'> & {
  sidebarRef: RefObject<HTMLElement | null>
}) {
  return (
    <header className="topbar workspace-topbar">
      <ResponsiveNavigation
        open={menuOpen}
        onToggle={onMenuToggle}
        onClose={onMenuClose}
        sidebarRef={sidebarRef}
      />
      <div className="workspace-topbar-context">
        <Breadcrumbs route={route} />
        {user?.organization && <small>{user.organization}</small>}
      </div>
      {!route.id.startsWith('intelligence') && (
        <Link
          className="workspace-ai-link"
          to={route.params.studyId ? `/studies/${encodeURIComponent(route.params.studyId)}/intelligence` : '/intelligence/general'}
          aria-label={route.params.studyId ? 'Ask AI about this study' : 'Open AI assistant in general mode'}
          title={route.params.studyId ? 'Ask AI about this study' : 'AI assistant · General knowledge'}
        >
          <Sparkles size={16} aria-hidden="true" />
          <span>{route.params.studyId ? 'Ask about study' : 'AI assistant'}</span>
        </Link>
      )}
      <GlobalStatus status={status} />
      <div className="workspace-account">
        <span>{user?.login ?? 'Research user'}</span>
        {user?.role && <small>{user.role}</small>}
      </div>
    </header>
  )
}

export function PageHeader({
  title,
  description,
  children,
}: {
  title: string
  description: string
  children?: ReactNode
}) {
  return (
    <header className="heading workspace-page-header">
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {children && <div className="workspace-page-actions">{children}</div>}
    </header>
  )
}

export function WorkspaceShell({
  route,
  user,
  status,
  menuOpen,
  onMenuToggle,
  onMenuClose,
  onLogout,
  children,
}: Props) {
  const studyId = route.params.studyId
  const sidebarRef = useRef<HTMLElement>(null)
  return (
    <div className={`app-shell platform workspace-shell${menuOpen ? ' drawer' : ''}`}>
      <Sidebar
        activeRoute={route.id}
        sidebarRef={sidebarRef}
        onClose={onMenuClose}
        onLogout={onLogout}
      />
      <main>
        <Topbar
          route={route}
          user={user}
          status={status}
          menuOpen={menuOpen}
          onMenuToggle={onMenuToggle}
          onMenuClose={onMenuClose}
          sidebarRef={sidebarRef}
        />
        {studyId && <StudyContextHeader studyId={studyId} />}
        <div className="content workspace-content">{children}</div>
      </main>
    </div>
  )
}
