import { Crosshair, Minus, Plus } from 'lucide-react'
import L from 'leaflet'
import { useEffect, useRef } from 'react'
import type { Order, Playback, Point, Stop, Trip } from './types'
import { countries, countryName, numbers } from './types'
import { getLang, getTheme, t } from './i18n'
import { onRoad, restEvents, restLabel, roadLabels, simulationTime } from './tripPlayback'
import 'leaflet/dist/leaflet.css'

const palette = ['#087f71', '#5266bd', '#ae6931', '#8661a8', '#277c99']
const countryColor: Record<string, string> = { ES: '#188c76', PT: '#6271b8', AD: '#ba7840' }
const nightRoutes = ['#ffbe74', '#73e1dc', '#d2adff', '#fc9d9a', '#8ebcff']
const nightCountries: Record<string, string> = { ES: '#6ed8bc', PT: '#a8b8ff', AD: '#ffbd79' }
const iberia: L.LatLngBoundsExpression = [[35.7, -9.9], [44.2, 4.3]]
const point = (p: Point): L.LatLngTuple => [p.lat, p.lon]

type Props = {
  orders: Order[]; depot?: Point; active?: Order; trips?: Trip[]; trip?: Trip
  onSelect: (id: number) => void; onTrip?: (id: number | undefined) => void; playback?: L.LatLngTuple | null; workbench?: boolean
  road?: Playback; roadStatus?: keyof typeof roadLabels; onRest?: (time: number) => void
}

function mapInsets(surface: HTMLDivElement, workbench: boolean): [L.PointTuple, L.PointTuple] {
  if (!workbench) return [[28, 38], [28, 38]]
  const bounds = surface.getBoundingClientRect()
  let left = 28, right = 42, top = 40, bottom = 40
  const frame = surface.closest('.map-workbench')
  for (const pane of frame?.querySelectorAll<HTMLElement>('[data-map-overlay]') ?? []) {
    if (!pane.getClientRects().length) continue
    const area = pane.getBoundingClientRect()
    switch (pane.dataset.mapOverlay) {
      case 'top': top = Math.max(top, area.bottom - bounds.top + 16); break
      case 'bottom': bottom = Math.max(bottom, bounds.bottom - area.top + 12); break
      case 'left': if (area.width < bounds.width / 2) left = Math.max(left, area.right - bounds.left + 20); break
      case 'right': if (area.width < bounds.width / 2) right = Math.max(right, bounds.right - area.left + 86); break
    }
  }
  return [[left, top], [right, bottom]]
}

export function MapView({orders, depot, active, trips, trip, onSelect, onTrip, playback, workbench = false, road, roadStatus = 'idle', onRest}: Props) {
  const target = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map>(null)
  const routes = useRef<L.LayerGroup>(null)
  const markers = useRef<L.LayerGroup>(null)
  const vehicle = useRef<L.CircleMarker | null>(null)
  const callbacks = useRef({ onSelect, onTrip, onRest })
  callbacks.current = { onSelect, onTrip, onRest }
  const night = workbench && getTheme() === 'dark'
  const lang = getLang()
  const recolor = night ? nightCountries : countryColor
  const focus = useRef<(overview?: boolean) => void>(() => {})
  focus.current = (overview = false) => {
    const view = map.current
    if (!view || !target.current?.clientWidth || !target.current.clientHeight) return
    const [paddingTopLeft, paddingBottomRight] = mapInsets(target.current, workbench)
    if (active && !overview) {
      const zoom = Math.max(view.getZoom(), 6)
      const offset = L.point(paddingTopLeft).subtract(L.point(paddingBottomRight)).divideBy(2)
      view.setView(view.unproject(view.project(point(active), zoom).subtract(offset), zoom), zoom, {animate: false})
      return
    }
    const bounds = trip?.stops.length && depot && !overview ? L.latLngBounds([point(depot), ...trip.stops.map(point),
      ...(road?.tramos.flatMap(t => t?.p ?? []) ?? [])]) : iberia
    view.fitBounds(bounds, {paddingTopLeft, paddingBottomRight, maxZoom:9, animate:false})
  }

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
    const observer = new ResizeObserver(() => { view.invalidateSize({pan: false}); focus.current() })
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
      L.marker(point(depot), {icon, title: t('Almacén central de Mataró')}).addTo(layer)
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
        tooltip.textContent = `${first.stop.city} · ${group.map(({number}) => t('parada {n}', {n: number})).join(', ')}`
        L.marker(point(first.stop), {icon, title: tooltip.textContent}).bindTooltip(tooltip).addTo(layer)
      }
      if (road) for (const event of restEvents(road)) {
        const sample = onRoad(road, event, event.f0)
        if (!sample) continue
        const daily = event.tipo === 'descanso'
        const label = `${restLabel(event)} · ${simulationTime(event.inicio)} – ${simulationTime(event.fin)}`
        const icon = L.divIcon({className: `rest-marker ${daily ? 'daily' : 'short'}`, html: daily ? 'D' : 'P',
          iconSize: [23,23], iconAnchor: [11,11]})
        L.marker(sample.position, {icon, title: label, alt: label}).bindTooltip(label)
          .on('click', () => callbacks.current.onRest?.(event.inicio)).addTo(layer)
      }
      return
    }
    const destinations = new Map<number, Order[]>()
    for (const o of orders) destinations.set(o.destination, [...(destinations.get(o.destination) ?? []), o])
    for (const entries of destinations.values()) {
      const stop = entries[0]
      const chosen = active?.destination === stop.destination
      const tooltip = document.createElement('div')
      tooltip.textContent = stop.city + ' · ' + t(entries.length === 1 ? '{n} pedido' : '{n} pedidos', {n: entries.length})
      L.circleMarker(point(stop), {radius: chosen ? 10 : entries.length > 1 ? 6 : 4.5, color: night && !chosen ? '#152b42' : '#fff',
        weight: chosen ? 2 : 1.25, fillColor: recolor[stop.country] ?? recolor.ES, fillOpacity: 0.95})
        .bindTooltip(tooltip, {direction: 'top'}).on('click', () => callbacks.current.onSelect(stop.id)).addTo(layer)
    }
  }, [orders, depot, active, trip, night, recolor, road, lang])

  useEffect(() => {
    routes.current?.clearLayers()
    if (!depot || !routes.current || !trips) return
    const layer = routes.current
    for (const [i, route] of trips.entries()) {
      if (trip && trip.id !== route.id) continue
      const selected = trip?.id === route.id
      const colors = night ? nightRoutes : palette
      const color = colors[i % colors.length]
      if (selected) {
        for (const segmento of road?.tramos ?? []) {
          if (!segmento) continue
          L.polyline(segmento.p, {color, weight: 4, opacity: .92, interactive: false}).addTo(layer)
        }
      } else {
        L.polyline([point(depot), ...route.stops.map(point), point(depot)], {color, weight: 2, opacity: .85, dashArray: '6 5'})
          .on('click', () => callbacks.current.onTrip?.(route.id)).addTo(layer)
      }
    }
  }, [depot, trips, trip, night, road])

  const playbackVisible = Boolean(playback)
  useEffect(() => {
    focus.current()
  }, [active, depot, trips, trip, playbackVisible, road])

  useEffect(() => {
    const view = map.current
    if (!view) return
    if (!playback) {
      vehicle.current?.remove()
      vehicle.current = null
    } else if (vehicle.current) {
      vehicle.current.setLatLng(playback)
    } else {
      vehicle.current = L.circleMarker(playback, {radius: 9, color: '#fff', weight: 3, fillColor: '#e8a75d', fillOpacity: 1}).addTo(view)
    }
  }, [playback])

  const shown = new Map<string, Set<number>>()
  for (const o of orders) {
    if (!shown.has(o.country)) shown.set(o.country, new Set())
    shown.get(o.country)?.add(o.destination)
  }
  return <section className="map-panel" aria-label={t('Mapa de distribución')}>
    <div className="map-surface" ref={target} />
    <div className="map-tools">
      <button title={t('Acercar')} aria-label={t('Acercar')} onClick={() => map.current?.zoomIn()}><Plus size={19}/></button>
      <button title={t('Alejar')} aria-label={t('Alejar')} onClick={() => map.current?.zoomOut()}><Minus size={19}/></button>
      <button title={t(trip ? 'Ver todas las rutas' : 'Ver área de reparto')} aria-label={t(trip ? 'Ver todas las rutas' : 'Ver área de reparto')}
        onClick={() => { if (trip) onTrip?.(undefined); else focus.current(true) }}><Crosshair size={17}/></button>
    </div>
    <div className="map-legend">
      {trip ? <span><i/> {t(roadLabels[roadStatus])}</span>
        : trips?.length ? <span><i className="dash"/> {t('Vista general de paradas')}</span>
        : Object.keys(countries).filter(id => shown.has(id)).map(id =>
          <span key={id}><i style={{background: recolor[id]}}/>{countryName(id)} <b>{numbers.format(shown.get(id)?.size ?? 0)}</b></span>)}
    </div>
  </section>
}
