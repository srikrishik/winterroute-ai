import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import useResource from './hooks/useResource'
import Glyph from './components/Glyph'
import Overview from './pages/Overview'
import { pathWith, ist } from './services/api'

const History = lazy(() => import('./pages/Intelligence').then(m => ({ default: m.History })))
const Routes = lazy(() => import('./pages/Intelligence').then(m => ({ default: m.Routes })))
const Management = lazy(() => import('./pages/Management'))
const Planning = lazy(() => import('./pages/Planning').then(m => ({ default: m.Planning })))
const Replanning = lazy(() => import('./pages/Planning').then(m => ({ default: m.Replanning })))
const Analytics = lazy(() => import('./pages/Planning').then(m => ({ default: m.Analytics })))
const Help = lazy(() => import('./pages/Help'))
const StatusPage = lazy(() => import('./pages/StatusPage'))
const loadingPage = <div role="status" className="resource-state"><span className="spinner"/>Loading workspace…</div>

const GROUPS = [
  ['WORKSPACE', [
    ['overview', 'Overview', 'dashboard'], ['routes', 'Route intelligence', 'route'], ['history', 'Historical weather', 'history'],
  ]],
  ['OPERATIONS', [
    ['shipments', 'Shipments', 'package'], ['fleet', 'Fleet', 'truck'], ['optimization', 'Optimization', 'spark'],
    ['replanning', 'Replanning', 'refresh'],
  ]],
  ['DECISION SUPPORT', [
    ['scenarios', 'Scenarios', 'cloud'], ['analytics', 'Analytics', 'chart'], ['help', 'Help & data guide', 'help'],
  ]],
]
const NAV = GROUPS.flatMap(([, rows]) => rows)
const PAGES = [...NAV.map(([id]) => id), 'status']
function selected() {
  const hash = window.location.hash.slice(1)
  return PAGES.includes(hash) ? hash : 'overview'
}
function getSession() {
  const candidate = new URLSearchParams(window.location.search).get('session') || localStorage.getItem('winterroute-session')
  const valid = candidate && /^[A-Za-z0-9][A-Za-z0-9-]{0,63}$/.test(candidate)
  const id = valid ? candidate : `dispatch-${crypto.randomUUID().slice(0, 8)}`
  if (!new URLSearchParams(window.location.search).has('session')) localStorage.setItem('winterroute-session', id)
  return id
}

export default function App() {
  const [page, setPage] = useState(selected)
  const [session] = useState(getSession)
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [recovery, setRecovery] = useState(0)
  const [lastRun, setRun] = useState(null)
  const [today, setToday] = useState(() => new Date(Date.now() + 15 * 60000).toISOString())
  const main = useRef(null)
  const menu = useRef(null)
  const health = useResource(page !== 'status' && '/health', recovery)
  const ready = Boolean(health.data)
  const corridor = useResource(ready && '/data/corridor', recovery)
  const routes = useResource(ready && '/data/routes', recovery)
  const logistics = useResource(ready && pathWith('/data/logistics', { planning_session: session }), recovery)
  const approved = useResource(ready && `/intelligence/plans/${session}`, recovery)
  useEffect(() => {
    function change() {
      setPage(selected()); setMobileOpen(false); window.scrollTo(0, 0)
      window.requestAnimationFrame(() => main.current?.focus({ preventScroll: true }))
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    if (!mobileOpen) return
    function close(e) { if (e.key === 'Escape') { setMobileOpen(false); menu.current?.focus() } }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [mobileOpen])
  const refresh = () => {
    setRecovery(n => n + 1)
    setToday(new Date(Date.now() + 15 * 60000).toISOString())
  }
  const warming = resource => health.loading ? { ...resource, loading: true } : resource
  const shared = { session, health, corridor: warming(corridor), routes: warming(routes), logistics: warming(logistics),
    approved: warming(approved), recovery, refresh, today, lastRun, recordRun: setRun }
  const route = corridor.data?.data?.name
  const title = NAV.find(([id]) => page === id)?.[1] || 'Diagnostics'
  if (page === 'status') return <><a href="#overview" className="status-back button">← Return to operations</a><Suspense fallback={loadingPage}><StatusPage/></Suspense></>
  return <div className={`shell ${collapsed ? 'collapsed' : ''} ${mobileOpen ? 'mobile-open' : ''}`}>
    <a href="#main" className="skip-link" onClick={e => { e.preventDefault(); main.current?.focus() }}>Skip to content</a>
    {mobileOpen && <button className="sidebar-shade" aria-label="Close navigation" onClick={() => { setMobileOpen(false); menu.current?.focus() }}/>}
    <aside className="sidebar" id="app-navigation">
      <div className="brand-row"><a className="brand" href="#overview" aria-label="WinterRoute AI overview">
        <img src="/mark.svg" alt="" width="35" height="35"/>
        <div className="nav-text"><strong>WinterRoute <em>AI</em></strong><small>LOGISTICS CONTROL</small></div></a>
        <button className="icon-button desktop-collapse" type="button" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}><Glyph name="collapse" size={17}/></button>
        <button className="icon-button mobile-toggle" aria-label="Close navigation" onClick={() => { setMobileOpen(false); menu.current?.focus() }}><Glyph name="close"/></button>
      </div>
      <nav aria-label="Main navigation">
        {GROUPS.map(([label, items]) => <div className="nav-group" key={label}><div className="nav-group-label">{label}</div>
          {items.map(([id, text, icon]) => <a key={id} href={`#${id}`} title={text} aria-label={text} aria-current={page === id ? 'page' : undefined}
            onClick={() => setMobileOpen(false)}><Glyph name={icon}/><span className="nav-text">{text}</span></a>)}
        </div>)}
      </nav>
      <div className="sidebar-bottom">
        <span className="sidebar-avatar"><Glyph name="pin" size={18}/></span>
        <div className="nav-text"><strong>{route || 'Local workspace'}</strong><small>DEMONSTRATION CORRIDOR</small></div>
      </div>
    </aside>
    <div className="shell-body">
      <header className="topbar">
        <div className="breadcrumb"><button ref={menu} className="icon-button mobile-toggle" aria-label="Open navigation" aria-expanded={mobileOpen}
          aria-controls="app-navigation" onClick={() => setMobileOpen(!mobileOpen)}><Glyph name="menu"/></button>
          <span>Control center</span><Glyph size={14} name="chevron"/><strong>{title}</strong></div>
        <div className="topbar-tools">
          <span className="stamp" title={`Session ${session}`}><Glyph name="clock" size={14}/>{health.data?.checked_at ? ist(health.data.checked_at, true) : 'Local workspace'}</span>
          <a href="#status" className={`api-status ${health.data ? 'online' : health.error ? 'offline' : ''}`}><i/>{health.data ? 'SAM connected' : health.error ? 'API offline' : 'Connecting'}</a>
          <button className="icon-button refresh" type="button" aria-label="Reload workspace" onClick={refresh}><Glyph name="refresh" size={17}/></button>
        </div>
      </header>
      <main id="main" className="workspace" ref={main} tabIndex={-1}>
        {health.error && <div className="banner error-banner" role="alert"><Glyph name="alert"/><div><strong>Backend unavailable</strong><p>Verify the SAM API is running and reload the workspace.</p></div><button className="button" onClick={refresh}>Retry workspace</button></div>}
        <Suspense fallback={loadingPage}>
        {page === 'overview' && <Overview shared={shared}/>}
        {page === 'routes' && <Routes shared={shared}/>}
        {page === 'history' && <History shared={shared}/>}
        {page === 'shipments' && <Management shared={shared} kind="shipments"/>}
        {page === 'fleet' && <Management shared={shared} kind="vehicles"/>}
        {page === 'optimization' && <Planning shared={shared}/>}
        {page === 'replanning' && <Replanning shared={shared}/>}
        {page === 'scenarios' && <Planning shared={shared} scenarioPage/>}
        {page === 'analytics' && <Analytics shared={shared}/>}
        {page === 'help' && <Help shared={shared}/>}
        </Suspense>
        <footer className="workspace-footer"><span>WinterRoute AI · Local dispatch workspace</span><span>Modeled decisions require operator judgment</span></footer>
      </main>
    </div>
  </div>
}
