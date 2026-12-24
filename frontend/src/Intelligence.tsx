import { useEffect, useRef, useState } from 'react'
import { ArrowRight, ArrowUpRight, BookOpen, History, MessageSquarePlus, Send, Sparkles } from 'lucide-react'
import './intelligence.css'

export type Context = { study: string | null; conversation?: string; flag?: string }
type Source = {
  id: string; kind: string; title: string; text: string; url?: string; publisher?: string
  document?: string; item?: string; page?: number; start?: number; end?: number
  certainty?: string; polarity?: string; date?: string; section?: string; method?: string; related: string[]
}
type Message = { role: 'user' | 'assistant'; content: string; status: string; model?: string; sources: Source[]; at: string }
type Thread = { id: string; study: string | null; updated: string; flag?: string }
type Props = {
  initial: Context
  request: (path: string, init?: RequestInit) => Promise<any>
  expand?: (context: Context) => void
  onContextChange?: (context: Context) => void
}

function Citation({ source: s, index }: { source: Source; index: number }) {
  return <details className="ci-ref">
    <summary>[{index}] {s.title}{s.page ? ' · page ' + s.page : ''}</summary>
    <p>{s.text}</p>
    <small>{[s.publisher, s.date, s.section, s.method, s.certainty, s.polarity].filter(Boolean).join(' · ')}</small>
    {s.document && <small>Source {s.document}{s.start != null && ' · characters ' + s.start + '–' + s.end}</small>}
    {s.related?.length > 0 && <small>Linked evidence: {s.related.join(', ')}</small>}
    {s.url && <a href={s.url} rel="noreferrer" target="_blank">Open reference ↗</a>}
  </details>
}

const root = '/intelligence'
export function Intelligence({ initial, request, expand, onContextChange }: Props) {
  const [scope, setScope] = useState(initial)
  const [showHistory, setShowHistory] = useState(false)
  const [reset, setReset] = useState(0)
  const [studies, setStudies] = useState<{id:string; label:string}[]>([])
  const [threads, setThreads] = useState<Thread[]>([])
  const [error, setError] = useState('')
  const [revision, reload] = useState(0)
  const { study } = scope
  const label = study ? (studies.find(s => s.id === study)?.label ?? 'Study') + ' · ' + study.slice(0,8) : 'General medical knowledge'
  useEffect(() => {
    let active = true
    Promise.all([request(root+'/studies'),request(root+'/conversations')]).then(([options, recent]) => {
      if (active) { setStudies(options); setThreads(recent); setError('') }
    }).catch(e => { if (active) setError(String(e)) })
    return () => { active=false }
  }, [request,revision])
  function change(next: Context) {
    setShowHistory(false)
    setScope(next)
    setReset((n) => n + 1)
    onContextChange?.(next)
  }
  return <div className={'ci' + (expand ? ' ci-compact' : '')}>
    {!expand && <section className="ci-history">
      <button className="secondary" onClick={()=>change({study})}><MessageSquarePlus size={16}/> New conversation</button>
      <label>Study context
        <select value={study ?? ''} onChange={e=>change({study:e.target.value || null})}>
          <option value="">General knowledge</option>
          {study && !studies.some(s=>s.id===study) && <option value={study}>{label}</option>}
          {studies.map(s=><option key={s.id} value={s.id}>{s.label} · {s.id.slice(0,8)}</option>)}
        </select>
      </label>
      <button className="ci-history-toggle secondary" type="button" aria-expanded={showHistory} onClick={()=>setShowHistory(!showHistory)}>
        <History size={16}/> History ({threads.length})
      </button>
      <div className={'ci-threads'+(showHistory?' is-open':'')}>
      <h3>Recent conversations</h3>
      {!threads.length && <p>No conversations yet.</p>}
      {threads.map(t=><button key={t.id} aria-current={scope.conversation===t.id?'true':undefined} className="ci-recent" onClick={()=>change({study:t.study,conversation:t.id,flag:t.flag})}>
        {t.study ? (t.flag ? 'Flag · ' : 'Study · ')+t.study.slice(0,8) : 'General knowledge'}
        <small>{new Date(t.updated).toLocaleString()}</small>
      </button>)}
      </div>
    </section>}
    <section className="ci-main">
      {error && <p role="alert">{error} <button className="link" onClick={()=>reload(v=>v+1)}>Retry</button></p>}
      <Chat
        key={reset}
        initial={scope}
        request={request}
        expand={expand}
        onContextChange={onContextChange}
        label={label}
        refresh={() => reload((v) => v + 1)}
      />
    </section>
  </div>
}

function Chat({initial,request,expand,onContextChange,label,refresh}: Props & {label:string;refresh:()=>void}) {
  const [id,setId]=useState(initial.conversation)
  const [messages,setMessages]=useState<Message[]>([])
  const [draft,setDraft]=useState('')
  const [error,setError]=useState('')
  const [loading,setLoading]=useState(true)
  const [sending,setSending]=useState(false)
  const [suggestions,setSuggestions]=useState<string[]>([])
  const [library,setLibrary]=useState<Source[]>([])
  const [model,setModel]=useState<{available:boolean;reason:string;model:string}>()
  const [retry,setRetry]=useState({thread:initial.conversation})
  const scroll=useRef<HTMLDivElement>(null)
  const editor=useRef<HTMLTextAreaElement>(null)
  useEffect(()=>{
    let active=true
    Promise.all([request(root+'/availability'),request(root+'/suggestions'+(initial.study?'?study='+encodeURIComponent(initial.study):'')),
      request(root+'/sources'), retry.thread ? request(root+'/conversations/'+retry.thread) : null]).then(([state,questions,refs,history])=>{
      if (!active) return
      if (history && (history.study!==initial.study || (history.flag??null)!==(initial.flag??null))) throw Error('Conversation context mismatch.')
      setModel(state); setSuggestions(questions); setLibrary(refs); setMessages(history?.messages ?? [])
    }).catch(e=>{ if(active) setError(String(e)) }).finally(()=>{if(active)setLoading(false)})
    return ()=>{active=false}
  },[request,initial,retry]) // The first send creates an empty thread without reloading history.
  useEffect(()=>{
    const log=scroll.current
    if(!log) return
    const answer=log.querySelector('article:last-of-type')
    log.scrollTop=sending ? log.scrollHeight : answer ? answer.getBoundingClientRect().top-log.getBoundingClientRect().top+log.scrollTop-12 : 0
  },[messages,sending])
  async function send(){
    const question=draft.trim()
    if(!question || sending || loading || !model?.available || error) return
    setSending(true)
    try {
      const post=(path:string,body:unknown)=>request(root+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
      const thread=id ?? (await post('/conversations',{study:initial.study,flag:initial.flag??null})).id
      setId(thread)
      const history=await post('/conversations/'+thread+'/messages',{question,study:initial.study,turn:messages.length})
      if(history.study!==initial.study || (history.flag??null)!==(initial.flag??null)) throw Error('Conversation context mismatch.')
      setMessages(history.messages); setDraft(''); refresh()
      if (!initial.conversation) onContextChange?.({...initial,conversation:thread})
    } catch(e){setError(String(e))} finally{setSending(false)}
  }
  return <>
    <div className="ci-heading"><div><strong>{expand?'Ask NeuroScan AI':'AI assistant'}</strong>
      <small>{label}{initial.flag?' · Flag '+initial.flag.slice(0,8):''}</small></div>
      {!expand && model?.available && <small className="ci-local">Local model · {model.model}</small>}
      {expand && <button disabled={sending} className="link" onClick={()=>expand({...initial,conversation:id})}>Open conversation <ArrowUpRight size={15}/></button>}
    </div>
    {loading && <p role="status">Checking local model and conversation…</p>}
    {(error || model?.available===false) && <p className="ci-notice" role="alert">{error || model?.reason} <button className="link" disabled={loading} onClick={()=>{setError('');setLoading(true);setRetry({thread:id})}}>Retry</button></p>}
    <div className="ci-log" ref={scroll} role="log" aria-label="Conversation">
      {!messages.length && !loading && <div className="ci-welcome">
        <Sparkles size={22}/><h3>{initial.flag?'Investigate this discrepancy':initial.study?'Explore this study':'Explore medical references'}</h3>
        <p>{initial.study?'Ask about verified passages, uncertainty or model output.':'Explore neurological conditions using the local reference collection. No study is attached.'}</p>
        {suggestions.map(q=><button key={q} onClick={()=>{setDraft(q);editor.current?.focus()}}>{q}<ArrowRight size={16} aria-hidden="true"/></button>)}
      </div>}
      {messages.map((m,i)=><article key={i} className={'ci-'+m.role}>
        <small>{m.role==='user'?'You':m.status==='grounded'?'AI-selected evidence · '+m.model:'Assistant · '+m.status} · {new Date(m.at).toLocaleTimeString()}</small>
        {m.content.split('\n\n').map((part,n)=><p key={n}>{part}</p>)}
        {!!m.sources?.length && <h4>Sources ({m.sources.length})</h4>}
        {m.sources?.map((s,j)=><Citation key={s.id} source={s} index={j+1}/>)}
      </article>)}
      {sending && <p role="status">Checking sources with local Ollama…</p>}
    </div>
    <form onSubmit={e=>{e.preventDefault(); void send()}}>
      <textarea ref={editor} aria-label="Clinical question" rows={2} maxLength={1200} placeholder={messages.length?'Ask a follow-up…':'Ask a question or choose a suggestion…'} value={draft}
        disabled={sending} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send()}}}/>
      <button aria-label="Send question" className="primary" disabled={!draft.trim()||loading||sending||!model?.available||!!error}><Send size={17}/></button>
    </form>
    <small>Research only · Use de-identified text. No scan interpretation or treatment advice. Verify the original report with a radiologist.</small>
    {!expand && <details className="ci-library"><summary><BookOpen size={15}/> Reference collection ({library.length})</summary>
      {library.map((s,i)=><Citation key={s.id} source={s} index={i+1}/>)}</details>}
  </>
}
