import { BarChart3, Bot, ClipboardCheck, FileDown, FlaskConical, LayoutDashboard, Menu, Moon, Network, Search, Sparkles, Sun, Timer, X } from 'lucide-react'
import { createContext, StrictMode, useContext, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import type { Any } from './api'
import { day, setKey, useApi } from './api'
import './index.css'
import { Analysis } from './pages/Analysis'
import { Assistant } from './pages/Assistant'
import { Explorer } from './pages/Explorer'
import { Models } from './pages/Models'
import { Overview } from './pages/Overview'
import { Reports } from './pages/Reports'
import { Reviews } from './pages/Reviews'
import { RootCause } from './pages/RootCause'
import { SlaPage } from './pages/Sla'
import { ErrorBox, Loading } from './ui'

const MetaCtx = createContext<Any>(null)
export const useMeta = () => useContext(MetaCtx)

const NAV = [
  ['/', 'Executive overview', LayoutDashboard], ['/complaints', 'Complaint explorer', Search], ['/analyse', 'AI complaint analysis', Sparkles], ['/root-causes', 'Root cause analytics', Network],
  ['/sla', 'SLA monitoring', Timer], ['/assistant', 'Operations assistant', Bot], ['/reviews', 'Human review', ClipboardCheck], ['/reports', 'Reports', FileDown], ['/models', 'Model evaluation', FlaskConical],
] as const

function Login({ onDone, msg }: { onDone: () => void; msg: string }) {
  const [k, set] = useState('')
  return (
    <form className="mx-auto mt-24 max-w-sm rounded-lg border border-line bg-surface p-6" onSubmit={(e) => { e.preventDefault(); setKey(k.trim()); onDone() }}>
      <h1 className="text-lg font-semibold">Sign in to ComplaintIQ</h1>
      <p className="mb-4 mt-1 text-ink2">{msg}</p>
      <label className="mb-1 block text-[13px] font-medium" htmlFor="key">API key</label>
      <input id="key" type="password" autoComplete="off" className="field mb-3 w-full" value={k} onChange={(e) => set(e.target.value)} />
      <button className="btn btn-primary w-full" disabled={!k.trim()}>Sign in</button>
    </form>
  )
}

function App() {
  const meta = useApi('/meta')
  const [open, setOpen] = useState(false)
  const [dark, setDark] = useState(() => (localStorage.getItem('ciq-theme') ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark')
  const loc = useLocation()
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light'; localStorage.setItem('ciq-theme', dark ? 'dark' : 'light') }, [dark])
  useEffect(() => { setOpen(false); window.scrollTo(0, 0) }, [loc.pathname])
  if (meta.error?.status === 401) return <Login onDone={meta.reload} msg="Enter the API key your administrator gave you." />
  if (meta.error) return <div className="p-8"><ErrorBox error={meta.error} retry={meta.reload} /></div>
  if (!meta.data) return <div className="p-8"><Loading h={300} /></div>
  const m = meta.data
  return (
    <MetaCtx.Provider value={m}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-2">Skip to content</a>
      <div className="flex min-h-screen">
        <aside className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 ${open ? 'visible translate-x-0' : 'invisible -translate-x-full lg:visible'}`} style={{ background: 'var(--side)', color: 'var(--side-ink)' }}>
          <div className="flex items-center gap-2.5 px-4 py-4 text-white"><img src="/favicon.svg" alt="" width={26} height={26} /><span className="text-base font-semibold tracking-tight">ComplaintIQ</span>
            <button className="ml-auto lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X size={18} /></button></div>
          <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-2">
            {NAV.map(([to, label, Icon]) => <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `flex items-center gap-2.5 rounded-md px-2.5 py-2 ${isActive ? 'bg-white/14 font-medium text-white' : 'hover:bg-white/8'}`}><Icon size={16} aria-hidden />{label}</NavLink>)}
          </nav>
          <div className="space-y-1 border-t border-white/12 px-4 py-3 text-xs">
            <p>Role: {m.role}{!m.auth_enabled && ' (demo, sign-in off)'}</p><p>Classifier: {m.classifier.replaceAll('_', ' ')}</p><p>LLM: {m.llm_provider === 'none' ? 'off, rules only' : m.llm_provider}</p>
          </div>
        </aside>
        {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-3 border-b border-line bg-surface px-4 py-2 text-[13px] text-ink2 lg:px-7">
            <button className="lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={18} /></button>
            <BarChart3 size={14} className="hidden shrink-0 sm:block" aria-hidden /><span>Synthetic demo data as of {day(m.as_of)}. AI output is advice; people decide.</span>
            <button className="ml-auto rounded p-1 hover:bg-sunken" aria-label={dark ? 'Use light theme' : 'Use dark theme'} onClick={() => setDark(!dark)}>{dark ? <Sun size={16} /> : <Moon size={16} />}</button>
          </div>
          <main id="main">
            <Routes>
              <Route path="/" element={<Overview />} /><Route path="/complaints" element={<Explorer />} /><Route path="/analyse" element={<Analysis />} /><Route path="/root-causes" element={<RootCause />} />
              <Route path="/sla" element={<SlaPage />} /><Route path="/assistant" element={<Assistant />} /><Route path="/reviews" element={<Reviews />} /><Route path="/reports" element={<Reports />} /><Route path="/models" element={<Models />} />
              <Route path="*" element={<p className="p-10 text-center">Page not found.</p>} />
            </Routes>
          </main>
        </div>
      </div>
    </MetaCtx.Provider>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>)
