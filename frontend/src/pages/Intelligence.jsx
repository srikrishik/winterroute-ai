import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import useResource from '../hooks/useResource'
import useRoads from '../hooks/useRoads'
import { ist, km, minutes, num, percent, toInput, toUTC } from '../services/api'
import RoadMap, { COLORS } from '../components/RoadMap'
import Glyph from '../components/Glyph'
import { Badge, Empty, Heading, KeyValue, Load, Metric, Panel, Table, risk } from '../components/UI'
import { WeatherDetail } from './Overview'

const TOOLTIP = { backgroundColor: '#122237', border: '1px solid #29415a', borderRadius: 8, color: '#ecf4fc' }

function RiskLegend() {
  return <div className="risk-legend">{Object.entries(COLORS).map(([label, color]) =>
    <span key={label}><i style={{ background: color }}/>{label}</span>)}</div>
}

export function Routes({ shared }) {
  const { routes, corridor, session, today, recovery } = shared
  const [active, setActive] = useState('')
  const [clickedSegment, setSegment] = useState('')
  const [draft, setDraft] = useState(() => toInput(today))
  const [depart, setDepart] = useState(today)
  const [optionsOpen, setOptionsOpen] = useState(false)
  const choices = routes.data?.data?.routes ?? []
  const selected = choices.find(r => r.id === active)?.id || choices[0]?.id
  const roads = useRoads(routes.data?.data, corridor.data?.data)
  const map = !routes.data && (routes.loading || routes.error) ? routes : roads
  const input = { planning_start: depart, planning_session: session }
  const eta = useResource(selected && `/intelligence/routes/${selected}/eta`, recovery, selected && input)
  const options = useResource(optionsOpen && '/intelligence/options', recovery, optionsOpen && input)
  const fallback = useResource(eta.error && selected && `/data/routes/${selected}/segments`, recovery)
  const segments = useMemo(() => eta.data?.segments ?? fallback.data?.data?.segments?.map(s => ({
    ...s, segment_id: s.id, intervals: [], baseline_s: s.duration_s,
  })) ?? [], [eta.data, fallback.data])
  const segment = segments.find(s => s.segment_id === clickedSegment) || segments[0]
  const forecast = useResource(segment && `/data/weather/${segment.segment_id}`, recovery)
  const stale = segments.some(s => s.intervals.some(interval => interval.weather_source?.freshness === 'stale'))
  const routeRisk = risk(segments)
  return <>
    <Heading section="INTELLIGENCE" title="Route intelligence" copy="Inspect road alternatives and the forecast expected during each segment." />
    <Panel title="Departure and route" subtitle="Use IST for dispatch planning">
      <div className="controls"><label>Road alternative<select value={selected || ''} onChange={e => { setActive(e.target.value); setSegment('') }}>
        {choices.map((r, i) => <option key={r.id} value={r.id}>{i ? `Alternative ${i}` : 'Primary'} · {km(r.distance_m)}</option>)}</select></label>
        <form className="inline-form" onSubmit={e => { e.preventDefault(); setDepart(toUTC(draft)) }}><label>Departure (IST)<input type="datetime-local" required value={draft} onChange={e => setDraft(e.target.value)}/></label>
          <button className="button primary" type="submit">Assess route</button></form>
        <button className="button" aria-expanded={optionsOpen} onClick={() => setOptionsOpen(!optionsOpen)}>{optionsOpen ? 'Hide comparisons' : 'Compare departures'}</button>
      </div>
    </Panel>
    <div className="dashboard-grid">
      <Panel title={corridor.data?.data?.name || 'Road network'} subtitle="Select a segment on the map or in the list">
        <Load resource={map} label="roads">{items => <RoadMap roads={items} segments={segments} selected={selected}
          onSegment={setSegment} forecastStatus={stale ? 'stale' : undefined}/>}</Load>
        <RiskLegend/>
      </Panel>
      <div className="side-stack">
        <Panel title="Journey estimate" action={<Badge tone={stale ? 'moderate' : routeRisk}>{stale ? `Stale forecast · ${routeRisk} risk` : routeRisk}</Badge>}>
          <Load resource={eta} label="ETA">{r => <dl className="details">
            <KeyValue label="Distance">{km(r.distance_m)}</KeyValue><KeyValue label="Baseline">{minutes(r.baseline_s)}</KeyValue>
            <KeyValue label="Adjusted travel">{minutes(r.travel_s)}</KeyValue><KeyValue label="Weather delay">{minutes(r.weather_delay_s)}</KeyValue>
            <KeyValue label="Arrival">{ist(r.arrival_utc)}</KeyValue><KeyValue label="ETA status">{r.eta_status}</KeyValue>
            {r.review_required && <KeyValue label="Operator review">Required</KeyValue>}
          </dl>}</Load>
        </Panel>
        <Panel title="Segment forecast" subtitle="Current model and conditions at expected traversal">
          <Load resource={forecast} label="segment forecast">{r => <><dl className="details">
            <KeyValue label="Snapshot">{r.data.freshness}</KeyValue>
            <KeyValue label="Travel entry">{ist(segment?.entry_utc)}</KeyValue>
          </dl><WeatherDetail forecast={r.data} interval={segment?.intervals[0]}/></>}</Load>
          {segment?.intervals[0]?.history && <div className="mini-review">
            Historical support: <strong>{segment.intervals[0].history.support}</strong>
            {segment.intervals[0].history.station_id && ` · ${segment.intervals[0].history.station_id}`}
          </div>}
        </Panel>
      </div>
    </div>
    {optionsOpen && <Panel title="Departure comparison" subtitle="Ranked by modeled eligibility, service targets, exposure and elapsed time">
      <Load resource={options} label="departure options">{x => <div className="option-groups">
        {Object.entries(x.vehicle_options).map(([vehicle, rows]) => <details key={vehicle} className="option-group" open>
          <summary>{vehicle} · {rows.length} choices</summary>{rows[0]?.explanation && <p className="subtle">{rows[0].explanation}</p>}
          {rows.length ? <Table headers={['Route', 'Departure', 'Wait', 'Arrive', 'Elapsed', 'Review']}>{rows.map(r => <tr key={r.route_id + r.departure_utc}>
            <td>{choices.findIndex(x => x.id === r.route_id) === 0 ? 'Primary' : 'Alternative'}</td><td>{ist(r.departure_utc, true)}</td>
            <td>{minutes(r.waiting_s)}</td><td>{ist(r.arrival_utc, true)}</td><td>{minutes(r.elapsed_s)}</td>
            <td><Badge tone={r.review_required ? 'moderate' : 'neutral'}>{r.review_required ? 'Required' : r.eligible ? 'Eligible' : 'Restricted'}</Badge></td>
          </tr>)}</Table> : <Empty>No departures in the search window.</Empty>}</details>)}
        {!Object.keys(x.vehicle_options).length && <Empty>Add a vehicle to compare departures.</Empty>}
      </div>}</Load>
    </Panel>}
    <Panel title="Route segments" subtitle="Keyboard-accessible risk and timing details">
      {segments.length ? <Table headers={['Segment', 'Distance', 'Entry', 'Exit', 'Risk']}>{segments.map((s, i) => {
        const label = risk([s])
        return <tr key={s.segment_id} className={s.segment_id === segment?.segment_id ? 'selected-row' : undefined}>
          <td><button className="text-link" onClick={() => setSegment(s.segment_id)} aria-pressed={s.segment_id === segment?.segment_id}>Segment {i + 1}</button></td>
          <td>{km(s.distance_m)}</td><td>{ist(s.entry_utc, true)}</td><td>{ist(s.exit_utc, true)}</td><td><Badge tone={label}>{label}</Badge></td>
        </tr>
      })}</Table> : <Empty>Segment detail appears after evaluation.</Empty>}
      <p className="panel-note">General car routing from OSRM. The model supports dispatch review and does not provide certified road safety guidance.</p>
    </Panel>
  </>
}

export function History({ shared }) {
  const [stationId, setStationId] = useState('')
  const [hour, setHour] = useState('3')
  const [winter, setWinter] = useState('')
  const data = useResource('/intelligence/history', shared.recovery)
  const hotspots = useResource(`/intelligence/hotspots?hour_utc=${hour}${winter ? `&winter=${encodeURIComponent(winter)}` : ''}`, shared.recovery)
  const roads = useRoads(shared.routes.data?.data, shared.corridor.data?.data)
  const station = data.data?.stations.find(s => s.id === stationId) || data.data?.stations[0]
  const hourlyBins = winter ? station?.winter_utc_hours[winter] : station?.utc_hours
  const hourly = Object.entries(hourlyBins || {}).map(([h, v]) => ({ label: `${String((Number(h) + 5) % 24).padStart(2, '0')}:30`,
    frequency: v.below_1000_frequency, coverage: v.coverage, fog: v.fog_frequency }))
  const winters = Object.entries(station?.winters || {}).map(([label, v]) => ({ label, frequency: v.below_1000_frequency, coverage: v.coverage }))
  const chosen = hourlyBins?.[hour]
  return <>
    <Heading section="INTELLIGENCE" title="Historical intelligence" copy="Five winters of measured station weather, with observation coverage shown separately.">
      <a href="#scenarios" className="button primary"><Glyph name="history" size={16}/>Replay Dec 24, 2022</a>
    </Heading>
    <Load resource={data} label="NOAA history">{x => <>
      <Panel title="Analysis filters"><div className="controls">
        <label>Station<select value={station?.id || ''} onChange={e => setStationId(e.target.value)}>{x.stations.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label>Winter<select aria-label="Winter" value={winter} onChange={e => setWinter(e.target.value)}><option value="">All winters</option>
          {Object.keys(station?.winters || {}).map(s => <option key={s}>{s}</option>)}</select></label>
        <label>Map hour (IST)<select value={hour} onChange={e => setHour(e.target.value)}>{Array.from({ length: 24 }, (_, h) =>
          <option key={h} value={h}>{String((h + 5) % 24).padStart(2, '0')}:30</option>)}</select></label>
      </div></Panel>
      <div className="metric-grid">
        <Metric title="Low visibility frequency" value={percent(chosen?.below_1000_frequency)} hint="Below 1,000 m among observed hours" icon="cloud"/>
        <Metric title="Observation coverage" value={percent(chosen?.coverage)} hint={chosen ? `${chosen.observed_hours} of ${chosen.expected_hours} expected hours` : 'No station bin'} icon="chart" tone="blue"/>
        <Metric title="Confirmed fog frequency" value={percent(chosen?.fog_frequency)} hint={`${chosen?.interpretable_weather_hours ?? 0} interpretable hours`} icon="history" tone="violet"/>
        <Metric title="Support in this hour" value={chosen?.support || 'Unknown'} hint="Support is specific to the selected bin" icon="shield" tone="green"/>
      </div>
      <div className="two-columns">
        <Panel title="Hourly visibility and coverage" subtitle="Local hour starts, IST. Gaps indicate no observations.">
          <div className="chart" role="img" aria-label="Line chart of historical low visibility frequency, confirmed fog and observation coverage">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <LineChart data={hourly}><CartesianGrid stroke="#243852" vertical={false}/><XAxis dataKey="label" stroke="#8da2bd" interval={3} tick={{ fontSize: 11 }}/>
                <YAxis domain={[0, 1]} tickFormatter={percent} stroke="#8da2bd" tick={{ fontSize: 11 }} width={52}/>
                <Tooltip contentStyle={TOOLTIP} formatter={(v) => percent(v)}/><Legend/>
                <Line isAnimationActive={false} type="monotone" dataKey="frequency" name="Low visibility" stroke="#50e1ea" strokeWidth={2.5} dot={false}/>
                <Line isAnimationActive={false} type="monotone" dataKey="coverage" name="Coverage" stroke="#8d9df9" strokeWidth={2} dot={false}/>
                <Line isAnimationActive={false} type="monotone" dataKey="fog" name="Confirmed fog" stroke="#f5bd6a" strokeWidth={2} dot={false}/>
              </LineChart>
            </ResponsiveContainer>
          </div>
          <details className="chart-table"><summary>Hourly values</summary><Table headers={['Hour IST', 'Low visibility', 'Coverage', 'Confirmed fog']}>
            {hourly.map(r => <tr key={r.label}><td>{r.label}</td><td>{percent(r.frequency)}</td><td>{percent(r.coverage)}</td><td>{percent(r.fog)}</td></tr>)}
          </Table></details>
        </Panel>
        <Panel title="Winter trends" subtitle="Observed frequency and expected-hour coverage">
          <div className="chart" role="img" aria-label="Bar chart comparing visibility frequency and data coverage across five winters">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <BarChart data={winters}><CartesianGrid stroke="#243852" vertical={false}/><XAxis dataKey="label" stroke="#8da2bd" tick={{ fontSize: 11 }}/>
                <YAxis domain={[0, 1]} tickFormatter={percent} stroke="#8da2bd" tick={{ fontSize: 11 }} width={52}/><Tooltip contentStyle={TOOLTIP} formatter={percent}/><Legend/>
                <Bar isAnimationActive={false} dataKey="frequency" name="Low visibility" fill="#50e1ea" radius={[4, 4, 0, 0]}/>
                <Bar isAnimationActive={false} dataKey="coverage" name="Coverage" fill="#8d9df9" radius={[4, 4, 0, 0]}/>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <details className="chart-table"><summary>Monthly values</summary><Table headers={['Month UTC', 'Observed', 'Low visibility', 'Coverage']}>
            {Object.entries(station?.months || {}).map(([month, v]) => <tr key={month}><td>{month}</td><td>{v.observed_hours}</td><td>{percent(v.below_1000_frequency)}</td><td>{percent(v.coverage)}</td></tr>)}
          </Table></details>
        </Panel>
      </div>
      <Panel title="Station observations and road hotspots" subtitle="Road values are inferred from supported nearby stations">
        <Load resource={hotspots} label="historical hotspots">{map => <>
          <RoadMap roads={roads.data} segments={map.segments} stations={map.stations} hotspots/>
          <div className="map-footer"><span><i className="legend-line primary-line"/>Supported frequency</span>
            <span><i className="legend-line history-high"/>At least 45% in this bin</span><span><i className="legend-line history-unknown"/>Unknown</span></div>
          <Table headers={['Station', 'Frequency below 1,000 m', 'Coverage', 'Support']}>{map.stations.map(s => <tr key={s.id}><td>{s.name}</td>
            <td>{percent(s.below_1000_frequency)}</td><td>{percent(s.coverage)}</td><td>{s.support}</td></tr>)}</Table>
        </>}</Load>
      </Panel>
    </>}</Load>
  </>
}
