import { useCallback, useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'

type Assessment = {
  score: number
  status: string
  evidence: string
  reason: string
  issues: string[]
}
type Result = {
  evidence_values: Record<string,string>
  judge_status: string
  judge_model: string
  model_digest?: string
  rubric_version: string
  temperature: number
  evaluated_at: string
  error?: string
  summary_evaluation: {
    overall_score: number
    verdict: string
    criteria: Record<string, Assessment>
    hallucinations: string[]
    unsupported_claims: string[]
    contradictions: string[]
  }
  flags_evaluation: {
    overall_score: number | null
    verdict: string
    evaluated_flags: (Assessment & { name: string; text: string })[]
    contradictions: string[]
    missing_warnings: string[]
  }
  final_assessment: { verdict: string; recommendations: string[]; critical_issues: string[] }
}

function Findings({ title, items }: { title: string; items: string[] }) {
  return <div><h3>{title}</h3>{items.length ? <ul>{items.map((x,i)=><li key={i}>{x}</li>)}</ul> : <p>None reported</p>}</div>
}

function Detail({ name, value }: { name: string; value: Assessment }) {
  return <article>
    <div className="inline"><strong>{name.replaceAll('_',' ')}</strong><b>{value.score}/5</b>
      <span className={'pill '+value.status}>{value.status.replaceAll('_',' ')}</span></div>
    <p>{value.reason}</p>
    <small>Evidence field · {value.evidence}</small>
    {value.issues.map((issue,i)=><p key={i}>{issue}</p>)}
  </article>
}

export default function Quality({ id }: { id: string }) {
  const [result,setResult]=useState<Result|null>(null)
  const [busy,setBusy]=useState(true)
  const [error,setError]=useState('')
  const url='/api/analyses/'+encodeURIComponent(id)+'/quality'
  const request=useCallback(async (method:string,signal?:AbortSignal) => {
    try {
      const response=await fetch(url,{method,signal})
      if(!response.ok) throw new Error()
      const data=await response.json()
      if(!signal?.aborted)setResult(data)
    } catch {
      if(!signal?.aborted) setError('Could not retrieve this assessment. Check the backend and retry.')
    } finally {
      if(!signal?.aborted)setBusy(false)
    }
  },[url])
  useEffect(()=>{
    const controller=new AbortController()
    const load = async () => { await request('GET',controller.signal) }
    void load()
    return ()=>controller.abort()
  },[request])
  const summary=result?.summary_evaluation
  const flags=result?.flags_evaluation
  const final=result?.final_assessment
  return <section className="card quality" aria-busy={busy}>
    <div className="card-title">
      <div><h2 className="inline"><ShieldCheck/>AI Quality Assurance — LLM Judge</h2>
      <p>Checks text against model outputs. No MRI interpretation or clinical validation.</p></div>
      <button className="secondary" disabled={busy} onClick={()=>{setBusy(true);setError('');void request('POST')}}>{busy?'Checking…':result?'Run again':'Run quality check'}</button>
    </div>
    {busy?<progress aria-label="Checking quality"/>:error?<p role="alert">{error}</p>:!result?<p>Not evaluated</p>:<>
      <p>{result.judge_model || 'No judge configured'} · {result.rubric_version} · {new Date(result.evaluated_at).toLocaleString()}
        {result.temperature!=null && ' · Temperature '+result.temperature}
        {result.model_digest && <span title={result.model_digest}> · {result.model_digest.slice(0,12)}</span>}</p>
      {result.judge_status!=='completed'?<p className="error" role="alert">{result.judge_status.replaceAll('_',' ')} — {result.error}</p>:
        summary && flags && final && <>
          <div className="eval-grid">
            <div>Summary quality<h2>{summary.overall_score} / 5</h2>{summary.verdict}</div>
            <div>Flags consistency<h2>{flags.overall_score==null?'Not scored':flags.overall_score+' / 5'}</h2>{flags.verdict.replaceAll('_',' ')}</div>
            <div>Output quality verdict<h2 className={'pill '+final.verdict}>{final.verdict}</h2></div>
          </div>
          <details open><summary>Summary criteria</summary>
            {Object.entries(summary.criteria).map(([key,value])=><Detail key={key} name={key} value={value}/>)}
          </details>
          <details><summary>Evidence cited by the judge</summary>
            {Object.entries(result.evidence_values).map(([field,value])=><article key={field}><b>{field}</b><p>{value}</p></article>)}
          </details>
          <h3>Flags and warnings</h3>
          <p>The classifier has no separate flag list. These warnings come from the report. Reviewer decisions are excluded.</p>
          {flags.evaluated_flags.map(item=><div key={item.name}><blockquote>{item.text}</blockquote><Detail name={item.name} value={item}/></div>)}
          <div className="about-grid">
            <Findings title="Hallucinations" items={summary.hallucinations}/>
            <Findings title="Unsupported claims" items={summary.unsupported_claims}/>
            <Findings title="Contradictions" items={[...summary.contradictions,...flags.contradictions]}/>
            <Findings title="Missing warnings" items={flags.missing_warnings}/>
            <Findings title="Critical issues" items={final.critical_issues}/>
            <Findings title="Judge recommendations" items={final.recommendations}/>
          </div>
        </>}
    </>}
  </section>
}
