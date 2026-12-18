import Glyph from './Glyph'

export function Heading({ section, title, copy, children }) {
  return <header className="page-heading"><div><div className="eyebrow">{section}</div><h1>{title}</h1>{copy && <p>{copy}</p>}</div>
    {children && <div className="heading-actions">{children}</div>}</header>
}
export function Badge({ children, tone = 'neutral' }) {
  return <span className={`badge tone-${tone.toLowerCase()}`}><span aria-hidden="true" />{children}</span>
}
export function risk(segments) {
  const labels = segments?.flatMap(s => s.intervals.length ? s.intervals.map(x => x.risk) : ['Unknown']) || []
  for (const value of ['Severe', 'High', 'Moderate', 'Unknown', 'Low']) if (labels.includes(value)) return value
  return 'Unknown'
}
export function Panel({ title, subtitle, action, children, className = '' }) {
  return <section className={`panel ${className}`}>
    {(title || action) && <div className="panel-heading"><div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>{action}</div>}
    {children}
  </section>
}
export function Metric({ title, value, hint, icon, tone = 'cyan' }) {
  return <div className="metric"><div className="metric-top"><span>{title}</span><span className={`metric-icon ${tone}`}><Glyph name={icon} size={17}/></span></div>
    <strong>{value}</strong><small>{hint}</small></div>
}
export function Load({ resource, children, label = 'data' }) {
  if (resource.loading) return <div className="resource-state" role="status"><span className="spinner"/>Loading {label}…</div>
  if (resource.error) return <div className="resource-state" role="alert"><Glyph name="alert"/><span>{resource.error.message}</span><button className="button" onClick={resource.retry}>Retry</button></div>
  if (!resource.data) return <div className="resource-state">No {label} available</div>
  return children(resource.data)
}
export function Empty({ children }) { return <div className="resource-state empty">{children}</div> }
export function Feedback({ error, children }) {
  if (!error && !children) return null
  const detail = error?.payload?.error?.issues?.map(i => `${i.field || 'Request'}: ${i.message}`).join('. ')
  return <div className={`feedback ${error ? 'danger' : ''}`} role={error ? 'alert' : 'status'}><Glyph name={error ? 'alert' : 'shield'}/>
    <span>{error?.message || children}{detail && ` · ${detail}`}</span></div>
}
export function KeyValue({ label, children }) { return <div className="key-value"><dt>{label}</dt><dd>{children}</dd></div> }
export function Table({ headers, children }) {
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Data table">
    <table><thead><tr>{headers.map(x => <th key={x} scope="col">{x}</th>)}</tr></thead><tbody>{children}</tbody></table>
  </div>
}
