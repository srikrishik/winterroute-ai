import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import useResource from '../hooks/useResource'
import { ist, km, minutes, num, percent, request, toInput, toUTC } from '../services/api'
import Glyph from '../components/Glyph'
import { Badge, Empty, Feedback, Heading, KeyValue, Load, Metric, Panel, Table } from '../components/UI'

const HISTORICAL = '2022-12-24T08:30'
const SCENARIOS = [
  ['favorable', 'Favorable weather'], ['deterioration', 'Sudden forecast deterioration'],
  ['primary_route_disruption', 'Primary route disruption'], ['missing_forecasts', 'Missing or expired forecasts'],
  ['insufficient_capacity', 'Insufficient fleet capacity'], ['unavailable_vehicle', 'Unavailable vehicle'], ['missed_targets', 'Missed delivery targets'],
]
const metricLabels = [
  ['on_time', 'On-time shipments', num], ['assigned', 'Assigned shipments', num],
  ['vehicle_travel_s', 'Vehicle travel', minutes], ['vehicle_elapsed_s', 'Elapsed incl. waiting', minutes],
  ['lateness_s', 'Estimated lateness', minutes], ['weighted_lateness_s', 'Priority-weighted lateness', minutes],
  ['utilization', 'Fleet utilization', percent], ['distance_m', 'Vehicle distance', km], ['load_kg', 'Assigned load (kg)', num],
]

function execute(setBusy, setError, fn) {
  setBusy(true); setError(null)
  return fn().catch(setError).finally(() => setBusy(false))
}

function routeLabel(id, listing) {
  const i = listing?.routes?.findIndex(r => r.id === id)
  return i === 0 ? 'Primary' : i > 0 ? `Alternative ${i}` : id
}

export function Recommendations({ explanations }) {
  return <Panel title="Recommendations" subtitle="Rule-based explanations from the calculated plan" action={<Glyph name="spark" size={20}/>}>
    {explanations?.length ? <ul className="recommendations">{explanations.map((line, i) =>
      <li key={`${i}-${line}`}><Glyph name={/requires review|unassigned|misses/.test(line) ? 'alert' : 'chevron'} size={16}/><span>{line}</span></li>)}</ul> :
      <Empty>Generate a plan to see assignment reasons and review requirements.</Empty>}
  </Panel>
}

export function Assignments({ result, listing, locked = [] }) {
  const plan = result?.optimized?.plan
  const summary = result?.optimized?.metrics
  const start = result?.planning_start_utc
  const shipmentList = result?.logistics_input?.shipments || []
  const missing = new Set(summary?.unassigned || [])
  return <Panel title="Trip assignments" subtitle={start ? `Planning start ${ist(start)} · results are modeled` : undefined}
    action={plan && <Badge tone={plan.status === 'OPTIMAL' ? 'low' : 'moderate'}>{plan.status}</Badge>}>
    {plan?.trips?.length ? <Table headers={['Vehicle', 'Route', 'Load', 'Shipments', 'Departure', 'Arrival', 'Travel']}>{plan.trips.map(t =>
      <tr key={t.vehicle_id}><td><strong>{t.vehicle_id}</strong>{t.shipment_ids.some(s => locked.includes(s)) && <div><Badge tone="moderate">Locked</Badge></div>}
        {t.review_required && <small className="table-sub">Review required</small>}</td><td>{routeLabel(t.route_id, listing)}</td><td>{num(t.load_kg)} / {num(t.capacity_kg)} kg</td>
        <td>{t.shipment_ids.join(', ')}</td><td>{ist(t.departure_utc)}</td><td>{ist(t.arrival_utc)}</td><td>{minutes(t.travel_s)}</td></tr>)}</Table> :
      <Empty>No eligible trip assignments. Check the forecast, restrictions, and roster.</Empty>}
    {!!shipmentList.length && <details className="chart-table" open={missing.size > 0}><summary>Shipment deadlines and outcomes</summary>
      <Table headers={['Shipment', 'Priority', 'Soft target', 'Modeled arrival', 'Outcome']}>{shipmentList.map(s => {
        const trip = plan?.trips.find(t => t.shipment_ids.includes(s.id))
        const target = new Date(new Date(start).getTime() + s.delivery_target_min * 60000)
        const deadline = s.delivery_deadline_min ? new Date(new Date(start).getTime() + s.delivery_deadline_min * 60000) : null
        const late = summary?.missed_targets?.find(x => x.id === s.id)
        const missed = summary?.missed_deadlines?.includes(s.id)
        const label = missing.has(s.id) ? 'Unassigned' : missed ? 'Deadline missed' : !trip?.arrival_utc ? 'Unknown' : late ? `Late · ${minutes(late.lateness_s)}` : 'On time'
        return <tr key={s.id}><td>{s.id}</td><td>{s.priority}</td><td>{ist(target)}{deadline && <small className="table-sub">Mandatory by {ist(deadline)}</small>}</td><td>{ist(trip?.arrival_utc)}</td>
          <td><Badge tone={label === 'On time' ? 'low' : late || missed ? 'high' : 'unknown'}>{label}</Badge></td></tr>
      })}</Table>
    </details>}
    {missing.size > 0 && !shipmentList.length && <div className="mini-review">Unassigned: {[...missing].join(', ')}</div>}
  </Panel>
}

export function Comparison({ result }) {
  if (!result?.optimized || !result?.baseline) return <Empty>Run optimization or a scenario to compare modeled outcomes.</Empty>
  const before = result.baseline.metrics, after = result.optimized.metrics
  const prior = result.replanning?.existing_under_new_snapshot
  const deadlines = result.logistics_input?.shipments?.some(shipment => shipment.delivery_deadline_min)
  const missed = metrics => metrics.missed_deadlines?.length || 0
  const labels = ['On time', 'Assigned', 'Unassigned']
  const series = labels.map((label, i) => ({ label, Conventional: [before.on_time, before.assigned, before.unassigned.length][i],
    Optimized: [after.on_time, after.assigned, after.unassigned.length][i] }))
  return <>
    <div className="two-columns comparison-grid">
      <Panel title="Delivery outcomes" subtitle="Actual counts from the modeled comparison">
        <div className="chart" role="img" aria-label="Bar chart comparing conventional and optimized delivery counts">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}><BarChart data={series}>
            <CartesianGrid vertical={false} stroke="#243852"/><XAxis dataKey="label" stroke="#8da2bd"/>
            <YAxis allowDecimals={false} stroke="#8da2bd"/><Tooltip contentStyle={{ background: '#152339', border: '1px solid #34485f' }}/><Legend/>
            <Bar isAnimationActive={false} dataKey="Conventional" fill="#8798bd" radius={[4, 4, 0, 0]}/>
            <Bar isAnimationActive={false} dataKey="Optimized" fill="#51dfe8" radius={[4, 4, 0, 0]}/>
          </BarChart></ResponsiveContainer>
        </div>
      </Panel>
      <Panel title="Performance comparison" subtitle="Absolute changes are optimized minus conventional">
        <Table headers={['Measure', 'Conventional', 'Optimized', 'Change']}>
          {metricLabels.map(([key, label, format]) => {
            const change = result.differences?.[key]?.absolute
            const better = ['on_time', 'assigned', 'utilization', 'load_kg'].includes(key) ? change > 0 : change < 0
            return <tr key={key}><td>{label}</td><td>{format(before[key])}</td><td>{format(after[key])}</td>
              <td className={change ? better ? 'good-change' : 'bad-change' : 'subtle'}>{change == null ? '—' : change === 0 ? 'Unchanged' : (change > 0 ? '+' : '−') + format(Math.abs(change))}</td></tr>
          })}
          <tr><td>Unassigned shipments</td><td>{before.unassigned.length}</td><td>{after.unassigned.length}</td><td>{after.unassigned.length - before.unassigned.length || 'Unchanged'}</td></tr>
          {deadlines && <tr><td>Mandatory deadlines missed</td><td>{missed(before)}</td><td>{missed(after)}</td><td>{missed(after) - missed(before) || 'Unchanged'}</td></tr>}
          {['high_s', 'severe_s', 'unknown_traversal_s', 'unknown_untraversed_baseline_s'].map((key, i) => <tr key={key}>
            <td>{['High exposure', 'Severe exposure', 'Unknown travel', 'Unresolved baseline time'][i]}</td><td>{minutes(before.exposure[key] || 0)}</td>
            <td>{minutes(after.exposure[key] || 0)}</td><td>{(after.exposure[key] || 0) === (before.exposure[key] || 0) ? 'Unchanged' : minutes((after.exposure[key] || 0) - (before.exposure[key] || 0))}</td></tr>)}
        </Table>
        <p className="panel-note">Review assigned counts alongside time and distance. An unassigned shipment contributes no trip time.</p>
      </Panel>
    </div>
    {prior && <Panel title="Existing approved plan under the updated inputs" subtitle={result.replanning.comparison_basis}>
      <div className="mini-review">{result.replanning.tradeoffs}</div>
      <Table headers={['Measure', 'Existing schedule', 'Proposed']}>{metricLabels.map(([key, label, format]) =>
        <tr key={key}><td>{label}</td><td>{format(prior[key])}</td><td>{format(after[key])}</td></tr>)}
        {deadlines && <tr><td>Mandatory deadlines missed</td><td>{missed(prior)}</td><td>{missed(after)}</td></tr>}</Table>
    </Panel>}
  </>
}

export function Planning({ shared, scenarioPage = false }) {
  const [mode, setMode] = useState(scenarioPage ? 'historical' : 'live')
  const [scenario, setScenario] = useState('favorable')
  const [depart, setDepart] = useState(() => scenarioPage ? HISTORICAL : toInput(shared.today))
  const [allowReview, setAllowReview] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const listing = shared.routes.data?.data
  function generate(e) {
    e.preventDefault()
    setResult(null)
    execute(setBusy, setError, async () => {
      const response = await request('/intelligence/simulate', { body: { mode, planning_start: toUTC(depart), planning_session: shared.session,
        allow_review: allowReview, ...(mode === 'hypothetical' ? { scenario } : {}) } })
      setResult(response); shared.recordRun(response)
    })
  }
  return <>
    <Heading section={scenarioPage ? 'INTELLIGENCE' : 'OPERATIONS'} title={scenarioPage ? 'Scenario simulator' : 'Optimization workspace'}
      copy={scenarioPage ? 'Explore historical or hypothetical disruptions in a read-only simulation.' : 'Evaluate eligible departures and optimize assignments with CP-SAT.'}
    ><a href={scenarioPage ? '#history' : '#replanning'} className="button">{scenarioPage ? 'Historical intelligence' : 'Review live plans'} <Glyph name="arrow" size={16}/></a></Heading>
    <Panel title={scenarioPage ? 'Scenario inputs' : 'Planning inputs'} action={<Badge tone={scenarioPage ? 'violet' : 'low'}>{scenarioPage ? 'Simulation only' : 'Live forecast snapshot'}</Badge>}>
      <form className="controls" onSubmit={generate}>
        {scenarioPage && <label>Weather basis<select value={mode} onChange={e => { setMode(e.target.value); setDepart(e.target.value === 'historical' ? HISTORICAL : toInput(shared.today)) }}>
          <option value="historical">Historical replay</option><option value="hypothetical">Hypothetical</option>
        </select></label>}
        {mode === 'hypothetical' && <label>Disruption<select value={scenario} onChange={e => setScenario(e.target.value)}>{SCENARIOS.map(([k, label]) =>
          <option value={k} key={k}>{label}</option>)}</select></label>}
        <label>Planning start (IST)<input type="datetime-local" required value={depart}
          min={mode === 'historical' ? '2022-12-24T05:30' : undefined}
          max={mode === 'historical' ? '2022-12-25T05:29' : undefined} onChange={e => setDepart(e.target.value)}/></label>
        <label className="check"><input type="checkbox" checked={allowReview} onChange={e => setAllowReview(e.target.checked)}/>Include trips requiring review</label>
        <button className="button primary" type="submit" disabled={busy}><Glyph name="spark" size={17}/>{busy ? 'Calculating…' : scenarioPage ? 'Run scenario' : 'Generate plan'}</button>
      </form>
      <p className="panel-note">{mode === 'historical' ? 'December 24, 2022 · NOAA-based road estimates preserve observation gaps.' :
        'Soft targets and available capacity come from the current logistics revision. This run creates no approved plan.'}</p>
    </Panel>
    <Feedback error={error}/>
    {busy && <div className="resource-state" role="status"><span className="spinner"/>Calculating routes, departures, and fleet assignments…</div>}
    {result && <>
      <div className="metric-grid">
        <Metric title="Solver status" value={result.optimized.plan.status} hint="For the enumerated options" icon="spark"/>
        <Metric title="Assigned shipments" value={result.optimized.metrics.assigned} hint={`${result.optimized.metrics.unassigned.length} unassigned`} icon="package" tone="violet"/>
        <Metric title="Modeled on time" value={`${result.optimized.metrics.on_time} / ${result.optimized.metrics.requested}`} hint={`Logistics revision ${result.logistics_revision}`} icon="clock" tone="blue"/>
        <Metric title="Calculation time" value={`${num(result.compute_s, 2)} s`} hint={result.mode === 'live' ? 'Stored live forecast' : result.mode === 'historical' ? 'NOAA modeled replay' : 'Hypothetical'} icon="chart" tone="green"/>
      </div>
      <Assignments result={result} listing={listing}/>
      <Recommendations explanations={result.explanations}/>
      <a href="#analytics" className="button">Open performance comparison <Glyph name="arrow" size={16}/></a>
    </>}
    {!result && !busy && !error && <Recommendations/>}
  </>
}

export function Replanning({ shared }) {
  const [depart, setDepart] = useState(() => toInput(shared.today))
  const [review, setReview] = useState(false)
  const [blocked, setBlocked] = useState('')
  const [ack, setAck] = useState(false)
  const [proposal, setProposal] = useState(null)
  const recentKey = `winterroute-proposal-${shared.session}`
  const [recent, setRecent] = useState(() => sessionStorage.getItem(recentKey))
  const restored = useResource(!proposal && recent && `/intelligence/proposals/${recent}`, shared.recovery)
  const activeProposal = proposal || restored.data
  const [comparison, setComparison] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [note, setNote] = useState('')
  const [lockSid, setLockSid] = useState('')
  const active = shared.approved.data
  const result = active?.approved?.result
  const listing = shared.routes.data?.data
  const locked = active?.locked_shipment_ids || []
  const selected = (result?.optimized?.plan?.trips || []).flatMap(t => t.shipment_ids).filter(id => !locked.includes(id))
  function propose(e) {
    e.preventDefault()
    sessionStorage.removeItem(recentKey); setRecent(null)
    setNote(''); setProposal(null); setComparison(null); setAck(false)
    execute(setBusy, setError, async () => {
      try {
        const response = await request('/intelligence/proposals', { body: { planning_start: result?.planning_start_utc || toUTC(depart),
          planning_session: shared.session, allow_review: review, mode: 'live', blocked_route_ids: blocked ? [blocked] : [] } })
        sessionStorage.setItem(recentKey, response.proposal_id)
        setRecent(response.proposal_id); setProposal(response); shared.recordRun(response.result)
      } catch (failure) { setComparison(failure.payload?.comparison || null); throw failure }
    })
  }
  function decide(decision) {
    execute(setBusy, setError, async () => {
      const updated = await request(`/intelligence/proposals/${activeProposal.proposal_id}/decision`,
        { body: { decision, acknowledge_review: ack } })
      setProposal(updated); setNote(decision === 'approve' ? 'Proposal approved. Active plan updated.' : 'Proposal rejected. Active plan is unchanged.')
      shared.refresh()
    })
  }
  function lock(e) {
    e.preventDefault()
    execute(setBusy, setError, async () => {
      await request(`/intelligence/plans/${shared.session}/locks`, { body: { expected_revision: active.revision, shipment_ids: [lockSid] } })
      setNote(`Trip carrying ${lockSid} is locked.`); setLockSid(''); shared.refresh()
    })
  }
  const candidate = activeProposal?.result || comparison
  const impact = candidate?.replanning?.affected
  return <>
    <Heading section="OPERATIONS" title="Replanning & review" copy="Review live proposals and protect dispatched commitments." />
    <Feedback error={error}>{note}</Feedback>
    <Load resource={shared.approved} label="approved plan">{record => <>
      <Panel title="Active approved plan" subtitle="Editing logistics or running a simulation does not change the approved trips"
        action={<Badge tone={record.approved ? 'low' : 'neutral'}>{record.approved ? `Revision ${record.revision}` : 'Awaiting approval'}</Badge>}>
        {result ? <div className="controls"><span>Snapshot <code>{result.snapshot_version.slice(0, 10)}</code></span><span>Logistics revision <strong>{result.logistics_revision ?? 0}</strong></span>
          <span>Locked shipments: {locked.join(', ') || 'None'}</span></div> : <Empty>No approved plan in this session.</Empty>}
      </Panel>
      {result && <><Assignments result={result} listing={listing} locked={locked}/>
        {selected.length > 0 && <Panel title="Lock a dispatched trip">
          <form onSubmit={lock} className="controls"><label>Shipment<select aria-label="Shipment" required value={lockSid} onChange={e => setLockSid(e.target.value)}><option value="">Select a shipment</option>
            {selected.map(id => <option key={id}>{id}</option>)}</select></label>
            <button className="button" disabled={!lockSid || busy}>Lock committed trip</button></form>
          <p className="panel-note">Locking one shipment protects its entire vehicle trip from reassignment or edits.</p>
        </Panel>}
      </>}
    </>}</Load>
    <Panel title={result ? 'Generate revised proposal' : 'Create live proposal'} action={<Badge tone="blue">Human approval</Badge>}>
      <form className="controls" onSubmit={propose}>
        {result ? <p>Retaining planning start <strong>{ist(result.planning_start_utc)}</strong></p> :
          <label>Planning start (IST)<input type="datetime-local" value={depart} onChange={e => setDepart(e.target.value)} required/></label>}
        <label>Temporary route restriction<select value={blocked} onChange={e => setBlocked(e.target.value)}><option value="">None</option>
          {listing?.routes.map((r, i) => <option key={r.id} value={r.id}>{i === 0 ? 'Restrict primary' : `Restrict alternative ${i}`}</option>)}
        </select></label>
        <label className="check"><input type="checkbox" checked={review} onChange={e => setReview(e.target.checked)}/>Include trips requiring review</label>
        <button className="button primary" disabled={busy || !active}>{busy ? 'Working…' : 'Generate proposal'}</button>
      </form>
      <p className="panel-note">Replanning uses updated weather, revised logistics, or changed restrictions. Approval rechecks freshness, expiry, and revision.</p>
    </Panel>
    {candidate && <>
      <Panel title="Proposed changes" subtitle={activeProposal ? `Proposal ${activeProposal.proposal_id.slice(0, 8)}` : 'No eligible proposal was created'}
        action={<Badge tone={activeProposal?.state === 'approved' ? 'low' : 'moderate'}>{activeProposal?.state || 'Ineligible'}</Badge>}>
        {impact && <dl className="details wide"><KeyValue label="Affected routes">{impact.routes.map(id => routeLabel(id, listing)).join(', ') || 'None'}</KeyValue>
          <KeyValue label="Affected vehicles">{impact.vehicles.join(', ') || 'None'}</KeyValue>
          <KeyValue label="Affected shipments">{impact.shipments.join(', ') || 'None'}</KeyValue>
          <KeyValue label="Segments in scope">{impact.segments_on_affected_routes.length}</KeyValue></dl>}
        {impact?.conflicts?.length > 0 && <div className="mini-review">{impact.conflicts.map(item =>
          <p key={item.vehicle}>{item.vehicle} · {item.reasons.map(r => r.replaceAll('_', ' ')).join(', ')}</p>)}</div>}
        {activeProposal?.state === 'pending' && <div className="controls review-controls">
          <label className="check"><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)}/>Acknowledge forecast and risk review</label>
          <button className="button primary" disabled={busy || (activeProposal.review_required && !ack)} onClick={() => decide('approve')}>Approve proposal</button>
          <button className="button danger-button" disabled={busy} onClick={() => decide('reject')}>Reject proposal</button>
        </div>}
      </Panel>
      <Assignments result={candidate} listing={listing} locked={locked}/>
      <Comparison result={candidate}/>
      <Recommendations explanations={candidate.explanations}/>
    </>}
  </>
}

export function Analytics({ shared }) {
  const result = shared.lastRun || shared.approved.data?.approved?.result
  return <>
    <Heading section="PERFORMANCE" title="Performance analytics" copy="Compare conventional and optimized operational outcomes using the same planning inputs.">
      <a className="button primary" href="#optimization">Open planning <Glyph name="arrow" size={16}/></a>
    </Heading>
    {result && <div className="analytics-tag"><Badge tone={result.mode === 'live' ? 'blue' : 'violet'}>{result.mode}</Badge>
      <span>Snapshot {result.snapshot_version.slice(0, 10)}</span><span>Logistics revision {result.logistics_revision ?? 0}</span><span>{ist(result.planning_start_utc)}</span></div>}
    <Comparison result={result}/>
    <Recommendations explanations={result?.explanations}/>
  </>
}
