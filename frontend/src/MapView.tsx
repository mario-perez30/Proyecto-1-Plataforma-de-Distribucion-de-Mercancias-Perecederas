import { Crosshair, Layers3, Minus, Plus } from 'lucide-react'
import L from 'leaflet'
import { useEffect, useRef } from 'react'
import type { Order, Point, Stop, Trip } from './types'
import { countries, numbers } from './types'
import 'leaflet/dist/leaflet.css'

const palette = ['#087f71', '#5266bd', '#ae6931', '#8661a8', '#277c99']
const countryColor: Record<string, string> = { ES: '#188c76', PT: '#6271b8', AD: '#ba7840' }
const iberia: L.LatLngBoundsExpression = [[35.7, -9.9], [44.2, 4.3]]
const point = (p: Point): L.LatLngTuple => [p.lat, p.lon]

type Props = {
  orders: Order[]; depot?: Point; active?: Order; trips?: Trip[]; trip?: Trip
  onSelect: (id: number) => void; onTrip?: (id: number | undefined) => void; playback?: L.LatLngTuple | null
}

export function MapView({orders, depot, active, trips, trip, onSelect, onTrip, playback}: Props) {
  const target = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map>(null)
  const routes = useRef<L.LayerGroup>(null)
  const markers = useRef<L.LayerGroup>(null)
  const vehicle = useRef<L.CircleMarker | null>(null)
  const callbacks = useRef({ onSelect, onTrip })
  callbacks.current = { onSelect, onTrip }

  useEffect(() => {
    if (!target.current) return
    const view = L.map(target.current, {zoomControl: false, zoomSnap: 0.1, minZoom: 3, maxZoom: 17})
    map.current = view
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, className: 'dispatch-tiles',
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(view)
    routes.current = L.layerGroup().addTo(view)
    markers.current = L.layerGroup().addTo(view)
    view.fitBounds(iberia, {padding: [28, 38], animate: false})
    const observer = new ResizeObserver(() => view.invalidateSize({pan: false}))
    observer.observe(target.current)
    return () => { observer.disconnect(); view.remove(); map.current = null }
  }, [])

  useEffect(() => {
    const layer = markers.current
    if (!layer) return
    layer.clearLayers()
    if (depot) {
      const icon = L.divIcon({className: 'depot-marker', html: '<span class="depot-dot"></span><b>Mataró</b>',
        iconSize: [92, 31], iconAnchor: [15, 15]})
      L.marker(point(depot), {icon, title: 'Almacén central de Mataró'}).addTo(layer)
    }
    if (trip) {
      const byLocation = new Map<string, {stop: Stop; number: number}[]>()
      trip.stops.forEach((s, i) => {
        const key = `${s.lat},${s.lon}`
        const group = byLocation.get(key) ?? []
        group.push({stop: s, number: i + 1})
        byLocation.set(key, group)
      })
      for (const group of byLocation.values()) {
        const first = group[0]
        const label = document.createElement('span')
        label.textContent = group.length === 1 ? String(first.number) : `${first.number}+`
        const width = group.length === 1 ? 24 : 30
        const icon = L.divIcon({className: 'stop-marker', html: label, iconSize: [width, 24], iconAnchor: [width / 2, 12]})
        const tooltip = document.createElement('span')
        tooltip.textContent = `${first.stop.city} · ${group.map(({number}) => `parada ${number}`).join(', ')}`
        L.marker(point(first.stop), {icon, title: tooltip.textContent}).bindTooltip(tooltip).addTo(layer)
      }
      return
    }
    const destinations = new Map<number, Order[]>()
    for (const o of orders) destinations.set(o.destination, [...(destinations.get(o.destination) ?? []), o])
    for (const entries of destinations.values()) {
      const stop = entries[0]
      const chosen = active?.destination === stop.destination
      const tooltip = document.createElement('div')
      tooltip.textContent = stop.city + ' · ' + entries.length + (entries.length === 1 ? ' pedido' : ' pedidos')
      L.circleMarker(point(stop), {radius: chosen ? 10 : entries.length > 1 ? 6 : 4.5, color: '#fff',
        weight: chosen ? 3 : 1.4, fillColor: countryColor[stop.country] ?? '#168a78', fillOpacity: 0.95})
        .bindTooltip(tooltip, {direction: 'top'}).on('click', () => callbacks.current.onSelect(stop.id)).addTo(layer)
    }
  }, [orders, depot, active, trip])

  useEffect(() => {
    routes.current?.clearLayers()
    if (!depot || !routes.current || !trips) return
    const layer = routes.current
    for (const [i, route] of trips.entries()) {
      if (trip && trip.id !== route.id) continue
      const geometry = [point(depot), ...route.stops.map(point), point(depot)]
      const selected = trip?.id === route.id
      L.polyline(geometry, {color: palette[i % palette.length], weight: selected ? 4 : 2,
        opacity: 0.85, dashArray: '6 5'})
        .on('click', () => callbacks.current.onTrip?.(route.id)).addTo(layer)
    }
    if (trip?.stops.length) map.current?.fitBounds([point(depot), ...trip.stops.map(point)],
      {paddingTopLeft: [44, 80], paddingBottomRight: [85, 52], maxZoom: 9, animate: false})
    else map.current?.fitBounds(iberia, {padding: [28, 38], animate: false})
  }, [depot, trips, trip])

  useEffect(() => {
    if (active) map.current?.setView(point(active), Math.max(map.current.getZoom(), 6), {animate: false})
  }, [active])

  useEffect(() => {
    const view = map.current
    if (!view) return
    if (!playback) {
      vehicle.current?.remove()
      vehicle.current = null
    } else if (vehicle.current) {
      vehicle.current.setLatLng(playback)
    } else {
      vehicle.current = L.circleMarker(playback, {radius: 9, color: '#fff', weight: 3, fillColor: '#112c30', fillOpacity: 1}).addTo(view)
    }
  }, [playback])

  const shown = new Map<string, Set<number>>()
  for (const o of orders) {
    if (!shown.has(o.country)) shown.set(o.country, new Set())
    shown.get(o.country)?.add(o.destination)
  }
  return <section className="map-panel" aria-label="Mapa de distribución">
    <div className="map-surface" ref={target} />
    <div className="map-heading"><span className="map-icon"><Layers3 size={17} /></span><div>
      <strong>{trip ? 'Trayecto seleccionado' : trips?.length ? 'Rutas del plan' : 'Red de distribución'}</strong>
      <small>{trip ? 'Camión ' + trip.truck + ' · viaje ' + trip.number : 'Desde el almacén central de Mataró'}</small>
    </div></div>
    <div className="map-tools">
      <button title="Acercar" aria-label="Acercar" onClick={() => map.current?.zoomIn()}><Plus size={19}/></button>
      <button title="Alejar" aria-label="Alejar" onClick={() => map.current?.zoomOut()}><Minus size={19}/></button>
      <button title={trip ? 'Ver todas las rutas' : 'Ver área de reparto'} aria-label={trip ? 'Ver todas las rutas' : 'Ver área de reparto'}
        onClick={() => { if (trip) onTrip?.(undefined); else map.current?.fitBounds(iberia, {padding:[28,38]}) }}><Crosshair size={17}/></button>
    </div>
    <div className="map-legend">
      {trips?.length ? <span><i className="dash"/> Trazado esquemático entre paradas</span>
        : Object.entries(countries).filter(([id]) => shown.has(id)).map(([id, name]) =>
          <span key={id}><i style={{background: countryColor[id]}}/>{name} <b>{numbers.format(shown.get(id)?.size ?? 0)}</b></span>)}
    </div>
  </section>
}
