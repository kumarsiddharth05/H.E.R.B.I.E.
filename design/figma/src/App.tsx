import { useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import DoomArt from './DoomArt'
import Illustration from './Illustration'
import { featured, identify, images, replies, sources as editorialSources, trail } from './editorial'
import type { Art, Reply as EditorialReply, Topic as EditorialTopic } from './editorial'

const paths = {
  panel: 'M3 5h18v14H3zM9 5v14', plus: 'M12 5v14M5 12h14', search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM16 16l4 4',
  chat: 'M4 5h16v11H9l-5 4z', settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm0-5v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4m0-12.8L17 7M7 17l-1.4 1.4',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3 12h18M12 3c5 4 5 14 0 18-5-4-5-14 0-18Z', down: 'm6 9 6 6 6-6', diagonal: 'M6 18 18 6M8 6h10v10', arrow: 'M4 12h16m-6-6 6 6-6 6', up: 'M12 20V4m-6 6 6-6 6 6',
  doom: 'm12 2 7 5 2 10-9 5-9-5L5 7zM8 8h8l2 6-6 5-6-5zM8 12l3 1m5-1-3 1m-2 2h2', orbit: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm-8-6c2 4 19-3 16-6S2 11 4 15Z', venom: 'M4 6c1 9 4 10 8 7-3-1-4-3-8-7Zm16 0c-1 9-4 10-8 7 3-1 4-3 8-7ZM8 17l4 3 4-3', split: 'M3 5h7v14H3zm11 0h7v14h-7zM6 9h1m10 0h1M6 13h1m10 0h1',
  close: 'm6 6 12 12M6 18 18 6', copy: 'M8 8h12v12H8zM16 4H4v12', refresh: 'M20 11a8 8 0 1 0-2 6M20 5v6h-6', book: 'M4 4h14v16H6a2 2 0 0 1 0-4h12M8 8h6m-6 4h6',
  check: 'm5 12 4 4L19 6', stop: 'M6 6h12v12H6z', info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-10v6m0-10v1', chip: 'M6 6h12v12H6zM9 9h6v6H9zM9 2v4m6-4v4m-6 12v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4',
}
type IconName = keyof typeof paths
function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0"><path d={paths[name]} /></svg>
}
function Wordmark({ hero = false }: { hero?: boolean }) {
  return (
    <svg role="img" aria-label="HERBIE" viewBox="0 0 252 105" width="252" height="105" className={`block h-auto max-w-full ${hero ? 'w-[153px] sm:w-[186px]' : 'w-[88px]'}`}>
      <rect width="252" height="105" fill="#dc202d"/>
      <g fill="#fff8f5" fillRule="evenodd" transform="translate(5 5) scale(1.017 .87)">
        <path d="M11 12h16v34h6V12h16v86H33V62h-6v36H11z"/>
        <path d="M51 12h34v16H67v17h15v16H67v21h18v16H51z"/>
        <path d="M87 12h18c15 0 24 10 24 28 0 11-3 19-10 24l10 34h-17l-8-29h-1v29H87zm16 16v26h1c6 0 9-4 9-13s-3-13-9-13z"/>
        <path d="M131 12h19c14 0 21 9 21 23 0 9-3 15-8 18 6 3 9 10 9 20 0 16-8 25-22 25h-19zm16 16v17h2c4 0 6-3 6-9s-2-8-6-8zm0 33v21h2c5 0 7-3 7-11 0-7-2-10-7-10z"/>
        <path d="M174 12h17v86h-17z"/>
        <path d="M193 12h34v16h-18v17h15v16h-15v21h18v16h-34z"/>
      </g>
    </svg>
  )
}
function RobotMark() {
  return <span className="grid size-8 shrink-0 place-items-center rounded-sm bg-brand text-white"><svg width="23" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 2v4M5 8l3-3h8l3 3 2 8-4 4H7l-4-4zM6 12h12v4H6z" stroke="currentColor" strokeWidth="1.5"/><path d="M9 12v4m6-4v4M1 11v5m22-5v5" stroke="currentColor" strokeWidth="1.5"/></svg></span>
}
const providers = [
  { name: 'Groq', model: 'Llama 3.3 70B', state: 'Available in demo', color: 'bg-emerald-400' },
  { name: 'Cloudflare', model: 'Llama 3.1 8B', state: 'Rate-limited', color: 'bg-amber-400' },
  { name: 'SambaNova', model: 'Llama 3.3 70B', state: 'Unverified', color: 'bg-zinc-400' },
  { name: 'Inferbase', model: 'Not verified', state: 'Quota exhausted', color: 'bg-orange-400' },
  { name: 'OVHcloud', model: 'Not configured', state: 'Unavailable', color: 'bg-rose-400' },
]
type Turn = { id: number; question: string; topic: EditorialTopic; provider: string; status: 'generating' | 'done' | 'incomplete' | 'failed'; error?: string; continued?: boolean; followup?: boolean }
type Conversation = { id: number; title: string; turns: Turn[]; parent?: { id: number; turn: number } }
const initialConversations: Conversation[] = [
  { id: 1, title: 'The Doctor Doom rabbit hole', turns: [
    { id: 11, question: featured[0].prompt, topic: 'doom', provider: 'Groq', status: 'done' },
    { id: 12, question: 'But does he genuinely care about the people of Latveria?', topic: 'latveria', provider: 'Groq', status: 'done' },
    { id: 13, question: 'Then why does he hate Reed so much?', topic: 'reed', provider: 'Groq', status: 'done' },
  ] },
  { id: 2, title: 'Mapping the Marvel multiverse', turns: [{ id: 21, question: 'How does the Marvel multiverse work?', topic: 'multiverse', provider: 'Groq', status: 'done' }] },
  { id: 3, title: 'The origins of Venom', turns: [{ id: 31, question: 'How did Venom become an antihero?', topic: 'venom', provider: 'Groq', status: 'incomplete' }] },
  { id: 4, title: 'Scarlet Witch across worlds', turns: [{ id: 41, question: featured[3].prompt, topic: 'wanda', provider: 'Groq', status: 'done' }] },
]
const iconButton = 'inline-flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-sm text-muted hover:bg-white/[.07] hover:text-paper'

function Dialog({ title, onClose, children, side = false, wide = false }: { title: string; onClose: () => void; children: ReactNode; side?: boolean; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal() }, [])
  return <dialog ref={ref} aria-label={title} onClose={onClose} onClick={e => { if (e.target === e.currentTarget) { const r = e.currentTarget.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) ref.current?.close() } }} className={`fixed max-h-[100dvh] overflow-auto border border-line bg-rail text-paper shadow-2xl backdrop:bg-black/75 ${side ? 'inset-y-0 right-0 left-auto m-0 h-[100dvh] w-full max-w-[430px]' : `inset-0 m-auto w-[calc(100%-2rem)] rounded-md ${wide ? 'max-w-[740px]' : 'max-w-[490px]'}`}`}>
    <div className="flex items-center justify-between gap-4 border-b border-line px-5 py-3 sm:px-6"><h2 className="font-display text-2xl font-medium">{title}</h2><button autoFocus className={iconButton} aria-label="Close dialog" onClick={() => ref.current?.close()}><Icon name="close"/></button></div>
    <div className="p-5 sm:p-6">{children}</div>
  </dialog>
}

function Figure({ art, onView, shape = 'portrait' }: { art: Art; onView: (art: Art) => void; shape?: 'portrait' | 'wide' | 'pair' }) {
  return <figure className="min-w-0">
    <button type="button" onClick={() => onView(art)} aria-label={`Enlarge ${images[art].title}`} className={`group relative isolate block w-full overflow-hidden rounded-md border border-white/15 bg-[#28282a] text-left ${shape === 'portrait' ? 'aspect-[1.08]' : shape === 'wide' ? 'aspect-[2.35]' : 'aspect-[1.5]'}`}>
      <Illustration art={art}/>
      <span className="absolute right-2.5 bottom-2.5 grid size-8 place-items-center rounded-sm bg-[#121114]/90 text-paper group-hover:bg-brand"><Icon name="diagonal" size={17}/></span>
    </button>
    <figcaption className="mt-2 text-sm leading-snug text-muted">{images[art].caption}</figcaption>
  </figure>
}

function Exploration({ id, onBranch, onRevisit, hasPoint }: { id: string; onBranch: (point: typeof trail[number]) => void; onRevisit: (turn: number) => void; hasPoint: (point: typeof trail[number]) => number | undefined }) {
  return <details id={id} className="group scroll-mt-5 rounded-md border border-line bg-rail">
    <summary className="flex min-h-12 list-none items-center gap-3 px-4 text-sm font-semibold [&::-webkit-details-marker]:hidden"><span className="text-signal"><Icon name="orbit"/></span> Exploration trail <span className="ml-auto text-muted transition-transform group-open:rotate-180"><Icon name="down" size={16}/></span></summary>
    <div className="border-t border-line px-4 pt-3 pb-4">
      <p className="mb-2 text-sm leading-relaxed text-muted">Revisit a point in this discussion or start a branch without leaving it behind.</p>
      <ol className="divide-y divide-line">{trail.map(point => {
        const visited = hasPoint(point)
        return <li key={point.topic} className="flex min-h-11 flex-wrap items-center justify-between gap-x-3"><span className="flex items-center gap-2 text-sm"><span className={`size-1.5 rounded-full ${visited ? 'bg-signal' : 'bg-muted'}`}/>{point.name}</span><div className="flex items-center gap-2">{visited !== undefined && <button type="button" onClick={() => onRevisit(visited)} className="min-h-11 px-1.5 text-sm text-muted hover:text-paper">Revisit</button>}<button type="button" onClick={() => onBranch(point)} className="inline-flex min-h-11 items-center gap-1 px-1.5 text-sm text-signal hover:text-paper" aria-label={`Branch into ${point.name}`}>Branch <Icon name="diagonal" size={14}/></button></div></li>
      })}</ol>
    </div>
  </details>
}

export default function App() {
  const [conversations, setConversations] = useState(initialConversations)
  const [active, setActive] = useState<number | null>(1)
  const [collapsed, setCollapsed] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [search, setSearch] = useState('')
  const [draft, setDraft] = useState('')
  const [provider, setProvider] = useState(providers[0])
  const [menu, setMenu] = useState<'provider' | null>(null)
  const [settings, setSettings] = useState(false)
  const [clearConfirm, setClearConfirm] = useState(false)
  const [scenario, setScenario] = useState('standard')
  const [source, setSource] = useState<number | null>(null)
  const [viewing, setViewing] = useState<Art | null>(null)
  const [feature, setFeature] = useState(0)
  const [rotationPaused, setRotationPaused] = useState(false)
  const [copied, setCopied] = useState<number | null>(null)
  const [copyError, setCopyError] = useState(false)
  const sequence = useRef(100)
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>())
  const input = useRef<HTMLTextAreaElement>(null)
  const feed = useRef<HTMLDivElement>(null)
  const navigation = useRef<HTMLButtonElement>(null)
  const selectors = useRef<HTMLDivElement>(null)
  const originalArt = useRef<HTMLDivElement>(null)
  const current = conversations.find(item => item.id === active)
  const generating = current?.turns.some(turn => turn.status === 'generating') ?? false
  const latest = current?.turns.at(-1)
  const explorationTurn = current?.turns.find(turn => turn.status === 'done' && !turn.followup && replies[turn.topic].trail)
  const history = conversations.filter(item => `${item.title} ${item.turns.map(t => t.question).join(' ')}`.toLowerCase().includes(search.trim().toLowerCase()))
  const spotlight = featured[feature]

  useEffect(() => { const pending = timers.current; return () => pending.forEach(clearTimeout) }, [])
  useEffect(() => {
    if (active !== null || rotationPaused || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const rotation = setInterval(() => setFeature(index => (index + 1) % featured.length), 10000)
    return () => clearInterval(rotation)
  }, [active, rotationPaused])
  useEffect(() => {
    if (!menu) return
    const close = (e: PointerEvent) => { if (e.target instanceof Node && !selectors.current?.contains(e.target)) setMenu(null) }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        selectors.current?.querySelector<HTMLButtonElement>('[aria-expanded="true"]')?.focus()
        setMenu(null)
      }
    }
    document.addEventListener('pointerdown', close); document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', escape) }
  }, [menu])
  function update(id: number, turnId: number, changes: Partial<Turn>) {
    setConversations(items => items.map(item => item.id !== id ? item : { ...item, turns: item.turns.map(t => t.id === turnId ? { ...t, ...changes } : t) }))
  }
  function generate(id: number, turnId: number, continuing = false) {
    clearTimeout(timers.current.get(turnId))
    const failure = provider.name === 'Cloudflare' ? 'This provider is temporarily rate-limited.' : provider.name === 'Inferbase' ? 'This provider’s demo quota is exhausted.' : provider.name === 'SambaNova' ? 'This provider’s connection has not been verified.' : provider.name === 'OVHcloud' ? 'This provider is not configured for this prototype.' : scenario === 'failure' && !continuing ? 'The response was interrupted by a simulated connection failure.' : ''
    update(id, turnId, { status: 'generating', error: undefined, provider: provider.name })
    timers.current.set(turnId, setTimeout(() => {
      update(id, turnId, failure ? { status: continuing ? 'incomplete' : 'failed', error: failure } : { status: !continuing && scenario === 'incomplete' ? 'incomplete' : 'done', continued: continuing })
      if (scenario === 'failure' && provider.name === 'Groq' && !continuing) setScenario('standard')
      timers.current.delete(turnId)
    }, 1250))
  }
  function send(question = draft, topicOverride?: EditorialTopic, branch?: { name: string; from: number }) {
    const clean = question.trim()
    if (!clean || (generating && !branch)) return
    const id = !branch && current ? current.id : sequence.current++
    const topic = topicOverride ?? identify(clean, latest?.topic)
    const turn: Turn = { id: sequence.current++, question: clean, topic, provider: provider.name, status: 'generating', followup: !topicOverride && topic === latest?.topic && /^(tell me more|continue|elaborate|more detail)[.!]?$/i.test(clean) && !!replies[topic].more }
    setConversations(items => current && !branch ? items.map(item => item.id === id ? { ...item, turns: [...item.turns, turn] } : item) : [{ id, title: branch?.name ?? clean, turns: [turn], parent: branch && current ? { id: current.id, turn: branch.from } : undefined }, ...items])
    setActive(id)
    setDraft('')
    generate(id, turn.id)
    requestAnimationFrame(() => { if (current && !branch) document.getElementById(`turn-${turn.id}`)?.scrollIntoView({block:'start'}); else feed.current?.scrollTo(0, 0); input.current?.focus({preventScroll:true}) })
  }
  function openConversation(id: number | null, turn?: number) {
    setActive(id); setDraft(''); setDrawer(false); setMenu(null)
    requestAnimationFrame(() => {
      if (turn !== undefined) { revisit(turn); return }
      feed.current?.scrollTo(0, 0)
      if (id === null) document.getElementById('welcome-title')?.focus({preventScroll:true})
      else document.getElementById('conversation-title')?.focus({preventScroll:true})
    })
  }
  function revisit(id: number) {
    const target = document.getElementById(`turn-${id}`)
    target?.scrollIntoView({block:'start'})
    target?.focus({preventScroll:true})
  }
  function clearHistory() {
    timers.current.forEach(clearTimeout); timers.current.clear()
    setConversations([]); setSearch(''); setClearConfirm(false); setSettings(false); openConversation(null)
  }
  function stop() {
    if (!current) return
    current.turns.filter(turn => turn.status === 'generating').forEach(turn => {
      clearTimeout(timers.current.get(turn.id)); timers.current.delete(turn.id)
      update(current.id, turn.id, { status: 'incomplete' })
    })
  }
  async function copy(turn: Turn, reply: EditorialReply) {
    const text = [!turn.followup && reply.title, turn.followup && turn.status === 'done' ? reply.more : reply.intro, ...(turn.status === 'done' && !turn.followup ? (reply.body ?? []).flatMap(p => [p.heading, p.text, p.cite === undefined ? undefined : editorialSources[p.cite].url]) : []), turn.continued && reply.more].filter(Boolean).join('\n\n')
    try { await navigator.clipboard.writeText(text); setCopied(turn.id); setCopyError(false) }
    catch { setCopied(null); setCopyError(true) }
  }
  function saveIllustration() {
    const svg = originalArt.current?.querySelector('svg')?.cloneNode(true)
    if (!(svg instanceof SVGElement) || viewing === null) return
    const dimensions = svg.getAttribute('viewBox')?.split(' ').map(Number)
    svg.removeAttribute('class')
    svg.setAttribute('width', String(dimensions?.[2] ?? 400))
    svg.setAttribute('height', String(dimensions?.[3] ?? 400))
    const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml' }))
    const link = document.createElement('a')
    link.href = url; link.download = `${viewing}.svg`; link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  function citation(index: number | undefined) {
    return index === undefined ? null : <button onClick={() => setSource(index)} className="relative ml-1 inline-flex rounded-sm bg-[#2b1f24] px-1.5 align-[.13em] text-sm leading-6 font-medium text-[#ffa0a8] before:absolute before:inset-y-[-10px] before:inset-x-[-9px] hover:bg-[#43282f]" aria-label={`Read source: ${editorialSources[index].title}`}>{index + 1}</button>
  }
  function branch(point: typeof trail[number], turn: Turn) {
    send(point.question, point.topic, { name: point.name, from: turn.id })
  }

  const sidebar = <>
    <div className="flex h-[72px] shrink-0 items-center justify-between gap-2 border-b border-line px-5">
      <button onClick={() => openConversation(null)} className="inline-flex min-h-11 items-center" aria-label="HERBIE home"><Wordmark/></button>
      <button onClick={() => drawer ? setDrawer(false) : (setCollapsed(true), requestAnimationFrame(() => navigation.current?.focus()))} className={iconButton} aria-label={drawer ? 'Close navigation' : 'Collapse sidebar'}><Icon name={drawer ? 'close' : 'panel'}/></button>
    </div>
    <div className="flex min-h-0 flex-1 flex-col px-4 pt-6">
      <button onClick={() => openConversation(null)} className="flex min-h-11 items-center gap-2.5 rounded-md border border-[#6a343b] bg-[#271b20] px-3.5 text-left text-sm font-semibold text-paper hover:bg-[#382127]"><span className="text-signal"><Icon name="plus"/></span> New conversation</button>
      <label className="mt-3 flex min-h-11 items-center gap-2.5 rounded-md border border-line px-3 text-muted focus-within:border-muted"><Icon name="search" size={17}/><input className="w-full min-w-0 bg-transparent text-sm text-paper outline-none! placeholder:text-muted" placeholder="Search conversations" value={search} onChange={e => setSearch(e.target.value)}/><span className="sr-only">Search conversations</span></label>
      <div className="mt-8 px-2"><h2 className="text-sm font-medium text-muted">Conversations</h2></div>
      <div className="mt-3 min-h-0 flex-1 space-y-1 overflow-y-auto pb-4">
        {history.map(item => <button key={item.id} onClick={() => openConversation(item.id)} title={item.title} aria-current={active === item.id ? 'page' : undefined} className={`flex min-h-11 w-full items-center gap-2.5 border-l px-2.5 text-left text-sm hover:bg-white/[.055] hover:text-paper ${active === item.id ? 'border-signal bg-white/[.07] text-paper' : 'border-transparent text-muted'}`}><Icon name="chat" size={16}/><span className="truncate">{item.title}</span></button>)}
        {!history.length && <p className="px-2 text-sm leading-relaxed text-muted">{search.trim() ? 'No conversations match your search.' : 'No conversations yet. Start with a question.'}</p>}
      </div>
    </div>
    <div className="shrink-0 px-4 pb-5">
      <button onClick={() => { setDrawer(false); setClearConfirm(false); setSettings(true) }} className="flex min-h-11 w-full items-center gap-3 border-t border-line px-2 pt-2 text-left text-sm text-muted hover:text-paper"><Icon name="settings"/> Settings</button>
    </div>
  </>

  function composer() {
    return <form onSubmit={(e: FormEvent) => { e.preventDefault(); send() }}>
      <div className="flex min-h-[76px] items-end gap-2 rounded-[9px] border border-[#3b353c] bg-surface p-3 pl-4 transition-colors focus-within:border-[#9c555f] sm:pl-5">
        <textarea ref={input} value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }} rows={1} aria-label="Message HERBIE" placeholder="Where should we explore next?" className="max-h-[min(9rem,27dvh)] min-h-12 min-w-0 flex-1 resize-none overflow-y-auto bg-transparent py-3 text-base leading-6 text-paper outline-none! placeholder:text-muted [field-sizing:content]"/>
        {generating ? <button type="button" onClick={stop} className="grid size-11 shrink-0 place-items-center rounded-[4px] bg-brand text-white" aria-label="Stop generation"><Icon name="stop"/></button> : <button type="submit" disabled={!draft.trim()} className="grid size-11 shrink-0 place-items-center rounded-[4px] bg-brand text-white enabled:hover:bg-[#d12336] disabled:bg-[#76242e] disabled:text-[#f3c6c9]" aria-label="Send message"><Icon name="up" size={20}/></button>}
      </div>
      <div className="mt-2.5 flex justify-center text-center text-sm text-muted">Prototype · Responses use curated examples</div>
    </form>
  }

  return <div className="flex h-[100dvh] min-h-0 overflow-hidden bg-canvas">
    <aside aria-label="Conversation navigation" className={`${collapsed ? 'hidden' : 'hidden lg:flex'} w-[236px] shrink-0 flex-col border-r border-line bg-rail xl:w-[248px]`}>{sidebar}</aside>
    <main className="flex min-w-0 flex-1 flex-col">
      <header className="relative z-10 flex min-h-[72px] shrink-0 items-center justify-between gap-2 border-b border-line bg-canvas px-3 sm:px-7">
        <div className="flex min-w-0 items-center gap-1.5 sm:gap-3">
          <button ref={navigation} aria-label="Open conversation navigation" aria-expanded={drawer || undefined} className={`${iconButton} ${collapsed ? '' : 'lg:hidden'}`} onClick={() => { if (window.matchMedia('(min-width: 1024px)').matches) setCollapsed(false); else setDrawer(true) }}><Icon name="panel"/></button>
          {current ? <h1 id="conversation-title" tabIndex={-1} title={current.title} className="truncate text-sm font-semibold sm:text-base">{current.title}</h1> : <span className="truncate text-sm font-semibold">Marvel Intelligence</span>}
        </div>
        <div ref={selectors} className="ml-auto flex items-center gap-1.5 sm:gap-3">
          {explorationTurn && <button title="Open exploration trail" aria-label="Open exploration trail" onClick={() => { const details = document.getElementById(`trail-${explorationTurn.id}`); if (details instanceof HTMLDetailsElement) { details.open = true; details.scrollIntoView({block:'start'}); details.querySelector('summary')?.focus({preventScroll:true}) } }} className={`${iconButton} px-1 text-sm sm:px-2`}><Icon name="orbit" size={17}/><span className="hidden sm:inline">Exploration trail</span></button>}
          <div className="relative">
            <button aria-label={`Inference provider: ${provider.name}, ${provider.state}`} aria-expanded={menu === 'provider'} onClick={() => setMenu(menu === 'provider' ? null : 'provider')} className="flex min-h-11 items-center gap-2 rounded-[4px] border border-line bg-rail px-2 text-sm text-paper hover:border-muted sm:px-3"><span className={`size-2 shrink-0 rounded-full ${provider.color}`}/>{provider.name}<span className="text-muted"><Icon name="down" size={14}/></span></button>
            {menu === 'provider' && <div className="absolute top-full right-0 mt-2 w-[min(326px,calc(100vw-2rem))] rounded-md border border-line bg-rail p-2 shadow-2xl"><div className="px-2 py-2"><div className="text-sm font-semibold">Provider</div><p className="mt-1 text-sm text-muted">Simulated availability</p></div>{providers.map(option => <button key={option.name} aria-pressed={provider.name === option.name} onClick={() => { setProvider(option); selectors.current?.querySelector<HTMLButtonElement>('[aria-expanded="true"]')?.focus(); setMenu(null) }} className="flex min-h-14 w-full items-center gap-2 rounded-sm px-2 text-left text-sm hover:bg-white/[.07]"><span className={`size-2 shrink-0 rounded-full ${option.color}`}/><span className="flex flex-1 flex-col"><strong className="font-semibold">{option.name}</strong><span className="text-muted">{option.model}</span></span><span className="text-right text-muted">{option.state}</span>{provider.name === option.name && <Icon name="check" size={15}/>}</button>)}</div>}
          </div>
        </div>
      </header>

      {current ? <>
        <div ref={feed} className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[892px] px-5 pt-7 pb-10 sm:px-9 sm:pt-8">
            {current.parent && <button onClick={() => openConversation(current.parent!.id, current.parent!.turn)} className={`${iconButton} mb-3 px-2 text-sm`}><span className="rotate-180"><Icon name="arrow" size={16}/></span> Back to original conversation</button>}
            {current.turns.map(turn => {
              const reply = replies[turn.topic]
              const full = turn.status === 'done' && !turn.followup
              const portrait = full ? reply.portrait : undefined
              return <section id={`turn-${turn.id}`} tabIndex={-1} key={turn.id} aria-label="Conversation turn" className="mb-14 scroll-mt-5 border-b border-line pb-8 outline-none">
                <div className="ml-auto mb-8 w-fit max-w-[94%] rounded-[10px] rounded-br-[3px] border border-[#40353d] bg-[#231f24] px-4 py-3.5 sm:max-w-[82%] sm:px-5"><p className="text-[15px] leading-relaxed wrap-break-word whitespace-pre-wrap sm:text-base"><span className="sr-only">You: </span>{turn.question}</p></div>
                <div className="flex items-center gap-2.5"><RobotMark/><span className="text-sm font-semibold tracking-[.09em]">HERBIE</span></div>
                {turn.status === 'generating' ? <div role="status" className="mt-6 flex h-8 items-center pl-1"><span className="size-3 animate-[signal_1.55s_ease-in-out_infinite] rounded-full bg-signal motion-reduce:animate-none"/><span className="sr-only">HERBIE is preparing a response.</span></div> : turn.status === 'failed' ? <div role="status" className="mt-4 border-l-2 border-signal bg-surface px-4 py-3"><p className="text-sm leading-relaxed">{turn.error}</p><div className="mt-1 flex flex-wrap gap-2"><button className={`${iconButton} px-2 text-sm`} onClick={() => generate(current.id, turn.id)}><Icon name="refresh" size={16}/>Retry</button><button className={`${iconButton} px-2 text-sm`} onClick={() => { selectors.current?.querySelector<HTMLButtonElement>('button[aria-expanded]')?.focus(); setMenu('provider') }}><Icon name="chip" size={16}/>Switch provider</button></div></div> : <article className="mt-5 animate-[arrive_.24s_ease-out] space-y-5 text-base leading-[1.85] text-[#dbd5d6] sm:text-[17px]">
                  <div className={portrait ? 'grid items-start gap-5 sm:grid-cols-[minmax(0,1fr)_minmax(174px,30%)] sm:gap-8' : ''}>
                    <div>
                      {reply.title && !turn.followup && <h2 className={`mb-3 max-w-[14ch] font-display leading-[.99] font-medium tracking-[-.037em] text-paper ${turn.topic === 'doom' ? 'text-[46px] sm:text-[62px]' : 'max-w-[22ch] text-[38px] sm:text-[50px]'}`}>{reply.title}</h2>}
                      <p className={portrait ? 'mt-3 sm:mt-4' : ''}>{turn.followup && turn.status === 'done' ? reply.more : reply.intro} {full && citation(reply.cite)}</p>
                    </div>
                    {portrait && <div className="w-full max-w-[286px] sm:pt-1.5"><Figure art={portrait} onView={setViewing}/></div>}
                  </div>
                  {full && reply.body?.map((paragraph, index) => paragraph.quote ? <blockquote key={index} className="my-7 border-l-2 border-signal pl-5 font-display text-[27px] leading-tight font-medium text-paper sm:text-[31px]">{paragraph.text}</blockquote> : <div key={index}>
                    {paragraph.heading && <h3 className="mt-6 mb-2 font-display text-[30px] leading-tight font-medium tracking-[-.025em] text-paper sm:text-[35px]">{paragraph.heading}</h3>}
                    {paragraph.art && <div className={`mb-4 grid gap-3 ${paragraph.art.length === 3 ? 'grid-cols-2 sm:grid-cols-3' : paragraph.art.length > 1 ? 'grid-cols-2' : ''}`}>{paragraph.art.map(art => <Figure key={art} art={art} onView={setViewing} shape={paragraph.panel ? 'wide' : 'pair'}/>)}</div>}
                    <p>{paragraph.text} {citation(paragraph.cite)}</p>
                  </div>)}
                  {full && reply.dossier && <details className="group rounded-md border border-line bg-rail">
                    <summary className="flex min-h-12 list-none items-center gap-3 px-4 text-sm font-semibold [&::-webkit-details-marker]:hidden"><span className="text-signal"><Icon name="doom"/></span> Doctor Doom dossier <span className="ml-auto text-muted transition-transform group-open:rotate-180"><Icon name="down" size={16}/></span></summary>
                    <div className="grid gap-5 border-t border-line p-4 sm:grid-cols-[116px_minmax(0,1fr)]"><div className="w-[116px]"><Figure art="doom" onView={setViewing}/></div><div><h3 className="font-display text-3xl leading-tight text-paper">Victor von Doom</h3><p className="mb-2 text-sm text-muted">Marvel Comics · Earth-616</p><p className="text-sm leading-relaxed">Scientist, sorcerer and ruler of Latveria. Doom sees absolute control as a form of responsibility.</p><h4 className="mt-4 text-sm font-semibold">Related characters</h4><div className="mt-1 flex flex-wrap gap-x-3">
                      {[{ name: 'Reed Richards', art: 'reed', topic: 'reed-profile', question: trail[1].question }, { name: 'Silver Surfer', art: 'surfer', topic: 'surfer', question: featured[1].prompt }].map(item => <button key={item.name} onClick={() => branch({ ...item, topic: item.topic as EditorialTopic }, turn)} className="inline-flex min-h-11 items-center gap-2 text-sm text-signal hover:text-paper"><span className="relative size-8 overflow-hidden rounded-sm"><Illustration art={item.art as Art}/></span>{item.name}<Icon name="diagonal" size={13}/></button>)}
                    </div></div></div>
                  </details>}
                  {full && reply.trail && <Exploration id={`trail-${turn.id}`} onBranch={point => branch(point, turn)} onRevisit={revisit} hasPoint={point => current.turns.find(candidate => candidate.topic === point.topic || (current.id === 1 && candidate.id === point.seed))?.id}/>}
                  {turn.status === 'done' && turn.continued && !turn.followup && <p><strong className="text-paper">Further reading.</strong> {reply.more}</p>}
                  {turn.status === 'incomplete' && <div className="border-l-2 border-signal pl-3 text-sm text-muted"><p>{turn.error ?? 'This response is incomplete.'}</p><button className={`${iconButton} px-2 text-sm`} onClick={() => generate(current.id, turn.id, true)}><Icon name="arrow" size={16}/>Continue response</button></div>}
                  <div className="flex flex-wrap items-center gap-1 pt-1">
                    <button onClick={() => copy(turn, reply)} className={iconButton} aria-label={copied === turn.id ? 'Copied' : 'Copy response'} title={copied === turn.id ? 'Copied' : 'Copy response'}><Icon name={copied === turn.id ? 'check' : 'copy'} size={17}/></button>
                    <button onClick={() => generate(current.id, turn.id)} className={iconButton} aria-label="Regenerate response" title="Regenerate response"><Icon name="refresh" size={17}/></button>
                    {latest?.id === turn.id && full && reply.more && !turn.continued && <button onClick={() => { if (!draft.trim()) setDraft('Tell me more.'); input.current?.focus() }} className={`${iconButton} px-2 text-sm`}><Icon name="arrow" size={16}/>Ask a follow-up</button>}
                    <span role="status" className="text-sm text-muted">{copied === turn.id ? 'Copied' : ''}</span>
                  </div>
                </article>}
              </section>
            })}
            {copyError && <p role="status" className="text-sm text-muted">Clipboard unavailable. Select the response text to copy it manually.</p>}
          </div>
        </div>
        <div className="shrink-0 border-t border-line bg-canvas px-4 pt-3 pb-[max(14px,env(safe-area-inset-bottom))] sm:px-8"><div className="mx-auto max-w-[820px]">{composer()}</div></div>
      </> : <div ref={feed} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[1160px] px-4 pt-6 pb-6 sm:px-8 md:pt-9 xl:px-[46px]">
          <section className="relative isolate overflow-hidden rounded-md border border-[#58303a] bg-[#221218]">
            <div key={spotlight.art} className="absolute inset-0 animate-[arrive_.55s_ease-out]">{spotlight.art === 'doom' ? <DoomArt/> : <div className="absolute inset-y-0 right-0 w-[76%] sm:w-[57%]"><Illustration art={spotlight.art}/></div>}</div>
            <div className="absolute inset-0 bg-gradient-to-r from-[#170e12] via-[#170e12]/75 to-transparent" aria-hidden="true"/>
            <div className="relative flex min-h-[310px] flex-col items-start justify-center px-5 py-10 sm:min-h-[354px] sm:px-9 lg:px-11">
              <Wordmark hero/>
              <h1 id="welcome-title" tabIndex={-1} className="mt-5 max-w-lg font-display text-[52px] leading-[.87] font-medium tracking-[-.035em] text-paper sm:text-[72px]">Every universe<br/>has a story.</h1>
              <p className="mt-5 max-w-[310px] text-sm leading-relaxed text-[#e4d5d7] sm:max-w-full sm:text-base">Explore the characters, worlds and stories that define Marvel.</p>
            </div>
          </section>
          <div className="mt-5 sm:mt-6">{composer()}</div>
          <section className="mt-6 border-t border-line pt-4" aria-labelledby="feature-heading">
            <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-4"><h2 id="feature-heading" className="font-display text-3xl text-paper">In the spotlight</h2><button onClick={() => setRotationPaused(value => !value)} className="min-h-11 text-sm text-muted hover:text-paper motion-reduce:hidden" aria-pressed={rotationPaused}>{rotationPaused ? 'Resume rotation' : 'Pause rotation'}</button></div>
            <div className="flex flex-wrap gap-2 pb-3">{featured.map((item, index) => <button key={item.art} onClick={() => { setFeature(index); setRotationPaused(true) }} aria-pressed={feature === index} className={`min-h-11 rounded-md border px-3 text-sm ${feature === index ? 'border-[#9d505a] bg-[#2c1c22] text-paper' : 'border-line text-muted hover:text-paper'}`}>{item.name}</button>)}</div>
            <button onClick={() => send(spotlight.prompt, spotlight.topic)} className="flex min-h-11 items-center gap-2 text-left text-sm font-medium text-signal hover:text-paper">{spotlight.prompt}<Icon name="arrow" size={16}/></button>
            {conversations.some(item => item.id === 1) && <button onClick={() => openConversation(1)} className="min-h-11 text-sm text-muted hover:text-paper">Read the Doctor Doom conversation</button>}
          </section>
        </div>
      </div>}
    </main>

    {drawer && <dialog aria-label="Conversation navigation" ref={el => { if (el && !el.open) el.showModal() }} onClose={() => setDrawer(false)} onClick={e => { if (e.target === e.currentTarget && e.clientX > e.currentTarget.getBoundingClientRect().right) setDrawer(false) }} className="fixed inset-y-0 right-auto left-0 m-0 h-[100dvh] max-h-none w-[min(320px,90vw)] max-w-none bg-rail text-paper backdrop:bg-black/70"><div className="flex h-full flex-col">{sidebar}</div></dialog>}
    {source !== null && <Dialog title="Source details" side onClose={() => setSource(null)}><h3 className="font-display text-[39px] leading-none font-medium">{editorialSources[source].title}</h3><p className="mt-3 text-sm text-muted">{editorialSources[source].info}</p><div className="mt-7 border-t border-line pt-5"><div className="text-sm font-semibold text-muted">Relevant passage · Paraphrase</div><p className="mt-2 leading-relaxed">{editorialSources[source].excerpt}</p></div><a href={editorialSources[source].url} target="_blank" rel="noreferrer" className="mt-4 inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-signal underline underline-offset-4">Open original source <Icon name="diagonal" size={16}/></a>{editorialSources[source].art && <div className="mt-5 max-w-[255px] border-t border-line pt-5"><Figure art={editorialSources[source].art} onView={setViewing}/><p className="mt-2 text-sm leading-relaxed text-muted">This illustration was made for the prototype and does not appear in the cited publication.</p></div>}</Dialog>}
    {viewing && <Dialog title={images[viewing].title} wide onClose={() => setViewing(null)}>
      <div ref={originalArt} className={`relative mx-auto overflow-hidden rounded-md border border-line bg-surface ${viewing === 'latveria' ? 'aspect-[1.6] w-full' : 'aspect-square w-full max-w-[min(460px,54dvh)]'}`} role="img" aria-label={images[viewing].title}><Illustration art={viewing}/></div>
      <p className="mt-3 text-sm text-muted">{images[viewing].caption}</p>
      <div className="mt-2 flex flex-wrap gap-x-5"><button onClick={saveIllustration} className="min-h-11 text-sm text-signal underline underline-offset-4">Download original illustration</button>{images[viewing].source !== undefined && <a href={editorialSources[images[viewing].source].url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-2 text-sm text-muted hover:text-paper">View the Marvel source <Icon name="diagonal" size={14}/></a>}</div>
    </Dialog>}
    {settings && <Dialog title="Settings" onClose={() => setSettings(false)}>
      <div className="text-sm font-semibold text-signal">Prototype</div><p className="mt-2 text-sm leading-relaxed text-muted">Responses and provider availability are simulated. Conversations are kept in this session and reset on reload.</p>
      <label className="mt-6 block text-sm font-semibold">Generation scenario<select value={scenario} onChange={e => setScenario(e.target.value)} className="mt-2 min-h-11 w-full rounded-[4px] border border-line bg-canvas px-3 text-sm"><option value="standard">Standard response</option><option value="failure">Recoverable failure (next Groq request)</option><option value="incomplete">Incomplete response</option></select></label>
      <div className="mt-6 border-t border-line pt-5"><div className="text-sm font-semibold text-muted">Selected provider</div><p className="mt-2 text-sm">{provider.name} · {provider.model}</p><p className="mt-1 text-sm text-muted">{provider.state}</p></div>
      <div className="mt-6 border-t border-line pt-4">{clearConfirm ? <><p className="mb-2 text-sm">Remove all conversations from this session?</p><div className="flex gap-2"><button className="min-h-11 rounded-sm bg-brand px-3 text-sm text-white" onClick={clearHistory}>Clear history</button><button className={`${iconButton} px-3 text-sm`} onClick={() => setClearConfirm(false)}>Cancel</button></div></> : <button className="min-h-11 text-sm text-signal hover:underline" onClick={() => setClearConfirm(true)}>Clear conversation history</button>}</div>
    </Dialog>}
  </div>
}
