import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { BrainCircuit, Download, RefreshCw, ScanLine, Send, Upload, X } from 'lucide-react'
import {
  BrowserRouter,
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router-dom'
import { ModelPerformance } from './HeadComparison'
import { Intelligence, type Context } from './Intelligence'
import { shortId } from './format'
import { PlatformMriReview } from './PlatformMriReview'
import { PlatformReportReview } from './PlatformReportReview'
import { PlatformHumanReview, type HumanReviewTask } from './PlatformHumanReview'
import {
  resolvePlatformRoute,
  type PlatformRouteMatch,
} from './platformRoutes'
import { PageHeader, WorkspaceShell } from './WorkspaceShell'
import {
  StudyWorklist,
  WorklistDashboard,
  type PlatformOverview,
  type PlatformRecord,
  type PlatformReviewItem,
} from './PlatformWorklists'
import './platform.css'
import './workspacePolish.css'

const base = '/api/platform'
const emptyRows: any[] = []
const emptyFiles: File[] = []

function useRouteValue<T>(routeKey: string, initialValue: T) {
  const [stored, setStored] = useState({ routeKey, value: initialValue })
  const value = stored.routeKey === routeKey ? stored.value : initialValue
  const setValue = useCallback(
    (next: T) => setStored({ routeKey, value: next }),
    [routeKey],
  )
  return [value, setValue] as const
}

async function request(path: string, init: RequestInit = {}, binary = false) {
  const res = await fetch(base + path, {
    ...init,
    headers: { ...init.headers, Authorization: 'Bearer ' + sessionStorage.getItem('ns-session') },
  })
  if (!res.ok) {
    if (res.status === 401 && path !== '/login') {
      sessionStorage.removeItem('ns-session')
      location.reload()
    }
    const detail = await res.json().catch(() => null)
    throw Error(
      typeof detail?.detail === 'string'
        ? detail.detail
        : 'Request failed (' + res.status + '). Check the input and retry.',
    )
  }
  return binary ? res.blob() : res.json()
}
function loadMriImage(recordId: string, part: 'preview' | 'overlay') {
  return request(
    '/items/' + encodeURIComponent(recordId) + '/' + part,
    {},
    true,
  ).then((value: unknown) => {
    if (!(value instanceof Blob)) throw new Error('The image API did not return binary content.')
    return value
  })
}
function loadReportText(recordId: string): Promise<string> {
  return request('/items/' + encodeURIComponent(recordId) + '/text', {}, true).then(
    (value: unknown) => {
      if (!(value instanceof Blob)) throw new Error('The report API did not return text content.')
      return value.text()
    },
  )
}
const post = (path: string, body: unknown) =>
  request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
function Fields({ data }: { data: any }) {
  return (
    <dl className="data-list">
      {Object.entries(data ?? {}).map(([name, value]) => (
        <div key={name}>
          <dt>{name.replaceAll('_', ' ')}</dt>
          <dd>
            {value == null
              ? 'Missing'
              : typeof value === 'object'
                ? JSON.stringify(value)
                : String(value)}
          </dd>
        </div>
      ))}
    </dl>
  )
}
function Login({ onLogin }: { onLogin: () => void }) {
  const [error, setError] = useState('')
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    try {
      const result = await post('/login', Object.fromEntries(new FormData(e.currentTarget)))
      sessionStorage.setItem('ns-session', result.token)
      onLogin()
    } catch (err) {
      setError(String(err))
    }
  }
  return (
    <div className="login-screen">
      <form className="card review-actions" onSubmit={submit}>
        <BrainCircuit />
        <h1>NeuroScan AI</h1>
        <p>Sign in to your research workspace.</p>
        <label>
          Username
          <input required name="login" autoComplete="username" />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            required
            minLength={12}
            autoComplete="current-password"
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button className="primary full">Sign in</button>
      </form>
    </div>
  )
}

function assistantPath(context: Context) {
  const path = context.study
    ? `/studies/${encodeURIComponent(context.study)}/intelligence`
    : '/intelligence/general'
  const params = new URLSearchParams()
  if (context.flag) params.set('flag', context.flag)
  if (context.conversation) params.set('conversation', context.conversation)
  const query = params.toString()
  return query ? `${path}?${query}` : path
}

function Workspace({
  route,
  onLogout,
}: {
  route: PlatformRouteMatch
  onLogout: () => void
}) {
  const location = useLocation()
  const navigate = useNavigate()
  const routeKey = location.pathname + location.search
  const screen = route.screen
  const study = route.params.studyId ?? ''
  const job = route.params.jobId ?? ''
  const singleReturn = new URLSearchParams(location.search).get('single') === '1'
  const assistantParams = new URLSearchParams(location.search)
  const assistant: Context = {
    study: screen === 'intelligence-study' ? study : null,
    flag: assistantParams.get('flag') ?? undefined,
    conversation: assistantParams.get('conversation') ?? undefined,
  }
  const [dashboard, setDashboard] = useState<PlatformOverview | null>(null)
  const [dashboardError, setDashboardError] = useState('')
  const [metrics, setMetrics] = useState<any>()
  const [rows, setRows] = useRouteValue(routeKey, emptyRows)
  const [selected, setSelected] = useRouteValue<any>(routeKey, undefined)
  const [query, setQuery] = useRouteValue(
    routeKey,
    new URLSearchParams(location.search).get('query') ?? '',
  )
  const [offset, setOffset] = useRouteValue(routeKey, 0)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [recordLoadError, setRecordLoadError] = useRouteValue(routeKey, '')
  const [reviewLoadError, setReviewLoadError] = useRouteValue(routeKey, '')
  const [recentRecords, setRecentRecords] = useRouteValue<PlatformRecord[] | null>(
    routeKey,
    null,
  )
  const [recentRecordsLoading, setRecentRecordsLoading] = useRouteValue(routeKey, true)
  const [recentRecordsError, setRecentRecordsError] = useRouteValue(routeKey, '')
  const [reviewItems, setReviewItems] = useRouteValue<PlatformReviewItem[] | null>(
    routeKey,
    null,
  )
  const [reviewItemsLoading, setReviewItemsLoading] = useRouteValue(routeKey, true)
  const [reviewItemsError, setReviewItemsError] = useRouteValue(routeKey, '')
  const [message, setMessage] = useRouteValue(routeKey, '')
  const [menu, setMenu] = useRouteValue(routeKey, false)
  const [connectionStatus, setConnectionStatus] = useState<
    'connecting' | 'connected' | 'unavailable'
  >('connecting')
  const [files, setFiles] = useRouteValue(routeKey, emptyFiles)
  const [manifest, setManifest] = useRouteValue<File | undefined>(routeKey, undefined)
  const [requestKey, setRequestKey] = useRouteValue(routeKey, crypto.randomUUID())
  const [revision, refresh] = useState(0)
  const fail = useCallback((err: unknown) => setMessage(String(err)), [setMessage])
  const closeMenu = useCallback(() => setMenu(false), [setMenu])
  const toggleMenu = useCallback(() => setMenu(!menu), [menu, setMenu])
  const refreshWorklist = useCallback(() => {
    setDashboardError('')
    setRecentRecordsError('')
    setRecentRecordsLoading(true)
    setReviewItemsError('')
    setReviewItemsLoading(true)
    refresh((value) => value + 1)
  }, [
    setRecentRecordsError,
    setRecentRecordsLoading,
    setReviewItemsError,
    setReviewItemsLoading,
  ])
  const go = useCallback((path: string, replace = false) => {
    navigate(path, { replace })
    setMenu(false)
    window.scrollTo(0, 0)
  }, [navigate, setMenu])

  const view = (id: string) => {
    go('/studies?query=' + encodeURIComponent(id))
  }
  const ask = (context: Context) => {
    go(assistantPath(context))
  }
  useEffect(() => {
    let active = true
    let timer = 0
    const poll = async () => {
      try {
        const result = (await request('/overview')) as PlatformOverview
        if (!active) return
        setDashboard(result)
        setDashboardError('')
        setConnectionStatus('connected')
        if (singleReturn && screen === 'processing' && job) {
          const batch = result.batches.find((b: any) => b.id === job)
          if (batch?.completed) {
            const items = await request('/jobs/' + encodeURIComponent(job))
            if (active) {
              if (items[0]?.id) go('/studies?query=' + encodeURIComponent(items[0].id), true)
            }
          }
        }
      } catch (err) {
        if (active) {
          setConnectionStatus('unavailable')
          if (screen === 'worklist') setDashboardError(String(err))
          else fail(err)
        }
      }
      if (active) timer = window.setTimeout(poll, screen === 'processing' ? 1500 : 7000)
    }
    void poll()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [screen, revision, fail, singleReturn, job, go])
  useEffect(() => {
    if (screen !== 'worklist') return
    let active = true
    void request('/records?offset=0')
      .then((result) => {
        if (active) {
          setRecentRecords(result as PlatformRecord[])
          setRecentRecordsError('')
        }
      })
      .catch((err) => {
        if (active) setRecentRecordsError(String(err))
      })
      .finally(() => {
        if (active) setRecentRecordsLoading(false)
      })
    return () => {
      active = false
    }
  }, [screen, revision, setRecentRecords, setRecentRecordsError, setRecentRecordsLoading])
  useEffect(() => {
    if (screen !== 'worklist') return
    let active = true
    void request('/reviews?cross=false&offset=0')
      .then((result) => {
        if (active) {
          setReviewItems(result as PlatformReviewItem[])
          setReviewItemsError('')
        }
      })
      .catch((err) => {
        if (active) setReviewItemsError(String(err))
      })
      .finally(() => {
        if (active) setReviewItemsLoading(false)
      })
    return () => {
      active = false
    }
  }, [
    screen,
    revision,
    setReviewItems,
    setReviewItemsError,
    setReviewItemsLoading,
  ])
  useEffect(() => {
    let active = true
    let timer = 0
    const load = async () => {
      const path =
        screen === 'records'
          ? '/records?query=' +
            encodeURIComponent(query) +
            (study ? '&study=' + encodeURIComponent(study) : '') +
            '&offset=' +
            offset
          : screen === 'neurosync' || screen === 'human-review'
            ? '/reviews?cross=' + (screen === 'neurosync') + '&offset=' + offset
            : screen === 'processing' && job
              ? '/jobs/' + encodeURIComponent(job) + '?offset=' + offset
              : screen === 'model-performance'
                ? '/metrics'
                : ''
      if (!path) return
      try {
        const result = await request(path)
        if (active) {
          if (screen === 'model-performance') setMetrics(result)
          else {
            setRows(result)
            if (screen === 'records') setRecordLoadError('')
            if (screen === 'human-review' || screen === 'neurosync') setReviewLoadError('')
          }
          if (screen === 'processing' && job) timer = window.setTimeout(load, 1800)
        }
      } catch (err) {
        if (active) {
          if (screen === 'records') setRecordLoadError(String(err))
          else if (screen === 'human-review' || screen === 'neurosync') {
            setReviewLoadError(String(err))
          } else fail(err)
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    timer = window.setTimeout(() => {
      if (active) {
        setLoading(true)
        void load().finally(() => {
          if (active) setLoading(false)
        })
      }
    }, 100)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [query, offset, screen, job, study, revision, fail, setRows, setRecordLoadError, setReviewLoadError])
  const user = dashboard?.user
  const admin = user?.role === 'admin'
  const write = admin || user?.role === 'reviewer'
  const action = async (fn: () => Promise<void>) => {
    setBusy(true)
    setMessage('')
    try {
      await fn()
      refresh((v) => v + 1)
    } catch (err) {
      fail(err)
    } finally {
      setBusy(false)
    }
  }
  const download = (id: string, part: string, name: string) =>
    action(async () => {
      const blob = await request('/items/' + id + '/' + part, {}, true)
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = name
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 2000)
    })
  const upload = (kind: string) =>
    action(async () => {
      const body = new FormData()
      files.forEach((f) => body.append('files', f))
      if (manifest) body.append('manifest', manifest)
      const result = await request('/batches/' + kind, {
        method: 'POST',
        body,
        headers: { 'Idempotency-Key': requestKey },
      })
      const wasSingle = screen === 'single-mri'
      go(
        `/processing/${encodeURIComponent(result.id)}${wasSingle ? '?single=1' : ''}`,
      )
    })
  const batches = dashboard?.batches ?? []
  const size = screen === 'processing' ? 100 : 50
  const pager = (
    <div className="pager">
      <button disabled={!offset} onClick={() => setOffset(offset - size)}>
        Previous
      </button>
      Page {1 + offset / size}
      <button disabled={rows.length < size} onClick={() => setOffset(offset + size)}>
        Next
      </button>
    </div>
  )
  const openJob = (id: string) => go(`/processing/${encodeURIComponent(id)}`)
  const batchList = (
    <section className="card records">
      <div className="card-title">
        <h2>Recent batches</h2>
        <button className="link" onClick={() => refresh((x) => x + 1)}>
          Refresh
        </button>
      </div>
      {batches.length ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Batch</th>
                <th>Workflow</th>
                <th>Processed</th>
                <th>Duplicates</th>
                <th>Failures</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {batches.slice(0, screen === 'worklist' ? 5 : 100).map((b: any) => (
                <tr key={b.id}>
                  <td>
                    <button className="link" onClick={() => openJob(b.id)}>
                      {shortId(b.id)}
                    </button>
                    <small>{new Date(b.created).toLocaleString()}</small>
                  </td>
                  <td>{b.kind}</td>
                  <td>
                    {b.completed} / {b.total}
                  </td>
                  <td>{b.duplicates}</td>
                  <td>{b.failed}</td>
                  <td>
                    <span className={'pill ' + (b.failed ? 'flagged' : b.pending ? 'pending' : '')}>
                      {b.cancelled
                        ? 'Cancelled'
                        : b.pending
                          ? 'Processing'
                          : b.failed
                            ? b.completed
                              ? 'Partial failure'
                              : 'Failed'
                            : 'Finished'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="empty">No batches submitted.</p>
      )}
    </section>
  )
  const current = batches.find((b: any) => b.id === job)
  return (
    <WorkspaceShell
      route={route}
      user={user}
      status={connectionStatus}
      menuOpen={menu}
      onMenuToggle={toggleMenu}
      onMenuClose={closeMenu}
      onLogout={async () => {
        try {
          await post('/logout', {})
        } finally {
          sessionStorage.removeItem('ns-session')
          onLogout()
        }
      }}
    >
          {message && (
            <button role="alert" className="note" onClick={() => setMessage('')}>
              {message}
              <X />
            </button>
          )}
          {!dashboard ? (
            <p>Connecting to the workspace…</p>
          ) : (
            <>
              <PageHeader
                title={
                  screen === 'worklist'
                    ? 'Dashboard'
                    : screen === 'records' && selected?.kind === 'mri'
                      ? 'MRI review workspace'
                      : route.title
                }
                description={
                  screen === 'worklist'
                    ? 'MRI analysis, clinical review and workspace activity'
                    : screen === 'records' && selected?.kind === 'mri'
                      ? 'Research-only review of the stored MRI preview, model output, and Grad-CAM overlay.'
                    : route.description
                }
              >
                {screen === 'worklist' && (
                  <>
                    {write && (
                      <Link className="primary dashboard-analyze-action" to="/intake/mri">
                        <ScanLine aria-hidden="true" />
                        Analyze MRI
                      </Link>
                    )}
                    <button
                      className="secondary"
                      type="button"
                      onClick={refreshWorklist}
                    >
                      <RefreshCw aria-hidden="true" />
                      Refresh
                    </button>
                  </>
                )}
              </PageHeader>
              {busy && <progress aria-label="Saving request" />}
              {(screen === 'intelligence-general' || screen === 'intelligence-study') && (
                <Intelligence
                  key={`${assistant.study ?? 'general'}:${assistant.flag ?? ''}:${assistant.conversation ?? ''}`}
                  request={request}
                  initial={assistant}
                  onContextChange={(context) => go(assistantPath(context))}
                />
              )}
              {screen === 'worklist' && (
                <WorklistDashboard
                  overview={dashboard}
                  overviewError={dashboardError}
                  overviewLoading={!dashboard && !dashboardError}
                  recentRecords={recentRecords}
                  recentRecordsError={recentRecordsError}
                  recentRecordsLoading={recentRecordsLoading}
                  reviewItems={reviewItems}
                  reviewItemsError={reviewItemsError}
                  reviewItemsLoading={reviewItemsLoading}
                  canWrite={write}
                  onRefresh={refreshWorklist}
                  onOpenStudy={(id) => go(`/studies/${encodeURIComponent(id)}`)}
                  onInspectRecord={view}
                  onInspectReviewRecord={view}
                />
              )}
              {screen === 'dataset' && (
                <div className="metrics-grid">
                  {Object.entries(dashboard.totals).map(([k, v]) => (
                    <div className="metric-card" key={k}>
                      <div>
                        <span>{k}</span>
                        <h2>{String(v)}</h2>
                      </div>
                    </div>
                  ))}
                </div>
              )}
              {screen === 'worklist' && admin && (
                <details className="card">
                  <summary>Workspace access</summary>
                  <p>
                    Create a separate account for each reviewer. Viewers can inspect records. Reviewers
                    can also submit files and decisions. Administrators manage users and organization
                    exports.
                  </p>
                  <form
                    className="review-actions"
                    onSubmit={(event) => {
                      event.preventDefault()
                      const form = event.currentTarget
                      const values = Object.fromEntries(new FormData(form))
                      void action(async () => {
                        await post('/users', values)
                        form.reset()
                        setMessage('Workspace account created')
                      })
                    }}
                  >
                    <label>
                      New username
                      <input required maxLength={80} name="login" autoComplete="off" />
                    </label>
                    <label>
                      New password
                      <input
                        required
                        type="password"
                        name="password"
                        minLength={12}
                        maxLength={256}
                        autoComplete="new-password"
                      />
                    </label>
                    <div className="inline">
                      <select name="role" aria-label="Account role">
                        <option value="viewer">Viewer</option>
                        <option value="reviewer">Reviewer</option>
                        <option value="admin">Administrator</option>
                      </select>
                      <button className="primary" disabled={busy}>
                        Create account
                      </button>
                    </div>
                  </form>
                </details>
              )}
              {(screen === 'single-mri' ||
                screen === 'bulk-mri' ||
                screen === 'bulk-reports') && (
                <section className="card intake-card" key={screen}>
                  <div className="intake-files">
                  <h2>{screen === 'bulk-reports' ? 'Import reports' : screen === 'single-mri' ? 'Import an MRI image' : 'Import MRI images'}</h2>
                  <p>
                    {screen === 'bulk-reports'
                      ? 'PDF, scanned PDF, DOCX, CSV or XLSX. Each spreadsheet row becomes one report.'
                      : 'JPEG, PNG, WebP or uncompressed single-frame MR DICOM.'}
                    {screen === 'bulk-mri' ? ' ZIP image archives are supported.' : ''}
                  </p>
                  <label className="import intake-picker">
                    <Upload aria-hidden="true" />
                    <strong>{files.length ? (files.length === 1 ? files[0].name : files.length + ' files selected') : 'Drop ' + (screen === 'single-mri' ? 'an image' : 'files') + ' here'}</strong>
                    <span className="secondary">{files.length ? 'Change selection' : 'Browse files'}</span>
                    <input
                      type="file"
                      aria-label={screen === 'single-mri' ? 'Choose an image' : 'Choose files'}
                      multiple={screen !== 'single-mri'}
                      onChange={(e) => {
                        setFiles(Array.from(e.target.files ?? []))
                        setRequestKey(crypto.randomUUID())
                      }}
                    />
                  </label>
                  <p aria-live="polite">{files.length > 0 && files.length + ' selected · '}10 MB per file{screen === 'bulk-mri' && ' · 100 MB per ZIP'}{screen !== 'single-mri' && ' · 200 MB total'}</p>
                  {files.length > 1 && <details className="intake-list"><summary>View selected files</summary>
                    <ul>{files.map((f,i)=><li key={i}>{f.name} · {(f.size/1048576).toFixed(2)} MB</li>)}</ul>
                  </details>}
                  </div>
                  <div className="intake-options">
                  <h2>Study matching</h2>
                  {screen !== 'bulk-reports' && (
                    <label>
                      Optional manifest (CSV or XLSX)
                      <input
                        type="file"
                        accept=".csv,.xlsx"
                        onChange={(e) => {
                          setManifest(e.target.files?.[0])
                          setRequestKey(crypto.randomUUID())
                        }}
                      />
                    </label>
                  )}
                  <p className="note">
                    {screen !== 'bulk-reports'
                      ? 'Match file to the exact filename or ZIP member path. '
                      : ''}
                    Missing or conflicting identifiers are routed to review.
                  </p>
                  <details className="intake-fields"><summary>Matching fields</summary>
                    <p>Use patient_id, study_id, accession, study_uid, study_date, modality and classification.</p>
                  </details>
                  <p>Local Ollama processing {dashboard.local_llm ? 'enabled' : 'disabled'}.</p>
                  <button
                    className="primary full"
                    disabled={!write || busy || !files.length}
                    onClick={() => upload(screen === 'bulk-reports' ? 'reports' : 'mri')}
                  >
                    <Send />
                    Submit for processing
                  </button>
                  </div>
                </section>
              )}
              {screen === 'processing' && (
                <>
                  {loading && <p>Loading processing history...</p>}
                  {current && job && (
                    <section className="card">
                      <div className="card-title">
                        <h2>Batch {shortId(job)}</h2>
                        {write &&
                          (current.kind !== 'export' || admin) &&
                          Boolean(current.pending || current.failed || current.cancelled) && (
                            <button
                              disabled={busy}
                              className="secondary"
                              onClick={() =>
                                action(async () => {
                                  await post(
                                    '/jobs/' +
                                      encodeURIComponent(job) +
                                      '/' +
                                      (current.pending ? 'cancel' : 'retry'),
                                    {},
                                  )
                                })
                              }
                            >
                              {current.pending ? 'Cancel batch' : 'Retry failed items'}
                            </button>
                          )}
                      </div>
                      <progress max={current.total || 1} value={current.total - current.pending} />
                      <p>
                        {current.pending} pending · {current.completed} completed · {current.failed}{' '}
                        failed · {current.duplicates} duplicate
                      </p>
                      {rows.map((row) => (
                        <details key={row.id}>
                          <summary>
                            {row.locator} · {row.stage} / {row.state} {row.error}
                          </summary>
                          {row.attempts?.map((a: any) => (
                            <p key={a.id}>
                              {a.started} · {a.stage} · {a.outcome ?? 'In progress'}
                            </p>
                          ))}
                          {row.kind !== 'export' && current.kind !== 'export' && (
                            <button className="link" onClick={() => view(row.id)}>
                              Inspect record
                            </button>
                          )}
                          {current.artifact && admin && (
                            <button
                              className="link"
                              onClick={() => download(row.id, 'export', 'neuroscan.json')}
                            >
                              Download JSON
                            </button>
                          )}
                        </details>
                      ))}
                      {pager}
                    </section>
                  )}
                  {batchList}
                </>
              )}

              {screen === 'records' && (
                selected?.kind === 'mri' ? (
                  <PlatformMriReview
                    key={selected.id}
                    record={selected}
                    loadImage={loadMriImage}
                    onBack={() => {
                      setSelected(null)
                      window.scrollTo(0, 0)
                    }}
                    onNewAnalysis={() => go('/intake/mri')}
                    canDownloadOriginal={admin}
                    onDownloadOriginal={() =>
                      download(selected.id, 'source', selected.name || selected.locator || 'original-mri')
                    }
                    toast={setMessage}
                  />
                ) : selected?.kind === 'reports' ? (
                  <PlatformReportReview
                    key={selected.id}
                    record={selected}
                    loadText={loadReportText}
                    onBack={() => {
                      setSelected(null)
                      window.scrollTo(0, 0)
                    }}
                    canDownloadOriginal={admin}
                    onDownloadOriginal={() =>
                      download(
                        selected.id,
                        'source',
                        selected.name || selected.locator || 'original-report',
                      )
                    }
                  />
                ) : (
                  <>
                    <StudyWorklist
                      records={rows}
                      query={query}
                      studyId={study}
                      offset={offset}
                      loading={loading}
                      error={recordLoadError}
                      onQueryChange={(value) => {
                        setQuery(value)
                        setOffset(0)
                        setSelected(null)
                      }}
                      onClearStudy={() => {
                        setSelected(null)
                        go('/studies')
                      }}
                      onPageChange={setOffset}
                      onRetry={refreshWorklist}
                      onOpenStudy={(id) => {
                        setQuery('')
                        setOffset(0)
                        setSelected(null)
                        go(`/studies/${encodeURIComponent(id)}`)
                      }}
                      onInspectRecord={(id) => {
                        const record = rows.find((row: any) => row.id === id)
                        if (record) setSelected(record)
                      }}
                    />
                    {selected && (
                      <section className="card">
                        <h2>Study workspace</h2>
                        {selected.study ? <Intelligence key={selected.study} request={request} initial={{study:selected.study}} expand={ask}/>
                          : <p>Link this record to a study before asking NeuroScan AI.</p>}
                        <Fields
                          data={{
                            record: selected.id,
                            study: selected.study,
                            source: selected.locator,
                            sha256: selected.digest,
                            ...selected.metadata,
                          }}
                        />
                        {admin && (
                          <button
                            className="secondary"
                            onClick={() => download(selected.id, 'source', selected.name)}
                          >
                            <Download />
                            Original file
                          </button>
                        )}
                        {selected.fields && (
                          <>
                            <h3>Report extraction</h3>
                            <p>
                              Source support is the share of populated values found in the text. It does
                              not measure clinical correctness. OCR confidence, when available, is
                              Tesseract?s mean word score out of 100.
                            </p>
                            <Fields
                              data={{
                                ...selected.fields,
                                method: selected.method,
                                status: selected.status,
                                missing: selected.missing,
                                source_support: selected.confidence,
                              }}
                            />
                            <pre className="summary">{selected.text}</pre>
                          </>
                        )}
                      </section>
                    )}
                  </>
                )
              )}
              {screen === 'human-review' && (
                <PlatformHumanReview
                  tasks={rows as HumanReviewTask[]}
                  loading={loading}
                  error={reviewLoadError}
                  canReview={write}
                  saving={busy}
                  onRefresh={() => refresh((value) => value + 1)}
                  onOpenRecord={view}
                  onSave={(task, status, comment, linkedStudy) => {
                    void action(async () => {
                      await post('/reviews/' + encodeURIComponent(task.id), {
                        status,
                        comment,
                        ...(linkedStudy ? { study: linkedStudy } : {}),
                      })
                      setMessage('Review saved')
                    })
                  }}
                  pager={pager}
                />
              )}
              {screen === 'neurosync' && (
                <section className="card">
                  {loading ? (
                    <p>Loading tasks…</p>
                  ) : !rows.length ? (
                    <p>No review tasks found.</p>
                  ) : (
                    rows.map((t) => (
                      <details key={t.id}>
                        <summary>
                          {t.status} · {t.locator} / {t.explanation ?? t.reason}
                        </summary>
                        <Fields
                          data={{
                            ...t.metadata,
                            ...t.evidence,
                            comparison: t.comparison,
                            comment: t.comment,
                          }}
                        />
                        {t.llm_explanation && <Fields data={t.llm_explanation} />}
                        <div className="inline">
                          <button className="link" onClick={() => view(t.item)}>
                            Source A
                          </button>
                          {t.source_b && (
                            <button className="link" onClick={() => view(t.source_b)}>
                              Source B
                            </button>
                          )}
                          {t.discrepancy && t.study && <button className="link" onClick={()=>ask({study:t.study,flag:t.discrepancy})}>Investigate with AI</button>}
                        </div>
                        {write && (
                          <form
                            className="review-actions"
                            onSubmit={(e) => {
                              e.preventDefault()
                              const body = Object.fromEntries(new FormData(e.currentTarget))
                              if (!body.study) delete body.study
                              void action(async () => {
                                await post('/reviews/' + t.id, body)
                                setMessage('Review saved')
                              })
                            }}
                          >
                            <label>
                              Review note
                              <textarea name="comment" required maxLength={2000} />
                            </label>
                            {!t.discrepancy && (
                              <label>
                                Optional manual assignment for an unlinked item
                                <input placeholder="Existing study UUID" name="study" />
                              </label>
                            )}
                            <select name="status" aria-label="Decision">
                              <option value="resolved">Resolve</option>
                              <option value="deferred">Defer</option>
                              <option value="open">Reopen</option>
                            </select>
                            <button className="primary" disabled={busy}>
                              Save review
                            </button>
                          </form>
                        )}
                      </details>
                    ))
                  )}
                  {pager}
                </section>
              )}
              {screen === 'dataset' && (
                <div className="about-grid">
                  <section className="card">
                    <h2>Predicted classes</h2>
                    {dashboard.distribution.map((d: any) => (
                      <div key={d.label} className="bar">
                        {d.label}
                        <b>{d.n}</b>
                        <meter value={d.n} max={Math.max(1, dashboard.totals.images, d.n)} />
                      </div>
                    ))}
                    {!dashboard.distribution.length && <p>No MRI predictions.</p>}
                  </section>
                  <section className="card">
                    <h2>Missing report fields</h2>
                    {dashboard.missing.map((m: any) => (
                      <p key={m.k}>
                        {m.k} · {m.n}
                      </p>
                    ))}
                    {!dashboard.missing.length && <p>No missing fields recorded.</p>}
                  </section>
                </div>
              )}
              {screen === 'model-performance' &&
                (metrics ? (
                  <ModelPerformance metrics={metrics} />
                ) : (
                  <p>Metrics unavailable or loading.</p>
                ))}
              {screen === 'quality' && (
                <section className="card">
                  <h2>Record-level quality information</h2>
                  <p>
                    The platform API does not provide a workspace-wide quality report. When available,
                    a record’s existing quality-assurance details are shown in its study workspace.
                  </p>
                  <Link className="secondary" to="/studies">
                    Open studies
                  </Link>
                </section>
              )}
              {screen === 'settings' && (
                <section className="card">
                  <h2>Signed-in account</h2>
                  <Fields data={{ login: user?.login, role: user?.role, organization: user?.organization }} />
                  <p>Platform account settings are managed by your workspace administrator.</p>
                </section>
              )}
              {screen === 'about' && (
                <section className="card">
                  <h2>Research use only</h2>
                  <p>
                    NeuroScan AI provides research-oriented MRI classification, report extraction,
                    evidence comparison, and reference assistance. It is not a diagnostic device and
                    does not replace review by a qualified radiologist.
                  </p>
                  <p>
                    Model probabilities are not calibrated clinical confidence. Verify source reports
                    and evidence before drawing conclusions.
                  </p>
                </section>
              )}
              {screen === 'exports' && (
                <section className="card">
                  <h2>Organization export</h2>
                  <p>
                    Structured JSON of your organization’s records, predictions and extraction results.
                    The download is available in Processing Center after generation.
                  </p>
                  {admin ? (
                    <button disabled={busy} className="primary full" onClick={() => upload('export')}>
                      Generate export
                    </button>
                  ) : (
                    <p>Administrator access required.</p>
                  )}
                  {batches
                    .filter((b: any) => b.kind === 'export')
                    .map((b: any) => (
                      <p key={b.id}>
                        <button className="link" onClick={() => openJob(b.id)}>
                          Export {shortId(b.id)} / {new Date(b.created).toLocaleString()}
                        </button>
                      </p>
                    ))}
                </section>
              )}
            </>
          )}
    </WorkspaceShell>
  )
}

function AuthenticatedWorkspace({ onLogout }: { onLogout: () => void }) {
  const location = useLocation()
  if (location.pathname === '/') return <Navigate to="/worklist" replace />
  const route = resolvePlatformRoute(location.pathname)
  if (!route) {
    return (
      <main className="platform-not-found">
        <h1>Page not found</h1>
        <p>This workspace route does not exist.</p>
        <Link className="primary" to="/worklist">
          Return to worklist
        </Link>
      </main>
    )
  }
  return <Workspace route={route} onLogout={onLogout} />
}

function PlatformRouter() {
  const [signed, setSigned] = useState(!!sessionStorage.getItem('ns-session'))
  const location = useLocation()
  const navigate = useNavigate()
  const requestedLocation = (
    location.state as
      | { from?: { pathname?: string; search?: string; hash?: string } }
      | null
  )?.from
  const login = () => setSigned(true)
  const logout = () => {
    setSigned(false)
    navigate('/login', { replace: true })
  }
  return (
    <Routes>
      <Route
        path="/login"
        element={
          signed ? (
            <Navigate
              to={
                requestedLocation?.pathname
                  ? `${requestedLocation.pathname}${requestedLocation.search ?? ''}${requestedLocation.hash ?? ''}`
                  : '/worklist'
              }
              replace
            />
          ) : (
            <Login onLogin={login} />
          )
        }
      />
      <Route
        path="*"
        element={
          signed ? (
            <AuthenticatedWorkspace onLogout={logout} />
          ) : (
            <Navigate to="/login" state={{ from: location }} replace />
          )
        }
      />
    </Routes>
  )
}

export default function Platform() {
  return (
    <BrowserRouter>
      <PlatformRouter />
    </BrowserRouter>
  )
}
