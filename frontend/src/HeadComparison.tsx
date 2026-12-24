import { useState } from 'react'
import { GitCompareArrows } from 'lucide-react'
import { Performance } from './Clinical'
import { categories, pct } from './format'
import snapshot from './headComparison.json'
import { candidate, matchesComparison, original } from './headMetrics'
import './headComparison.css'

const pp = (a:number,b:number) => {
  const change=(b-a)*100
  return (change>0?'+':'')+change.toFixed(2)+' pp'
}

function Comparison() {
  const [recall,setRecall]=useState(false)
  const rows: [string, number, number, boolean?][] = recall
    ? original.classes.map((key,i)=>[categories[i],original.per_class[key].recall,candidate.per_class[key].recall])
    : [
        ['Four-class accuracy',original.accuracy,candidate.accuracy],
        ['Macro F1',original.f1_macro,candidate.f1_macro],
        ['Binary accuracy',original.binary_abnormality.accuracy,candidate.binary_abnormality.accuracy],
        ['Correct predictions',original.correct,candidate.correct,true],
        ['Missed tumors',original.missed,candidate.missed,true],
        ['False alarms',original.alarms,candidate.alarms,true],
      ]
  return <section className="card head-comparison" aria-label="Checkpoint comparison">
    <div className="head-controls">
      <h2><GitCompareArrows size={20} aria-hidden="true"/> ResNet50 comparison</h2>
      <div className="head-toggle" role="group" aria-label="Comparison metric">
        <button aria-pressed={!recall} onClick={()=>setRecall(false)}>Overview</button>
        <button aria-pressed={recall} onClick={()=>setRecall(true)}>Class recall</button>
      </div>
    </div>
    <div className="head-grid">
      <div className="head-summary">
        <strong>Candidate · Offline evaluation</strong>
        <div><b>{pct(candidate.accuracy,2)}</b> <span>{pp(original.accuracy,candidate.accuracy)}</span></div>
        <p>Four-class accuracy on {original.test_sample_count} test images. The candidate corrected {snapshot.corrected} previous errors and introduced {snapshot.regressed} new ones.</p>
        <p><strong>Trade-off</strong> · Missed tumors fell from {original.missed} to {candidate.missed}. False alarms rose from {original.alarms} to {candidate.alarms}, and meningioma recall fell from {pct(original.per_class.meningioma.recall,2)} to {pct(candidate.per_class.meningioma.recall,2)}.</p>
      </div>
      <div className="head-table">
        <table aria-label={recall?'Recall by class':'Test metrics'}>
          <thead><tr><th>{recall?'Class':'Metric'}</th><th>Original</th><th>Candidate</th><th>Change</th></tr></thead>
          <tbody>{rows.map(([label,a,b,count])=><tr key={label}>
            <th scope="row">{label}</th><td>{count?a:pct(a,2)}</td><td><strong>{count?b:pct(b,2)}</strong></td>
            <td>{count?(b>a?'+':'')+(b-a):pp(a,b)}</td>
          </tr>)}</tbody>
        </table>
        <small>pp = percentage points. Binary accuracy groups all tumor categories together.</small>
      </div>
    </div>
    <details><summary>Evaluation details</summary>
      <p>Both checkpoints used the same test images. Only the classification head changed. Patient-level independence is unverified. Scores are for research use.</p>
      <p>Saved checkpoint IDs · Original <code>{snapshot.original.sha256.slice(0,12)}</code> · Candidate <code>{snapshot.candidate.sha256.slice(0,12)}</code></p>
    </details>
  </section>
}

export function ModelPerformance({metrics}:{metrics:typeof original}) {
  const [inspectCandidate,setInspectCandidate]=useState(false)
  const matches=matchesComparison(metrics)
  const preview=inspectCandidate && matches
  const data=preview?candidate:metrics
  return <div className="model-evaluation">
    {matches ? <Comparison/> : <p role="status">The saved comparison does not match this evaluation. Showing server metrics only.</p>}
    <div className="head-controls">
      <h2>{preview?'Candidate':'Original'} · Test results</h2>
      {matches && <div className="head-toggle" role="group" aria-label="Inspect checkpoint">
        <button aria-pressed={!preview} onClick={()=>setInspectCandidate(false)}>Original</button>
        <button aria-pressed={preview} onClick={()=>setInspectCandidate(true)}>Candidate</button>
      </div>}
    </div>
    <p className="head-caption">Switching results only changes this view. New scans use the server’s configured checkpoint.</p>
    <div className="split">
      <section className="card">
        <h2>Per-class results</h2>
        <p>Four-class accuracy {pct(data.accuracy,2)} · Binary accuracy {pct(data.binary_abnormality.accuracy,2)}</p>
        <div className="scroll"><table>
          <thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead>
          <tbody>{data.classes.map((key,i)=><tr key={key}>
            <td>{categories[i]}</td>
            {(['precision','recall','f1'] as const).map(field=><td key={field}>{pct(data.per_class[key][field],2)}</td>)}
          </tr>)}</tbody>
        </table></div>
        <h3>Confusion matrix</h3>
        <div className="scroll"><table aria-label="Confusion matrix">
          <thead><tr><th>Actual ↓ / Predicted →</th>{categories.map(c=><th key={c}>{c}</th>)}</tr></thead>
          <tbody>{data.confusion_matrix.map((row,i)=><tr key={i}>
            <th scope="row">{categories[i]}</th>{row.map((n,j)=><td key={j} className={i===j?'head-correct':''}>{n}</td>)}
          </tr>)}</tbody>
        </table></div>
      </section>
      <Performance data={data}/>
    </div>
  </div>
}
