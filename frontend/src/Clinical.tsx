import Quality from './Quality'
import { useState, useRef, type ReactNode } from 'react'
import {
  ArrowRight,
  ArrowUpDown,
  ScanLine,
  Search,
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  Copy,
  Download,
  Plus,
  FileImage,
  CloudUpload,
  X,
  RefreshCw,
  Layers,
  Info,
} from 'lucide-react'
import ProbabilityChart from './ProbabilityChart'
import type { Analysis } from './App'

import { categories, pct, shortId } from './format'
const date = (a: Analysis) => new Date(a.created_at.replace(' ', 'T') + 'Z')
const localDay = (d: Date) =>
  [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')

export function PageHeading({
  title,
  sub,
  children,
}: {
  title: string
  sub: string
  children?: ReactNode
}) {
  return (
    <div className="heading">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      {children}
    </div>
  )
}

export function Records({
  rows,
  open,
  all,
  initial = '',
}: {
  rows: Analysis[]
  open: (id: string) => void
  all?: () => void
  initial?: string
}) {
  const [query, setQuery] = useState(initial)
  const [category, setCategory] = useState('')
  const [day, setDay] = useState('')
  const [page, setPage] = useState(0)
  const [order, setOrder] = useState({ key: 'created_at', dir: -1 })
  const columns = {
    id: 'Scan ID',
    created_at: 'Analysis date',
    predicted_class: 'Model prediction',
    confidence: 'Softmax (uncalibrated)',
    review_status: 'Human review',
  }
  type SortKey = keyof typeof columns
  const sorted = rows
    .filter(
      (a) =>
        (!day || localDay(date(a)) === day) &&
        (!category || a.predicted_class === category) &&
        [a.id, a.image_name, a.predicted_class]
          .join(' ')
          .toLowerCase()
          .includes(query.trim().toLowerCase()),
    )
    .sort((a, b) => {
      const k = order.key as SortKey
      return order.dir * (a[k] < b[k] ? -1 : a[k] > b[k] ? 1 : 0)
    })
  const start = page * 10
  return (
    <section className="card records">
      {all ? (
        <div className="card-title">
          <h2>Recent analyses</h2>
          <button className="link" onClick={all}>
            View history <ArrowRight />
          </button>
        </div>
      ) : (
        <div className="filters" onChange={() => setPage(0)}>
          <label className="search">
            <Search />
            <input
              aria-label="Search records"
              placeholder="Search scan ID or filename"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <select
            aria-label="Classification"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">All categories</option>
            {categories.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
          <input
            aria-label="Analysis date"
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value)}
          />
          <select
            className="mobile-sort"
            aria-label="Sort records"
            value={order.key + ':' + order.dir}
            onChange={(e) => {
              const [key, dir] = e.target.value.split(':')
              setOrder({ key, dir: Number(dir) })
            }}
          >
            {Object.entries(columns).flatMap(([key, label]) =>
              [1, -1].map((dir) => (
                <option key={key + dir} value={key + ':' + dir}>
                  {label} {dir === 1 ? 'ascending' : 'descending'}
                </option>
              )),
            )}
          </select>
          <button
            className="link"
            onClick={() => {
              setQuery('')
              setCategory('')
              setDay('')
              setPage(0)
            }}
          >
            Clear
          </button>
        </div>
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {Object.entries(columns).map(([key, label]) => (
                <th
                  key={key}
                  aria-sort={order.key === key ? (order.dir > 0 ? 'ascending' : 'descending') : 'none'}
                >
                  {all ? (
                    label
                  ) : (
                    <button
                      onClick={() => {
                        setOrder({ key, dir: key === order.key ? -order.dir : 1 })
                        setPage(0)
                      }}
                    >
                      {label}
                      <ArrowUpDown size={12} />
                    </button>
                  )}
                </th>
              ))}
              <th>Report</th>
            </tr>
          </thead>
          <tbody>
            {sorted.slice(start, start + (all ? 5 : 10)).map((a) => (
              <tr key={a.id}>
                <td>
                  <button className="scan" title={a.id} onClick={() => open(a.id)}>
                    {a.image_path && (
                      <img
                        alt=""
                        src={'/uploads/' + a.image_path.split('/').pop()}
                        onError={(e) => (e.currentTarget.hidden = true)}
                      />
                    )}
                    {shortId(a.id)}
                  </button>
                </td>
                <td>
                  {date(a).toLocaleDateString('en-GB', {
                    day: '2-digit',
                    month: 'short',
                    year: 'numeric',
                  })}
                  <small>
                    {date(a).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}
                  </small>
                </td>
                <td>{a.predicted_class}</td>
                <td>
                  <div className="inline">
                    <strong>{pct(a.confidence)}</strong>
                    <meter aria-label="Uncalibrated softmax probability" min="0" max="1" value={a.confidence} />
                  </div>
                </td>
                <td>
                  <span className={'pill ' + a.review_status.split(' ')[0]}>{a.review_status}</span>
                </td>
                <td>
                  <button className="link" onClick={() => open(a.id)}>
                    View <ChevronRight />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!sorted.length && (
        <p className="empty">
          {rows.length ? 'No scans match these filters.' : 'Your first analysis will appear here.'}
        </p>
      )}
      {!all && sorted.length > 0 && (
        <div className="pager">
          {start + 1}–{Math.min(sorted.length, start + 10)} of {sorted.length}
          <button aria-label="Previous" disabled={!page} onClick={() => setPage(page - 1)}>
            <ChevronLeft />
          </button>
          <button
            aria-label="Next"
            disabled={start + 10 >= sorted.length}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      )}
    </section>
  )
}

export function Performance({ data, more }: { data: any; more?: () => void }) {
  return (
    <section className="card performance">
      <div className="card-title">
        <h2>Model performance</h2>
        {more && (
          <button className="link" onClick={more}>
            Model insights <ArrowRight />
          </button>
        )}
      </div>
      {data ? (
        <>
          <div
            className="ring"
            style={{ background: 'conic-gradient(#129c95 ' + pct(data.accuracy, 2) + ', #e6eff1 0)' }}
          >
            <div>
              <strong>{pct(data.accuracy, 2)}</strong>Four-class accuracy
            </div>
          </div>
          <p>{data.test_sample_count} held-out images</p>
          {['precision', 'recall', 'f1'].map((k) => (
            <div className="bar" key={k}>
              Macro {k === 'f1' ? 'F1' : k}
              <strong>{pct(data[k + '_macro'], 2)}</strong>
              <meter aria-label={k} max="1" value={data[k + '_macro']} />
            </div>
          ))}
        </>
      ) : (
        <p>Not evaluated</p>
      )}
    </section>
  )
}

export function Upload({
  file,
  preview,
  choose,
  loading,
  analyze,
  error,
}: {
  file: File | null
  preview: string
  choose: (f?: File) => void
  loading: boolean
  analyze: () => void
  error: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [dimensions, setDimensions] = useState('')
  const [drag, setDrag] = useState(false)
  return (
    <>
      <PageHeading title="New Analysis" sub="Upload a single 2D brain MRI to begin your review." />
      <div className="split">
        <section className="card">
          <div className="card-title">
            <h2>MRI image</h2>
            {file && (
              <div className="inline">
                <button disabled={loading} onClick={() => input.current?.click()}>
                  <RefreshCw />
                  Replace
                </button>
                <button disabled={loading} onClick={() => choose()}>
                  <X />
                  Remove
                </button>
              </div>
            )}
          </div>
          <input
            hidden
            type="file"
            ref={input}
            disabled={loading}
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => {
              if (e.target.files?.[0]) choose(e.target.files[0])
              e.target.value = ''
            }}
          />
          <button
            className={'drop ' + (drag ? 'drag ' : '') + (file ? 'loaded' : '')}
            disabled={loading}
            onClick={() => input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault()
              setDrag(true)
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDrag(false)
              if (!loading) choose(e.dataTransfer.files[0])
            }}
          >
            {file ? (
              <img
                src={preview}
                alt="Selected MRI"
                onLoad={(e) =>
                  setDimensions(
                    e.currentTarget.naturalWidth + ' × ' + e.currentTarget.naturalHeight + ' px',
                  )
                }
                onError={() => setDimensions('Preview unavailable')}
              />
            ) : (
              <>
                <span className="upload-symbol">
                  <ScanLine />
                  <CloudUpload />
                </span>
                <b>Drop your MRI image here</b>
                <span>JPEG, PNG or WebP · Up to 10 MB</span>
                <span className="secondary">Browse files</span>
              </>
            )}
          </button>
          {file && (
            <p className="inline">
              <FileImage />
              {file.name} · {Math.ceil(file.size / 1024)} KB · {dimensions}
            </p>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {loading && <progress aria-label="Uploading and processing MRI" />}
          <button className="primary full" disabled={!file || loading} onClick={analyze}>
            <ScanLine />
            {loading ? 'Uploading and processing MRI…' : 'Start Analysis'}
          </button>
        </section>
        <aside className="card guide">
          <h2>Analysis workflow</h2>
          {['Class probabilities', 'Grad-CAM comparison', 'Review summary'].map((x, i) => (
            <div key={x}>
              <span>0{i + 1}</span>
              <div>
                <b>{x}</b>
                <p>
                  {
                    [
                      'Compare model scores across four categories.',
                      'See which regions influenced the prediction.',
                      'Check the generated text and record your decision.',
                    ][i]
                  }
                </p>
              </div>
            </div>
          ))}
          <p className="note">
            <Info />
            Use de-identified research images only. Check that the entire scan is visible.
          </p>
        </aside>
      </div>
    </>
  )
}

export function Report({
  scan,
  platform = false,
  another,
  toast,
  children,
}: {
  platform?: boolean
  scan: Analysis
  another: () => void
  toast: (s: string) => void
  children: ReactNode
}) {
  const [zoom, setZoom] = useState(1)
  const [mode, setMode] = useState('Compare')
  const names = ['Original MRI', 'Grad-CAM']
  return (
    <>
      <PageHeading
        title="Analysis Results"
        sub={'Scan ' + shortId(scan.id) + (platform ? ' / Processing · ' : ' / Human review · ') + scan.review_status}
      >
        <div className="inline">
          <a
            className="secondary"
            href={
              'data:text/plain;charset=utf-8,' +
              encodeURIComponent(scan.summary + '\n\nSummary source: ' + scan.summary_source)
            }
            download={'NeuroScan-' + shortId(scan.id) + '.txt'}
          >
            <Download />
            Download report
          </a>
          <button className="primary" onClick={another}>
            <Plus />
            New Analysis
          </button>
        </div>
      </PageHeading>
      <div className="split">
        <section className="card viewer">
          <div className="card-title">
            <div className="tabs">
              {['Compare', ...names].map((n) => (
                <button key={n} aria-pressed={mode === n} onClick={() => setMode(n)}>
                  {n}
                </button>
              ))}
            </div>
            <div className="inline">
              <button title="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(zoom - 0.25)}>
                <ZoomOut />
              </button>
              <button title="Reset zoom" onClick={() => setZoom(1)}>
                <RotateCcw />
              </button>
              <button title="Zoom in" disabled={zoom >= 3} onClick={() => setZoom(zoom + 0.25)}>
                <ZoomIn />
              </button>
            </div>
          </div>
          <div className="images">
            {[scan.original_image, scan.heatmap_image].map(
              (src, i) =>
                (mode === 'Compare' || mode === names[i]) && (
                  <figure key={names[i]}>
                    <figcaption>{names[i]}</figcaption>
                    <div>
                      {src ? (
                        <img
                          alt={names[i]}
                          src={src}
                          style={{ width: zoom * 100 + '%', height: zoom * 100 + '%' }}
                        />
                      ) : (
                        'Image unavailable'
                      )}
                    </div>
                  </figure>
                ),
            )}
          </div>
          <p className="inline">
            <Layers />
            Grad-CAM shows model influence. It cannot establish tumour boundaries.
          </p>
        </section>
        <section className="card score">
          <h2>Model prediction</h2>
          <p>Highest scoring category</p>
          <h1>{scan.predicted_class}</h1>
          <b>{pct(scan.confidence)} uncalibrated softmax probability</b>
          <ProbabilityChart probabilities={scan.probabilities} />
          <p className="note">
            These probabilities describe the classifier output for this image. They do not establish a diagnosis.
          </p>
        </section>
      </div>
      <div className="split">
        <section className="card">
          <div className="card-title">
            <h2>Review summary</h2>
            <button
              className="link"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(scan.summary)
                  toast('Summary copied')
                } catch {
                  toast('Clipboard unavailable')
                }
              }}
            >
              <Copy />
              Copy
            </button>
          </div>
          <p>Summary source · {scan.summary_source}</p>
          <p className="note">
            An LLM judge score evaluates report wording. A human review decision is recorded separately.
          </p>
          <pre className="summary">{scan.summary}</pre>
        </section>
        {children}
      </div>
      {!platform && <Quality key={scan.id} id={scan.id} />}
    </>
  )
}
