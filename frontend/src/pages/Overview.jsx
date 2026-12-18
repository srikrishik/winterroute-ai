import { useMemo } from 'react'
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
  const first = eta.data?.segments?.[0]
  const current = useResource(first && `/data/weather/${first.segment_id}`, recovery)
  const modeled = useMemo(() => eta.data?.segments ?? [], [eta.data])
  const condition = current.data?.data
  const status = condition?.freshness || 'unknown'
  const riskName = risk(modeled)
  const total = listing?.routes?.length
  return <>
    <Heading section="CONTROL CENTER" title="Operations overview" copy="Monitor winter conditions, delivery commitments, and fleet readiness.">
      <a className="button" href="#routes"><Glyph name="route" size={16}/>Explore routes</a>
      <a className="button primary" href="#optimization"><Glyph name="spark" size={16}/>Open planning</a>
    </Heading>
    {['stale', 'unavailable'].includes(status) && <div className="banner"><Glyph name="alert" />
      <div><strong>{status === 'stale' ? 'Forecast snapshot is stale' : 'Forecast coverage is unavailable'}</strong><p>{status === 'stale' ?
        'Review flagged trips before adoption. Weather age is checked again at approval.' :
        'Some journeys may have no modeled arrival. Check the data guide for refresh instructions.'}</p></div>
      <a href="#help" className="text-link">Data guide <Glyph name="arrow" size={15}/></a>
    </div>}
    <div className="metric-grid">
      <Metric title="Fleet vehicles" icon="truck" value={roster ? num(roster.vehicles.length) : '—'} hint={roster ? `${num(roster.total_capacity_kg)} kg capacity` : 'Awaiting fleet data'}/>
      <Metric title="Shipment demand" icon="package" tone="violet" value={roster ? num(roster.shipments.length) : '—'} hint={roster ? `${num(roster.total_demand_kg)} kg to allocate` : 'Awaiting shipment data'}/>
      <Metric title="Road alternatives" icon="route" tone="blue" value={total == null ? '—' : num(total)} hint={place ? `${place.name} corridor` : 'Awaiting OSRM routes'}/>
      <Metric title="Modeled on time" icon="clock" tone="green" value={plan ? `${plan.on_time} / ${plan.requested}` : '—'} hint={plan ? 'From the approved plan' : 'No approved plan in this session'}/>
    </div>
    <div className="dashboard-grid">
      <Panel title={place ? `${place.name} corridor` : 'Corridor map'} subtitle="Road geometry and segment-level forecast exposure"
        action={<Badge tone={riskName}>{riskName} risk</Badge>}>
        <Load resource={map} label="corridor map">{items => <RoadMap roads={items} selected={id} segments={modeled}/>}</Load>
        <div className="map-footer"><span><i className="legend-line primary-line"/>Primary route</span>
          <span><i className="legend-line alternative-line"/>Alternative</span><span className="grow"/>
          <a className="text-link" href="#routes">Segment detail <Glyph name="arrow" size={14}/></a></div>
      </Panel>
      <div className="side-stack">
        <Panel title="Corridor weather" subtitle="Model-derived conditions" action={<Glyph name="cloud" size={23}/>}>
          {current.loading || current.error ? <Load resource={current} label="weather">{() => null}</Load> :
            condition?.current ? <div className="weather-brief"><strong>{num(condition.current.temperature_2m, 1)}<small> °C</small></strong>
              <Badge tone={status === 'fresh' ? 'low' : 'moderate'}>{status}</Badge></div> : null}
          {condition ? <WeatherDetail forecast={condition}/> : !current.loading && !current.error && <Empty>Weather unavailable.</Empty>}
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
          <span>{r.segment_count} segments</span>{r.id === id && <Badge tone={riskName}>{riskName}</Badge>}</div>)}</div>}</Load>
    </Panel>
  </>
}
