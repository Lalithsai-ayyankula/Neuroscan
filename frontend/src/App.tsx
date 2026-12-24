import { useEffect, useState } from 'react'
import {
  BarChart3,
  BrainCircuit,
  ClipboardClock,
  ChevronDown,
  ChevronRight,
  ScanLine,
  History,
  LayoutDashboard,
  Layers,
  Info,
  PanelLeft,
  Menu,
  Search,
  Plus,
  Settings,
  Target,
  X,
  SquarePlus,
} from 'lucide-react'
import { categories, pct } from './format'
import { Records, Performance, PageHeading, Upload, Report } from './Clinical'
import './index.css'

export type Analysis = {
  id: string
  image_path?: string
  image_name: string
  predicted_class: string
  confidence: number
  probabilities: Record<string, number>
  summary: string
  summary_source: string
  review_status: string
  created_at: string
  original_image?: string
  heatmap_image?: string
}

type RubricKey = 'accuracy' | 'completeness' | 'no_invented_findings' | 'clarity' | 'cautious_wording'
type EvaluatedSummary = {
  evaluation_id: number
  probabilities: Record<string, number>
  id: string
  image_name: string
  predicted_class: string
  summary: string
  summary_source: string
  judge_type: string
  accuracy: number
  completeness: number
  no_invented_findings: number
  clarity: number
  cautious_wording: number
  total_score: number
  issues: string[]
  reasoning: string
  evaluation_failure?: string | null
}
const RUBRIC: { key: RubricKey; label: string }[] = [
  { key: 'accuracy', label: 'Accuracy' },
  { key: 'completeness', label: 'Completeness' },
  { key: 'no_invented_findings', label: 'No invented findings' },
  { key: 'clarity', label: 'Clarity' },
  { key: 'cautious_wording', label: 'Cautious wording' },
]

const judgeLabels: Record<string, string> = {
  ollama: 'Ollama LLM',
  external_llm: 'External LLM',
  deterministic_fallback: 'Deterministic fallback',
  deterministic: 'Deterministic evaluation',
}

const NAV = [
  { id: 'dashboard', label: 'Overview', icon: LayoutDashboard },
  { id: 'analysis', label: 'New Analysis', icon: SquarePlus },
  { id: 'history', label: 'Analysis History', icon: History },
  { id: 'insights', label: 'Model Insights', icon: BrainCircuit },
  { id: 'evaluation', label: 'Evaluation Metrics', icon: BarChart3 },
  { id: 'settings', label: 'Settings', icon: Settings },
  { id: 'about', label: 'About & Limitations', icon: Info },
]

function App() {
  const [page, setPage] = useState('dashboard')
  const [analyses, setAnalyses] = useState<Analysis[]>([])
  const [selected, setSelected] = useState<Analysis | null>(null)
  const [health, setHealth] = useState<any>(null)
  const [evaluation, setEvaluation] = useState<any>(null)
  const [evaluatedSummaries, setEvaluatedSummaries] = useState<EvaluatedSummary[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [actionMessage, setActionMessage] = useState('')
  const [reviewerId, setReviewerId] = useState(localStorage.getItem('reviewer') || 'demo-reviewer')
  const [offline, setOffline] = useState(false)
  const [attested, setAttested] = useState<Record<string, boolean>>({})
  const [humanScores, setHumanScores] = useState<Record<string, Partial<Record<RubricKey, number>>>>({})
  const [humanComments, setHumanComments] = useState<Record<string, string>>({})

  const load = async () => {
    const [a, h, e, s] = await Promise.all([
      checkedJson('/api/analyses'),
      checkedJson('/api/health'),
      checkedJson('/api/evaluation/summary'),
      checkedJson('/api/evaluation/summaries'),
    ])
    setAnalyses(a)
    setHealth(h)
    setEvaluation(e)
    setEvaluatedSummaries(s)
  }

  useEffect(() => {
    let active = true
    const initialize = async () => {
      try {
        const [a, h, e, s] = await Promise.all([
          checkedJson('/api/analyses'),
          checkedJson('/api/health'),
          checkedJson('/api/evaluation/summary'),
          checkedJson('/api/evaluation/summaries'),
        ])
        if (!active) return
        setAnalyses(a)
        setHealth(h)
        setEvaluation(e)
        setEvaluatedSummaries(s)
      } catch (err) {
        if (active) setOffline(true)
        if (active)
          setActionMessage(err instanceof Error ? err.message : 'Could not load dashboard data.')
      }
    }
    void initialize()
    return () => {
      active = false
    }
  }, [])

  const chooseFile = (chosen?: File) => {
    setError('')
    if (preview) URL.revokeObjectURL(preview)
    setPreview('')
    setFile(null)
    if (!chosen) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(chosen.type))
      return setError('Select a JPEG, PNG or WebP file.')
    if (chosen.size > 10 * 1024 * 1024) return setError('This image exceeds 10 MB.')
    setFile(chosen)
    setPreview(URL.createObjectURL(chosen))
  }

  const analyze = async () => {
    if (!file) return
    setLoading(true)
    setError('')
    const form = new FormData()
    form.append('file', file)
    try {
      const response = await fetch('/api/analyze', { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Analysis failed')
      setSelected(data)
      chooseFile()
      go('review')
      await load()
    } catch (err: any) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const openAnalysis = async (id: string) => {
    try {
      const data = await checkedJson(`/api/analyses/${id}`)
      setSelected(data)
      go('review')
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : 'Could not open this analysis.')
    }
  }

  const saveReview = async (decision: string) => {
    if (!selected) return
    setActionMessage('')
    try {
      const response = await fetch('/api/reviews', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          analysis_id: selected.id,
          reviewer_id: reviewerId,
          decision,
          comments: humanComments[selected.id] || '',
        }),
      })
      if (!response.ok) throw new Error(await errorMessage(response))
      setSelected({ ...selected, review_status: decision })
      setActionMessage('Review decision saved.')
      await load()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : 'Could not save this review.')
    }
  }

  const runClassification = async () => {
    setLoading(true)
    setActionMessage('')
    try {
      const response = await fetch('/api/evaluation/run-classification', { method: 'POST' })
      if (!response.ok) throw new Error(await errorMessage(response))
      setActionMessage('Held-out classification evaluation completed.')
      await load()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : 'Classification evaluation failed.')
    } finally {
      setLoading(false)
    }
  }

  const runJudge = async () => {
    setLoading(true)
    setActionMessage('')
    try {
      const response = await fetch('/api/evaluation/run-summary-judge', { method: 'POST' })
      if (!response.ok) throw new Error(await errorMessage(response))
      const { evaluated, failures } = await response.json()
      setActionMessage(
        failures
          ? `${failures} of ${evaluated} judge requests failed. Deterministic fallback scores are marked below.`
          : `Evaluated ${evaluated} summaries.`,
      )
      await load()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : 'Summary evaluation failed.')
    } finally {
      setLoading(false)
    }
  }

  const setHumanScore = (summaryId: string, key: RubricKey, value: number | undefined) => {
    setHumanScores((current) => ({
      ...current,
      [summaryId]: { ...current[summaryId], [key]: value },
    }))
  }

  const saveHumanValidation = async (item: EvaluatedSummary) => {
    const scores = humanScores[item.id]
    try {
      const response = await fetch('/api/evaluation/human-validation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          summary_id: item.id,
          evaluation_id: item.evaluation_id,
          independent_review: !!attested[item.id],
          reviewer_id: reviewerId,
          ...scores,
          comments: humanComments[item.id] || '',
        }),
      })
      if (!response.ok) {
        setActionMessage(await errorMessage(response))
        return
      }
      setHumanScores((current) => ({ ...current, [item.id]: {} }))
      setAttested((current) => ({ ...current, [item.id]: false }))
      setActionMessage('Human scores saved and agreement analysis updated.')
      await load()
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : 'Could not save human scores.')
    }
  }

  const pending = analyses.filter((a) => a.review_status === 'pending').length

  const metrics = evaluation?.classification
  const [collapsed, setCollapsed] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [profile, setProfile] = useState(false)
  const [compact, setCompact] = useState(localStorage.getItem('compact') === 'true')
  const go = (id: string) => {
    setDrawer(false)
    setProfile(false)
    setPage(id)
    setSearch('')
    setQuery('')
    window.scrollTo(0, 0)
  }
  useEffect(() => {
    if (!actionMessage) return
    const timeout = setTimeout(() => setActionMessage(''), 5000)
    return () => clearTimeout(timeout)
  }, [actionMessage])
  const current = page === 'review' ? 'Results' : NAV.find((n) => n.id === page)?.label
  const initials = (reviewerId || 'Reviewer')
    .split(/[ -]/)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  return (
    <div
      className={
        'app-shell ' +
        (collapsed ? 'collapsed ' : '') +
        (drawer ? 'drawer ' : '') +
        (compact ? 'compact' : '')
      }
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          setDrawer(false)
          setProfile(false)
        }
      }}
    >
      {drawer && (
        <button aria-label="Close navigation" className="scrim" onClick={() => setDrawer(false)} />
      )}
      <aside className="sidebar">
        <button className="brand" onClick={() => go('dashboard')}>
          <BrainCircuit />
          <span>
            NeuroScan <em>AI</em>
          </span>
        </button>
        <nav>
          {NAV.map(({ id, label, icon: Icon }, i) => (
            <div key={id}>
              {[0, 3, 5].includes(i) && (
                <div className="group">
                  {i === 0 ? 'Workspace' : i === 3 ? 'Intelligence' : 'Preferences'}
                </div>
              )}
              <button
                title={label}
                aria-label={label}
                aria-current={page === id ? 'page' : undefined}
                onClick={() => go(id)}
              >
                <Icon />
                <span>{label}</span>
              </button>
            </div>
          ))}
        </nav>
        <div className="side-end">
          <div className="system" title="Backend connection">
            <i className={health ? 'online' : ''} />
            <span>{health ? 'System online' : 'Connecting'} · v1.0.0</span>
          </div>
          <button className="identity" onClick={() => go('settings')}>
            <span className="avatar">{initials}</span>
            <span>
              {reviewerId || 'Reviewer'}
              <small>Research workspace</small>
            </span>
          </button>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <button
            className="desktop"
            title="Collapse navigation"
            onClick={() => setCollapsed(!collapsed)}
          >
            <PanelLeft />
          </button>
          <button className="mobile" aria-label="Open navigation" onClick={() => setDrawer(true)}>
            <Menu />
          </button>
          <div className="crumb">
            <span>
              Workspace <ChevronRight />
            </span>
            {current}
          </div>
          <form
            className="search"
            onSubmit={(e) => {
              e.preventDefault()
              go('history')
              setQuery(search)
            }}
          >
            <Search />
            <input
              aria-label="Search analyses"
              placeholder="Search analyses…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>
          <button className="mobile" aria-label="Search" onClick={() => go('history')}>
            <Search />
          </button>
          <button
            className="user"
            aria-label="Reviewer menu"
            aria-expanded={profile}
            onClick={() => setProfile(!profile)}
          >
            <span className="avatar">{initials}</span>
            <ChevronDown />
          </button>
          {profile && (
            <div className="popover card">
              <b>{reviewerId}</b>
              <button onClick={() => go('settings')}>Reviewer settings</button>
              <button onClick={() => go('about')}>About NeuroScan</button>
            </div>
          )}
        </header>
        {actionMessage && (
          <button role="status" className="toast" onClick={() => setActionMessage('')}>
            {actionMessage}
            <X />
          </button>
        )}
        {!health ? (
          <div className="content">
            {offline ? (
              <section className="card">
                <h2>Workspace unavailable</h2>
                <p>Check the backend connection.</p>
                <button className="primary" onClick={() => location.reload()}>
                  Retry
                </button>
              </section>
            ) : (
              <div className="skeleton" aria-label="Loading workspace" />
            )}
          </div>
        ) : (
          <div key={page} className="page">
            {page === 'dashboard' && (
              <div className="content">
                <PageHeading
                  title="Clinical Intelligence Dashboard"
                  sub="AI-powered brain MRI analysis and visualization."
                >
                  <button className="primary" onClick={() => go('analysis')}>
                    <Plus />
                    Start New Analysis
                  </button>
                </PageHeading>
                <div className="metrics-grid">
                  <Metric title="Total analyses" value={analyses.length} icon={<ScanLine />} />
                  <Metric title="Pending review" value={pending} icon={<ClipboardClock />} />
                  <Metric
                    title="Four-class accuracy"
                    value={pct(metrics?.accuracy, 2)}
                    icon={<Target />}
                  />
                  <Metric
                    title="Classification categories"
                    value={categories.length}
                    icon={<Layers />}
                  />
                </div>
                <div className="overview">
                  <Records rows={analyses} open={openAnalysis} all={() => go('history')} />
                  <Performance data={metrics} more={() => go('insights')} />
                </div>
              </div>
            )}
            {page === 'analysis' && (
              <div className="content">
                <Upload
                  file={file}
                  preview={preview}
                  choose={chooseFile}
                  analyze={analyze}
                  loading={loading}
                  error={error}
                />
              </div>
            )}
            {page === 'history' && (
              <div className="content">
                <PageHeading
                  title="Analysis History"
                  sub="Search previous scans and open their review reports."
                >
                  <button className="primary" onClick={() => go('analysis')}>
                    <Plus />
                    New Analysis
                  </button>
                </PageHeading>
                <Records key={query} rows={analyses} initial={query} open={openAnalysis} />
              </div>
            )}
            {page === 'review' && selected && (
              <div className="content">
                <Report
                  scan={selected}
                  toast={setActionMessage}
                  another={() => {
                    chooseFile()
                    go('analysis')
                  }}
                >
                  <section className="card review-actions">
                    <CardTitle title="Human review" />
                    <label>
                      Reviewer pseudonym
                      <input value={reviewerId} onChange={(e) => setReviewerId(e.target.value)} />
                    </label>
                    <label>
                      Reviewer comments
                      <textarea
                        rows={5}
                        value={humanComments[selected.id] || ''}
                        onChange={(e) =>
                          setHumanComments((current) => ({ ...current, [selected.id]: e.target.value }))
                        }
                      />
                    </label>
                    <button
                      className="decision approve"
                      onClick={() => saveReview('approved for further review')}
                    >
                      Approve for further review
                    </button>
                    <button className="decision flag" onClick={() => saveReview('flagged')}>
                      Flag for concern
                    </button>
                    <button
                      className="decision additional"
                      onClick={() => saveReview('additional review requested')}
                    >
                      Request additional review
                    </button>

                    <p className="caution">
                      Approval indicates review workflow status, not a clinical diagnosis.
                    </p>
                  </section>
                </Report>
              </div>
            )}
            {page === 'settings' && (
              <div className="content">
                <PageHeading title="Settings" sub="Personalize this browser’s review workspace." />
                <div className="split">
                  <section className="card review-actions">
                    <h2>Reviewer profile</h2>
                    <label>
                      Reviewer pseudonym
                      <input
                        maxLength={100}
                        value={reviewerId}
                        onChange={(e) => setReviewerId(e.target.value)}
                      />
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={compact}
                        onChange={(e) => setCompact(e.target.checked)}
                      />{' '}
                      Compact history rows
                    </label>
                    <button
                      className="primary"
                      disabled={!reviewerId.trim()}
                      onClick={() => {
                        localStorage.setItem('reviewer', reviewerId)
                        localStorage.setItem('compact', String(compact))
                        setActionMessage('Preferences saved on this browser')
                      }}
                    >
                      Save preferences
                    </button>
                  </section>
                  <section className="card">
                    <h2>System status</h2>
                    <p>Checkpoint {health.model_available ? 'ready' : 'unavailable'}</p>
                    <p>Device · {health.device}</p>
                    <p>Judge · {judgeLabels[health.judge_provider]}</p>
                  </section>
                </div>
              </div>
            )}
            {page === 'insights' && (
              <div className="content">
                <PageHeading
                  title="Model Insights"
                  sub="ResNet50 · Transfer learning for 2D brain MRI classification."
                />
                <div className="split">
                  <section className="card">
                    <h2>Classification model</h2>
                    <p>
                      Input images are resized to 224 × 224 pixels and normalized using ImageNet
                      statistics. The classifier selects the highest of four class scores.
                    </p>
                    <div className="tags">
                      {categories.map((c) => (
                        <span className="pill" key={c}>
                          {c}
                        </span>
                      ))}
                    </div>
                    <h3>Training and validation</h3>
                    <p>
                      AdamW optimization and cross-entropy loss. The best validation accuracy determines
                      checkpoint selection. Exact duplicates were removed before splitting. Patient-level
                      independence is unknown.
                    </p>
                    {metrics && <PerClassTable metrics={metrics.per_class} />}
                  </section>
                  <Performance data={metrics} />
                </div>
                {metrics && (
                  <section className="card">
                    <ConfusionMatrix matrix={metrics.confusion_matrix} classes={metrics.classes} />
                  </section>
                )}
              </div>
            )}
            {page === 'evaluation' && (
              <div className="content">
                <PageHeading
                  title="Evaluation Metrics"
                  sub="Held-out classification, summary quality and reviewer agreement."
                />
                {loading && <progress aria-label="Evaluation in progress" />}
                <div className="eval-actions">
                  <button className="secondary" onClick={runClassification} disabled={loading}>
                    Run held-out classification
                  </button>
                  <button className="secondary" onClick={runJudge} disabled={loading}>
                    Run summary judge
                  </button>
                </div>

                <div className="metrics-grid">
                  <Metric
                    title="Four-class accuracy"
                    value={
                      evaluation?.classification?.accuracy != null
                        ? `${(evaluation.classification.accuracy * 100).toFixed(2)}%`
                        : 'Not evaluated'
                    }
                  />
                  <Metric
                    title="Human reviewer average"
                    value={
                      evaluation?.human_validation?.reviewer_average != null
                        ? `${evaluation.human_validation.reviewer_average.toFixed(1)} / 25`
                        : 'Not evaluated'
                    }
                  />
                  <Metric title="Summaries evaluated" value={evaluation?.summary_quality?.count ?? 0} />
                  <Metric
                    title="Human reviewer submissions"
                    value={evaluation?.human_validation?.reviewer_count ?? 0}
                  />
                </div>
                {evaluation?.classification ? (
                  <section className="card eval-card">
                    <CardTitle
                      title="Classification report"
                      subtitle={`${evaluation.classification.test_sample_count} held-out test images / exact class match`}
                    />
                    <div className="eval-grid">
                      <div>
                        <b>Macro precision</b>
                        <h2>{(evaluation.classification.precision_macro * 100).toFixed(1)}%</h2>
                      </div>
                      <div>
                        <b>Macro recall</b>
                        <h2>{(evaluation.classification.recall_macro * 100).toFixed(1)}%</h2>
                      </div>
                      <div>
                        <b>Macro F1</b>
                        <h2>{(evaluation.classification.f1_macro * 100).toFixed(1)}%</h2>
                      </div>
                      <div>
                        <b>Weighted precision</b>
                        <h2>{(evaluation.classification.precision_weighted * 100).toFixed(1)}%</h2>
                      </div>
                      <div>
                        <b>Weighted recall</b>
                        <h2>{(evaluation.classification.recall_weighted * 100).toFixed(1)}%</h2>
                      </div>
                      <div>
                        <b>Weighted F1</b>
                        <h2>{(evaluation.classification.f1_weighted * 100).toFixed(1)}%</h2>
                      </div>
                    </div>
                    <PerClassTable metrics={evaluation.classification.per_class} />
                    <ConfusionMatrix
                      matrix={evaluation.classification.confusion_matrix}
                      classes={evaluation.classification.classes}
                    />
                    <BinaryStats stats={evaluation.classification.binary_abnormality} />
                  </section>
                ) : (
                  <section className="card">
                    <Empty text="Not evaluated. Run the held-out test set to generate actual metrics." />
                  </section>
                )}
                <section className="card eval-card">
                  <CardTitle
                    title="Summary quality evaluation"
                    subtitle={`Configured judge: ${judgeLabels[health?.judge_provider] ?? 'Loading'}. Latest result per summary.`}
                  />
                  <div className="eval-grid sources">
                    <div>
                      <b>Judge failures</b>
                      <h2>{evaluation?.summary_quality?.failures ?? 0}</h2>
                    </div>
                    <div>
                      <b>Ollama LLM judgments</b>
                      <h2>{evaluation?.summary_quality?.judge_types?.ollama ?? 0}</h2>
                    </div>
                    <div>
                      <b>External LLM judgments</b>
                      <h2>{evaluation?.summary_quality?.judge_types?.external_llm ?? 0}</h2>
                    </div>
                    <div>
                      <b>Deterministic fallback scores</b>
                      <h2>{evaluation?.summary_quality?.judge_types?.deterministic_fallback ?? 0}</h2>
                    </div>
                  </div>
                  {['ollama', 'external_llm', 'deterministic_fallback'].map((source) => {
                    const stats = evaluation?.summary_quality?.by_source?.[source]
                    return (
                      <section key={source}>
                        <h3>{judgeLabels[source]}</h3>
                        <p>
                          Average{' '}
                          {stats?.average_score == null
                            ? 'Not evaluated'
                            : stats.average_score.toFixed(2) + ' / 25'}
                          {' / '}All submissions MAE{' '}
                          {stats?.mean_absolute_error == null
                            ? 'Not evaluated'
                            : stats.mean_absolute_error.toFixed(2) + ' / 5'}
                          {' / '}
                          {stats?.comparison_count ?? 0} comparisons
                        </p>
                        {!!stats?.count && <RubricAverages scores={stats.criterion_averages} />}
                      </section>
                    )
                  })}
                </section>
                <section className="card eval-card">
                  <CardTitle
                    title="Human reviewer evaluation"
                    subtitle="Enter five independent scores from 0 to 5. Expand the judge rubric to compare."
                  />
                  <label className="reviewer-field">
                    Reviewer pseudonym
                    <input
                      value={reviewerId}
                      onChange={(e) => setReviewerId(e.target.value)}
                      maxLength={100}
                    />
                  </label>
                  {evaluatedSummaries.length ? (
                    <div className="human-summary-list">
                      {evaluatedSummaries.map((item) => (
                        <article className="human-summary" key={item.id}>
                          <div className="human-summary-header">
                            <div>
                              <b>{item.image_name}</b>
                              <span>{item.predicted_class}</span>
                            </div>
                            <span
                              className={`judge-tag ${item.judge_type !== 'deterministic_fallback' ? 'external' : ''}`}
                            >
                              {judgeLabels[item.judge_type] ?? item.judge_type}
                            </span>
                          </div>
                          <p className="caution">Stored model output for {item.id}</p>
                          <div className="rubric-grid">
                            {Object.entries(item.probabilities ?? {}).map(([name, probability]) => (
                              <div key={name}>
                                <span>{name}</span>
                                <b>{(probability * 100).toFixed(1)}%</b>
                              </div>
                            ))}
                          </div>
                          <p className="status">Summary source / {item.summary_source}</p>
                          <pre className="summary">{item.summary}</pre>
                          <details className="judge-rubric">
                            <summary>Judge rubric — {item.total_score}/25</summary>
                            <div className="rubric-grid">
                              {RUBRIC.map((criterion) => (
                                <div key={criterion.key}>
                                  <span>{criterion.label}</span>
                                  <b>{item[criterion.key]}/5</b>
                                </div>
                              ))}
                            </div>
                            {item.issues?.length > 0 && (
                              <p className="caution">Judge issues: {item.issues.join('; ')}</p>
                            )}
                            {item.evaluation_failure && (
                              <p className="error">Evaluation failure: {item.evaluation_failure}</p>
                            )}
                            <p>{item.reasoning}</p>
                          </details>
                          <div className="human-score-form">
                            <h3>Your independent scores</h3>
                            <div className="score-inputs">
                              {RUBRIC.map((criterion) => (
                                <label key={criterion.key}>
                                  {criterion.label}
                                  <input
                                    type="number"
                                    min={0}
                                    max={5}
                                    required
                                    step={1}
                                    value={humanScores[item.id]?.[criterion.key] ?? ''}
                                    onChange={(e) =>
                                      setHumanScore(
                                        item.id,
                                        criterion.key,
                                        e.target.value === '' ? undefined : e.target.valueAsNumber,
                                      )
                                    }
                                  />
                                </label>
                              ))}
                            </div>
                            <label className="comments-field">
                              Disagreement explanation / comments
                              <textarea
                                rows={3}
                                maxLength={4000}
                                value={humanComments[item.id] || ''}
                                onChange={(e) =>
                                  setHumanComments((current) => ({
                                    ...current,
                                    [item.id]: e.target.value,
                                  }))
                                }
                              />
                            </label>
                            <p>
                              <label>
                                <input
                                  type="checkbox"
                                  checked={!!attested[item.id]}
                                  onChange={(e) =>
                                    setAttested({ ...attested, [item.id]: e.target.checked })
                                  }
                                />{' '}
                                I independently scored this summary as a human reviewer. Use a personal
                                pseudonym for inclusion in the reviewer report.
                              </label>
                            </p>
                            <button
                              className="primary"
                              disabled={
                                loading ||
                                !RUBRIC.every(({ key }) =>
                                  [0, 1, 2, 3, 4, 5].includes(humanScores[item.id]?.[key] ?? -1),
                                )
                              }
                              onClick={() => saveHumanValidation(item)}
                            >
                              Save human scores
                            </button>
                          </div>
                        </article>
                      ))}
                    </div>
                  ) : (
                    <Empty text="No generated summaries to validate. Run the judge after analyses are available." />
                  )}
                </section>
                <section className="card eval-card">
                  <CardTitle
                    title="Agreement across all submissions, including unverified records"
                    subtitle="Disagreement means a difference of at least 2 points on a rubric criterion."
                  />
                  <div className="agreement-metrics">
                    <Metric
                      title="All sources MAE"
                      value={
                        evaluation?.human_validation?.mean_absolute_error != null
                          ? `${evaluation.human_validation.mean_absolute_error.toFixed(2)} / 5`
                          : 'Not evaluated'
                      }
                    />
                    <Metric
                      title="Average human score"
                      value={
                        evaluation?.human_validation?.average_score != null
                          ? `${evaluation.human_validation.average_score.toFixed(1)} / 25`
                          : 'Not evaluated'
                      }
                    />
                    <Metric
                      title="Disagreements"
                      value={evaluation?.human_validation?.disagreements?.length ?? 0}
                    />
                  </div>
                  {evaluation?.human_validation?.comparisons?.length ? (
                    <div className="comparison-list">
                      {evaluation.human_validation.comparisons.map((record: any, index: number) => (
                        <div
                          className="comparison-row"
                          key={`${record.summary_id}-${record.reviewer_id}-${index}`}
                        >
                          <div>
                            <b>{record.image_name || record.summary_id}</b>
                            <span>
                              Reviewer: {record.reviewer_id} / {record.origin} · Judge:{' '}
                              {record.judge_type || 'unknown'}
                            </span>
                          </div>
                          <span>
                            {record.judge_type === 'deterministic_fallback'
                              ? 'Fallback'
                              : judgeLabels[record.judge_type]}{' '}
                            {record.judge_total}/25
                          </span>
                          <span>Human {record.human_total}/25</span>
                          <span>MAE {record.mean_absolute_error.toFixed(2)}</span>
                          {record.comments && <p>{record.comments}</p>}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <Empty text="No human validation scores have been recorded yet." />
                  )}
                  {evaluation?.human_validation?.disagreements?.length > 0 && (
                    <div className="disagreement-list">
                      <h3>Disagreements to review</h3>
                      {evaluation.human_validation.disagreements.map((item: any, index: number) => (
                        <div key={`${item.summary_id}-${item.criterion}-${index}`}>
                          <b>{item.criterion.replace(/_/g, ' ')}</b>
                          <span>
                            Judge {item.judge_score} vs human {item.human_score} ·{' '}
                            {item.absolute_difference} point difference · {item.reviewer_id}
                          </span>
                          {item.comments && <p>{item.comments}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </section>
                <div className="download-actions">
                  <a
                    className="secondary link-button"
                    download="reviewer-report.json"
                    href="/api/evaluation/reviewer-report"
                  >
                    Independent reviewer report (JSON)
                  </a>
                  <a className="secondary link-button" href="/api/evaluation/report">
                    Download full evaluation report (JSON)
                  </a>
                  <a className="secondary link-button" href="/api/evaluation/predictions.csv">
                    Download held-out predictions (CSV)
                  </a>
                </div>
              </div>
            )}

            {page === 'about' && (
              <div className="content">
                <PageHeading
                  title="About & Limitations"
                  sub="Responsible research use of NeuroScan AI."
                />
                <div className="about-grid">
                  <section className="card">
                    <CardTitle title="Intended use" />
                    <p>
                      NeuroScan AI is an educational and research prototype for reviewing 2D brain MRI
                      images. It is not a medical diagnostic system and must not replace a qualified
                      radiologist.
                    </p>
                  </section>
                  <section className="card">
                    <CardTitle title="Dataset" />
                    <p>
                      The repository contains 5,712 JPEG files in Training: glioma, meningioma, no-tumor,
                      and pituitary. No separate test directory was found. A fixed-seed stratified split
                      was prepared after exact-byte deduplication.
                    </p>
                  </section>
                  <section className="card">
                    <CardTitle title="Model architecture" />
                    <p>
                      ResNet50 transfer learning, 224 × 224 RGB input, ImageNet normalization,
                      cross-entropy loss, AdamW optimization, and held-out test evaluation.
                    </p>
                  </section>
                  <section className="card">
                    <CardTitle title="Responsible use" />
                    <p>
                      Grad-CAM shows regions influencing the model prediction. It does not establish
                      tumour boundaries. Summaries contain only model outputs and cautious review
                      recommendations. Human approval is workflow status, never a diagnosis.
                    </p>
                  </section>
                </div>
              </div>
            )}
            <footer>
              <Info />
              Research use only. A qualified radiologist must review all results.
            </footer>
          </div>
        )}
      </main>
    </div>
  )
}

function Metric({ title, value, icon }: { title: string; value: any; icon?: React.ReactNode }) {
  return (
    <section className="metric-card">
      <div className="metric-icon">{icon}</div>
      <div>
        <span>{title}</span>
        <h2>{value}</h2>
      </div>
    </section>
  )
}
function CardTitle({
  title,
  subtitle,
  action,
}: {
  title: string
  subtitle?: string
  action?: React.ReactNode
}) {
  return (
    <div className="card-title">
      <div>
        <h2>{title}</h2>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {action}
    </div>
  )
}
function Empty({ text }: { text: string }) {
  return (
    <div className="empty">
      <BrainCircuit size={28} />
      <p>{text}</p>
    </div>
  )
}
function ConfusionMatrix({ matrix, classes }: { matrix: number[][]; classes: string[] }) {
  return (
    <div className="matrix-wrap">
      <h3>Four-class confusion matrix / actual rows, predicted columns</h3>
      <div
        className="matrix"
        style={{ gridTemplateColumns: `repeat(${classes.length + 1}, minmax(58px,1fr))` }}
      >
        <span></span>
        {classes.map((c) => (
          <b key={c}>{c}</b>
        ))}
      </div>
      {matrix.map((row, i) => (
        <div
          className="matrix"
          style={{ gridTemplateColumns: `repeat(${classes.length + 1}, minmax(58px,1fr))` }}
          key={i}
        >
          <b>{classes[i]}</b>
          {row.map((n, j) => (
            <span className={i === j ? 'matrix-cell correct' : 'matrix-cell'} key={j}>
              {n}
            </span>
          ))}
        </div>
      ))}
    </div>
  )
}
function BinaryStats({ stats }: { stats: any }) {
  if (!stats) return null
  return (
    <>
      <h3>
        Binary abnormality accuracy /{' '}
        {stats.accuracy == null ? 'Not evaluated' : (stats.accuracy * 100).toFixed(2) + '%'}
      </h3>
      <p>
        Same images and top prediction. Glioma, meningioma and pituitary count as positive. No Tumor
        counts as negative.
      </p>
      {stats.correct != null && (
        <p>
          {stats.correct} of {stats.tp + stats.tn + stats.fp + stats.fn} binary matches include{' '}
          {stats.subtype_errors} incorrect tumour subtypes.
        </p>
      )}
      <div className="binary">
        <div>
          <span>True positives</span>
          <b>{stats.tp}</b>
        </div>
        <div>
          <span>False positives</span>
          <b>{stats.fp}</b>
        </div>
        <div>
          <span>True negatives</span>
          <b>{stats.tn}</b>
        </div>
        <div>
          <span>False negatives</span>
          <b>{stats.fn}</b>
        </div>
        <div>
          <span>Sensitivity</span>
          <b>{(stats.sensitivity * 100).toFixed(1)}%</b>
        </div>
        <div>
          <span>Specificity</span>
          <b>{(stats.specificity * 100).toFixed(1)}%</b>
        </div>
        <div>
          <span>False positive rate</span>
          <b>{(stats.false_positive_rate * 100).toFixed(1)}%</b>
        </div>
        <div>
          <span>False negative rate</span>
          <b>{(stats.false_negative_rate * 100).toFixed(1)}%</b>
        </div>
      </div>
      <div className="classification-errors">
        <ErrorCases title="False positive cases" cases={stats.false_positive_cases} />
        <ErrorCases title="False negative cases" cases={stats.false_negative_cases} />
      </div>
    </>
  )
}
function ErrorCases({
  title,
  cases,
}: {
  title: string
  cases?: { case_id: string; image_file: string; true_class: string; predicted_class: string }[]
}) {
  if (!cases) return null
  return (
    <div className="error-cases">
      <h3>
        {title} ({cases.length})
      </h3>
      {cases.length ? (
        cases.map((item) => (
          <div key={item.case_id}>
            <b>{item.case_id}</b>
            <span>
              {item.image_file} · actual: {item.true_class} · predicted: {item.predicted_class}
            </span>
          </div>
        ))
      ) : (
        <p>None in the held-out results.</p>
      )}
    </div>
  )
}
async function checkedJson(url: string) {
  const response = await fetch(url)
  if (!response.ok) throw new Error(await errorMessage(response))
  return response.json()
}
async function errorMessage(response: Response) {
  try {
    const body = await response.json()
    return typeof body.detail === 'string' ? body.detail : `Request failed (${response.status})`
  } catch {
    return `Request failed (${response.status})`
  }
}
function PerClassTable({
  metrics,
}: {
  metrics: Record<string, { precision: number; recall: number; f1: number; support: number }>
}) {
  return (
    <div className="per-class-wrap">
      <h3>Per-class performance</h3>
      <table className="per-class-table">
        <thead>
          <tr>
            <th>Class</th>
            <th>Precision</th>
            <th>Recall</th>
            <th>F1</th>
            <th>Support</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(metrics).map(([name, value]) => (
            <tr key={name}>
              <th>{name}</th>
              <td>{(value.precision * 100).toFixed(1)}%</td>
              <td>{(value.recall * 100).toFixed(1)}%</td>
              <td>{(value.f1 * 100).toFixed(1)}%</td>
              <td>{value.support}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
function RubricAverages({ scores }: { scores: Record<RubricKey, number | null> }) {
  return (
    <div className="rubric-grid averages">
      {RUBRIC.map((item) => (
        <div key={item.key}>
          <span>{item.label}</span>
          <b>{scores[item.key] == null ? 'Not evaluated' : `${scores[item.key]?.toFixed(2)} / 5`}</b>
        </div>
      ))}
    </div>
  )
}

export default App
