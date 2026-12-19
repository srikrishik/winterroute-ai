import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import Glyph from './Glyph'
import { risk } from './UI'

export const COLORS = { Low: '#35d59f', Moderate: '#f4ce68', High: '#ff9b5d', Severe: '#fc6b89', Unknown: '#8698af' }

export default function RoadMap({ roads = [], segments = [], stations = [], selected, onSegment, hotspots = false, forecastStatus }) {
  const element = useRef(null)
  const mapRef = useRef(null)
  const fitted = useRef('')
  const bounds = useRef(null)
  const handler = useRef(onSegment)
  handler.current = onSegment
  const [tiles, setTiles] = useState(import.meta.env.VITE_MAP_TILES_URL !== 'off')
  const [tileError, setTileError] = useState(false)
  useEffect(() => {
    const map = L.map(element.current, { scrollWheelZoom: false, attributionControl: true,
      zoomControl: false, keyboard: true, minZoom: 3, maxZoom: 17 }).setView([22, 78], 5)
    map.attributionControl.setPrefix(false)
    map.attributionControl.addAttribution('© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> · <a href="https://www.openstreetmap.org/fixthemap">Fix the map</a>')
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    mapRef.current = map
    const observer = new ResizeObserver(() => map.invalidateSize({ pan: false }))
    observer.observe(element.current)
    return () => { observer.disconnect(); map.remove(); mapRef.current = null; fitted.current = '' }
  }, [])
  useEffect(() => {
    if (!tiles) return
    const layer = L.tileLayer(import.meta.env.VITE_MAP_TILES_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      { className: 'winter-map-tiles', maxZoom: 17 })
    layer.on('tileerror', () => { setTileError(true); setTiles(false) })
    const map = mapRef.current
    layer.addTo(map)
    return () => map.removeLayer(layer)
  }, [tiles])

  useEffect(() => {
    const map = mapRef.current
    const layer = L.featureGroup().addTo(map)
    for (const road of roads) {
      if (!road.geometry) continue
      const active = road.id === selected || !selected
      L.geoJSON(road.geometry, { style: { color: '#0a101a', weight: active ? 8 : 7, opacity: .85 }, interactive: false }).addTo(layer)
      L.geoJSON(road.geometry, { style: { color: active ? '#47ddec' : '#a292fe', weight: active ? 4.5 : 3,
        opacity: active ? .93 : .85, dashArray: active ? undefined : '9 7' } }).addTo(layer)
    }
    for (const segment of segments) {
      const label = hotspots ? (segment.support === 'Unknown' ? 'Unknown' :
        `${segment.support} support`) : forecastStatus === 'unavailable' ? 'Unknown' : risk([segment])
      const value = segment.below_1000_frequency
      const color = hotspots ? (value == null ? COLORS.Unknown : value >= .45 ? COLORS.High : '#4dc8e5') :
        forecastStatus === 'stale' ? COLORS.Unknown : COLORS[label]
      const path = L.geoJSON(segment.geometry, { style: { color, weight: 5, opacity: .9, dashArray: label === 'Unknown' ? '5 5' : undefined } })
      const tooltip = document.createElement('span')
      tooltip.textContent = forecastStatus === 'stale' ? `Stale forecast · ${label}` : label
      path.bindTooltip(tooltip).on('click', () => handler.current?.(segment.segment_id)).addTo(layer)
    }
    for (const station of stations) {
      const marker = L.circleMarker([station.coordinate[1], station.coordinate[0]], {
        radius: 7, weight: 2, color: station.support === 'Unknown' ? COLORS.Unknown : '#89eff4',
        fillColor: '#183843', fillOpacity: .85,
      })
      const tip = document.createElement('span')
      tip.textContent = `${station.name} · ${station.support} support`
      marker.bindTooltip(tip).addTo(layer)
    }
    const first = roads[0]?.geometry?.coordinates
    if (first?.length) for (const [point, name] of [[first[0], roads[0].originName], [first.at(-1), roads[0].destinationName]]) {
      const marker = L.circleMarker([point[1], point[0]], { radius: 6, weight: 2, color: '#daffff', fillColor: '#169dad', fillOpacity: 1 })
      if (name) {
        const tip = document.createElement('span')
        tip.textContent = name
        marker.bindTooltip(tip, { permanent: true, direction: 'right', offset: [6, 0], className: 'place-label' })
      }
      marker.addTo(layer)
    }
    const extent = layer.getBounds()
    const key = roads.map(r => r.id).join(',') || stations.map(s => s.id).join(',')
    if (extent.isValid()) {
      bounds.current = extent
      if (key !== fitted.current) { map.fitBounds(extent, { padding: [39, 39], maxZoom: 11, animate: false }); fitted.current = key }
    }
    return () => map.removeLayer(layer)
  }, [roads, segments, stations, selected, hotspots, forecastStatus])

  return <div className="map-stage">
    <div className="road-map" ref={element} role="region" aria-label="Interactive map with OSRM road geometry"/>
    <div className="map-toolbar">
      <button className="map-button" onClick={() => bounds.current && mapRef.current.fitBounds(bounds.current, { padding: [39, 39], maxZoom: 11 })}><Glyph size={15} name="pin"/>Fit routes</button>
      <button className="map-button" aria-pressed={tiles} onClick={() => { setTileError(false); setTiles(!tiles) }}>{tiles ? 'Hide basemap' : 'Show basemap'}</button>
    </div>
    {(!tiles || tileError) && <div className="map-fallback" role="status">{tileError ? 'Basemap unavailable · road geometry shown' : 'Road geometry view'}</div>}
  </div>
}
