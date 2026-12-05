import { useEffect, useState } from 'react'
import { api } from './types'
import type { DrivingEvent, Playback } from './types'

const clock = new Intl.DateTimeFormat('es-ES', {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit', timeZone:'UTC'})
export const simulationTime = (time: number) => clock.format(time)

export function useTripPlayback(url?: string) {
  const [result, setResult] = useState<{url: string; data?: Playback; error?: string}>()
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!url) return
    const controller = new AbortController()
    api<Playback>(url, {signal: controller.signal})
      .then(data => setResult({url, data}))
      .catch(e => { if (!controller.signal.aborted) setResult({url, error: e.message}) })
    return () => controller.abort()
  }, [url, attempt])
  const current = result?.url === url ? result : undefined
  return {data: current?.data, error: current?.error, loading: !!url && !current,
    retry: () => { setResult(undefined); setAttempt(n => n + 1) }}
}

export function onRoad(data: Playback, event: DrivingEvent, fraction: number) {
  const tramo = data.tramos[event.tramo]
  if (!tramo || tramo.p.length < 2) return null
  const progress = Math.max(0, Math.min(1, fraction))
  let low = 1, high = tramo.tf.length - 1
  while (low < high) {
    const pivot = Math.floor((low + high) / 2)
    if (progress < tramo.tf[pivot]) high = pivot
    else low = pivot + 1
  }
  const previous = low - 1
  const t = tramo.tf[low] - tramo.tf[previous]
  const weight = t > 0 ? (progress - tramo.tf[previous]) / t : 1
  const [a,b] = [tramo.p[previous], tramo.p[low]]
  const position: [number, number] = [a[0] + (b[0] - a[0]) * weight, a[1] + (b[1] - a[1]) * weight]
  return {position, speed: tramo.v[previous]}
}

export function playbackAt(data: Playback, time: number) {
  const event = data.eventos.find(e => time >= e.inicio && time < e.fin)
  if (!event) return {position: data.puntos.at(-1), speed: 0, event}
  const fraction = event.f0 + (event.f1 - event.f0) * (time - event.inicio) / Math.max(1, event.fin - event.inicio)
  const sample = onRoad(data, event, fraction)
  return {position: sample?.position, speed: event.tipo === 'conduccion' ? sample?.speed ?? 0 : 0, event}
}

export const restEvents = (data?: Playback) => data?.eventos.filter(e => e.tipo === 'pausa' || e.tipo === 'descanso') ?? []
export const restLabel = (event: DrivingEvent) => event.tipo === 'pausa' ? 'Pausa corta' : 'Descanso diario'

export function TripRoadDetails({road}: {road: ReturnType<typeof useTripPlayback>}) {
  if (road.loading) return <p className="list-empty" role="status">Cargando trazado y descansos…</p>
  const breaks = restEvents(road.data)
  return <section className="trip-rests" aria-label="Descansos previstos">
    {(road.error || (road.data && !road.data.carretera_completa)) && <div className="notice" role="status">
      <p>{road.error ?? 'Falta el trazado por carretera de algún tramo. Puedes volver a intentarlo.'}</p>
      <button className="text-button" onClick={road.retry}>Volver a intentar</button>
    </div>}
    {road.data && <><h3>Descansos previstos</h3>
      {breaks.length ? <><small>Ubicaciones estimadas sobre el trazado</small><ul>{breaks.map(event => <li key={event.inicio}>
        <b>{restLabel(event)}</b><small>{simulationTime(event.inicio)} – {simulationTime(event.fin)}</small>
      </li>)}</ul></> : <p>No hay descansos programados en este viaje.</p>}
    </>}
  </section>
}
