import { useEffect, useMemo, useState } from 'react'
import useResource from '../hooks/useResource'
import useRoads from '../hooks/useRoads'
import RoadMap from '../components/RoadMap'
import Glyph from '../components/Glyph'
import { Badge, Empty, Heading, KeyValue, Load, Metric, Panel, risk } from '../components/UI'
import { ist, km, minutes, num } from '../services/api'

export function WeatherDetail({ forecast, interval }) {
  const current = forecast?.current
  const when = interval?.weather_hour_utc || current?.time
  const values = interval?.inputs || current
  if (!values) return <Empty>No weather for this location and time. Risk remains Unknown.</Empty>
  return <><dl className="details">
    <KeyValue label="Visibility">{num(values.visibility)} m</KeyValue>
    <KeyValue label="Wind">{num(values.wind_speed_10m, 1)} km/h</KeyValue>
    <KeyValue label="Precipitation">{num(values.precipitation, 1)} mm</KeyValue>
    <KeyValue label="Valid time">{ist(when)}</KeyValue>
  </dl><div className="subtle provenance">{interval?.weather_source?.data_type || current?.data_type}
      {forecast?.attribution?.provider && ` · ${forecast.attribution.provider}`}
      {forecast?.retrieved_at && ` · retrieved ${ist(forecast.retrieved_at)}`}</div></>
}

export default function Overview({ shared }) {
  const { corridor, routes, logistics, approved, session, recovery, today } = shared
  const listing = routes.data?.data
  const place = corridor.data?.data
  const plans = approved.data?.approved?.result
  const roster = logistics.data?.data
  const plan = plans?.optimized?.metrics
  const id = listing?.routes?.[0]?.id
  const roads = useRoads(listing, place)
  const map = !listing && (routes.loading || routes.error) ? routes : roads
  const eta = useResource(id && `/intelligence/routes/${id}/eta`, recovery,
    id && { planning_start: today, planning_session: session })
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 15000)
    return () => clearInterval(timer)
  }, [])
  const version = routes.data?.snapshot_version
  const modeled = useMemo(() => eta.data?.snapshot_version === version ? (eta.data?.segments ?? []) : [], [eta.data, version])
  const first = modeled[0]
  const current = useResource(first && `/data/weather/${first.segment_id}`, recovery)
  const condition = current.data?.snapshot_version === version ? current.data?.data : undefined
  const riskSources = modeled.flatMap(segment => segment.intervals.map(interval => interval.weather_source))
  const hasExpired = riskSources.some(source => now > Date.parse(source?.expires_at))
  const hasStale = riskSources.some(source => source?.freshness === 'stale' || now > Date.parse(source?.fresh_until))
  const age = now - Date.parse(condition?.retrieved_at)
  const conditionExpired = age > condition?.stale_limit_s * 1000 || now > Date.parse(condition?.hourly?.time?.at(-1))
  const status = conditionExpired ? 'unavailable' : age > condition?.ttl_s * 1000 ? 'stale' : condition?.freshness
  const unavailable = hasExpired || status === 'unavailable' || riskSources.some(source => source?.freshness === 'unavailable')
  const stale = hasStale || status === 'stale'
  const riskName = risk(modeled)
  const riskLabel = unavailable || riskName === 'Unknown' ? 'Unknown risk' : stale ? `Stale forecast · ${riskName} risk` : `${riskName} forecast risk`
  const riskTone = unavailable ? 'unknown' : stale ? 'moderate' : riskName
  const total = listing?.routes?.length
  return <>
    <Heading section="CONTROL CENTER" title="Operations overview" copy="Monitor winter conditions, delivery commitments, and fleet readiness.">
      <a className="button" href="#routes"><Glyph name="route" size={16}/>Explore routes</a>
      <a className="button primary" href="#optimization"><Glyph name="spark" size={16}/>Open planning</a>
    </Heading>
    {(stale || unavailable) && <div className="banner"><Glyph name="alert" />
      <div><strong>{unavailable ? 'Forecast coverage is unavailable' : 'Forecast snapshot is stale'}</strong><p>{unavailable ?
        'Some journeys may have no modeled arrival. Check the data guide for refresh instructions.' :
        'Risk reflects older model data. Review flagged trips before adoption. Weather age is checked again at approval.'}</p></div>
      <a href="#help" className="text-link">Data guide <Glyph name="arrow" size={15}/></a>
    </div>}
    <div className="metric-grid">
      <Metric title="Fleet vehicles" icon="truck" value={roster ? num(roster.vehicles.length) : '—'} hint={roster ? `${num(roster.total_capacity_kg)} kg capacity` : 'Awaiting fleet data'}/>
      <Metric title="Shipment demand" icon="package" tone="violet" value={roster ? num(roster.shipments.length) : '—'} hint={roster ? `${num(roster.total_demand_kg)} kg to allocate` : 'Awaiting shipment data'}/>
      <Metric title="Available routes" icon="route" tone="blue" value={total == null ? '—' : num(total)} hint={place ? `${place.name} corridor` : 'Awaiting OSRM routes'}/>
      <Metric title="Modeled on time" icon="clock" tone="green" value={plan ? `${plan.on_time} / ${plan.requested}` : '—'} hint={plan ? 'From the approved plan' : 'No approved plan in this session'}/>
    </div>
    <div className="dashboard-grid">
      <Panel title={place ? `${place.name} corridor` : 'Corridor map'} subtitle="Road geometry and segment-level forecast exposure"
        action={<Badge tone={riskTone}>{riskLabel}</Badge>}>
        <Load resource={map} label="corridor map">{items => <RoadMap roads={items} selected={id}
          segments={modeled} forecastStatus={unavailable ? 'unavailable' : stale ? 'stale' : undefined}/>}</Load>
        {eta.error && <div className="map-footer" role="alert">
          <span>{eta.error.message}</span><button className="button" type="button" onClick={eta.retry}>Retry assessment</button>
        </div>}
        <div className="map-footer"><span><i className="legend-line primary-line"/>Primary route</span>
          <span><i className="legend-line alternative-line"/>Alternative</span><span className="grow"/>
          <a className="text-link" href="#routes">Segment detail <Glyph name="arrow" size={14}/></a></div>
      </Panel>
      <div className="side-stack">
        <Panel title="Corridor weather" subtitle="Model-derived conditions" action={<Glyph name="cloud" size={23}/>}>
          {current.loading || current.error ? <Load resource={current} label="weather">{() => null}</Load> :
            condition?.current && !conditionExpired ? <div className="weather-brief"><strong>{num(condition.current.temperature_2m, 1)}<small> °C</small></strong>
              <Badge tone={status === 'fresh' ? 'low' : 'moderate'}>{status}</Badge></div> : null}
          {condition && !conditionExpired ? <WeatherDetail forecast={condition}/> : !current.loading && !current.error && <Empty>Weather unavailable.</Empty>}
        </Panel>
        <Panel title="Dispatch review" subtitle={plans ? 'Latest approved plan' : 'Planning actions'} action={<Glyph name="shield" size={21}/>}>
          {!plans ? <div className="action-list"><a href="#optimization">Evaluate routes and allocate vehicles <Glyph name="chevron" size={16}/></a>
            <a href="#replanning">Prepare a live proposal for review <Glyph name="chevron" size={16}/></a></div> :
            <><div className="mini-review">{plans.explanations?.[0]}</div><a className="text-link panel-link" href="#replanning">Inspect approved plan <Glyph name="arrow" size={14}/></a></>}
        </Panel>
      </div>
    </div>
    <Panel title="Route watch" subtitle="Route baselines from the prepared OSRM snapshot" action={<a href="#routes" className="text-link">Route intelligence <Glyph name="arrow" size={15}/></a>}>
      <Load resource={routes} label="route baselines">{raw => <div className="route-watch">{raw.data.routes.map((r, i) =>
        <div className="watch-row" key={r.id}><Glyph name="route"/><strong>{i ? `Alternative ${i}` : 'Primary route'}</strong><span>{km(r.distance_m)}</span><span>{minutes(r.duration_s)}</span>
          <span>{r.segment_count} segments</span><Badge tone={r.id === id ? riskTone : 'unknown'}>{r.id === id ? riskLabel : 'Not assessed'}</Badge></div>)}</div>}</Load>
    </Panel>
  </>
}
