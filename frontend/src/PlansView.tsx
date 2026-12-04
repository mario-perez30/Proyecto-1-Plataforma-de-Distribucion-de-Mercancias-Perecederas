import { ArrowLeft, ChevronLeft, ChevronRight, Pause, Play, RotateCcw, Route, Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Title, TripList, TripStops } from './components'
import { MapView } from './MapView'
import { algorithms, api, euros, numbers, when } from './types'
import type { Order, Playback, Point, Saved, Trip, Workspace } from './types'

function PlaybackControl({data, time, change}: {data: Playback; time: number; change: (time: number) => void}) {
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(3600)
  useEffect(() => {
    if (!playing) return
    const tick = window.setTimeout(() => {
      const next = Math.min(data.fin, time + speed * 80)
      change(next)
      if (next === data.fin) setPlaying(false)
    },80)
    return () => window.clearTimeout(tick)
  }, [playing, time, data.fin, speed, change])
  const event = data.eventos.find(e => time >= e.inicio && time < e.fin)
  const labels: Record<string,string> = {conduccion:'En carretera', pausa:'Pausa', descanso:'Descanso', carga:'Cargando', descarga:'Descargando'}
  return <div className="play-control">
    <strong>{event ? labels[event.tipo] ?? event.tipo : 'Viaje terminado'}</strong>
    <small>{when(time)} · {data.matricula} · {data.conductor}</small>
    <input aria-label="Tiempo de simulación" type="range" min={data.inicio} max={data.fin} step={60000} value={time}
      onChange={e => change(Number(e.target.value))}/>
    <div className="toolbar">
      <button className="btn btn-compact" onClick={() => { if (time === data.fin) change(data.inicio); setPlaying(!playing) }}>
        {playing ? <Pause size={15}/> : <Play size={15}/>} {playing ? 'Pausa' : 'Reproducir'}</button>
      <button className="btn btn-compact" aria-label="Reiniciar" onClick={() => {setPlaying(false);change(data.inicio)}}><RotateCcw size={15}/></button>
      <select aria-label="Velocidad" value={speed} onChange={e => setSpeed(Number(e.target.value))}>
        <option value="600">10 min/s</option><option value="3600">1 h/s</option><option value="14400">4 h/s</option>
      </select>
    </div>
  </div>
}

const plansPerPage = 10
const noOrders: Order[] = []
const dateLabel = new Intl.DateTimeFormat('es-ES', {day:'2-digit', month:'short', year:'numeric'})
const timeLabel = new Intl.DateTimeFormat('es-ES', {hour:'2-digit', minute:'2-digit'})
const searchable = (text: string) => text.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
const method = (plan: Saved) => algorithms[plan.algorithm] ?? plan.algorithm
const planLink = (id: number) => `#planes/${id}`

function PlanDate({value}: {value: string}) {
  const date = new Date(value)
  return <time dateTime={value}><b>{dateLabel.format(date)}</b><small>{timeLabel.format(date)}</small></time>
}

export function SavedView({depot, workspace, plan}: {depot: Point; workspace: Workspace; plan?: number}) {
  const [plans, setPlans] = useState<Saved[]>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    api<{plans: Saved[]}>('/plans', {signal:controller.signal})
      .then(({plans}) => setPlans([...plans].sort((a,b) => b.date.localeCompare(a.date) || b.id - a.id)))
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [retry])
  useEffect(() => { window.scrollTo(0, 0) }, [plan])

  const scenarios = new Map(workspace.scenarios.map(s => [s.IdEscenario, s.Nombre]))
  const current = plans?.find(p => p.id === plan)
  if (!plans) return <div className="page">
    <Title title="Planes guardados"/>
    <div className="content-card" role={error ? 'alert' : 'status'}>
      {error ? <>{error} <button className="btn btn-compact" onClick={() => {setError('');setRetry(n => n + 1)}}>Volver a intentar</button></>
        : 'Cargando planes…'}
    </div>
  </div>

  return <>
    <div hidden={plan !== undefined}><PlanDirectory plans={plans} scenarios={scenarios}/></div>
    {current && <PlanDetails key={current.id} depot={depot} current={current} scenario={scenarios.get(current.scenario)}
      cohort={plans.filter(p => p.scenario === current.scenario && p.cohort === current.cohort)}/>}
    {plan !== undefined && !current && <div className="page">
      <Title title="Plan no encontrado"><BackToPlans/></Title>
      <div className="content-card">El plan {plan} no está disponible en el historial.</div>
    </div>}
  </>
}

function PlanDirectory({plans, scenarios}: {plans: Saved[]; scenarios: Map<number, string>}) {
  const [query, setQuery] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(0)
  const search = searchable(query).trim()
  const planNumber = /^(?:plan\s*)?#?(\d+)$/.exec(search)?.[1]
  const terms = search.split(/\s+/).filter(Boolean)
  const matches = plans.filter(plan => {
    const day = plan.date.slice(0, 10)
    const text = searchable(`Plan ${plan.id} ${scenarios.get(plan.scenario) ?? ''} ${method(plan)} ${plan.vehicle}`)
    const matchesSearch = planNumber ? plan.id === Number(planNumber) : terms.every(term => text.includes(term))
    return (!from || day >= from) && (!to || day <= to) && matchesSearch
  })
  const start = page * plansPerPage
  const visible = matches.slice(start, start + plansPerPage)

  return <div className="page">
    <Title title="Planes guardados" description="Busca un plan para consultar sus viajes o comparar el resultado con otros del mismo lote."/>
    <section className="content-card plan-directory" aria-label="Historial de planes">
      <div className="plan-filters">
        <label className="form-field">Buscar plan<span className="search"><Search size={16}/>
          <input type="search" value={query} placeholder="Plan, escenario o método" onChange={e => {setQuery(e.target.value);setPage(0)}}/>
        </span></label>
        <label className="form-field">Desde<input type="date" value={from} max={to || undefined}
          onChange={e => {setFrom(e.target.value);setPage(0)}}/></label>
        <label className="form-field">Hasta<input type="date" value={to} min={from || undefined}
          onChange={e => {setTo(e.target.value);setPage(0)}}/></label>
        {(query || from || to) && <button className="btn btn-compact" onClick={() => {setQuery('');setFrom('');setTo('');setPage(0)}}>
          <X size={15}/> Limpiar filtros</button>}
      </div>
      {!visible.length ? <p className="list-empty" role="status">{plans.length ? 'No hay planes que coincidan con los filtros.' : 'Todavía no hay planes guardados.'}</p> : <>
        <div className="plan-columns plan-column-heading" aria-hidden="true">
          <span>Plan</span><span>Fecha de generación</span><span>Método y vehículo</span><span>Lote</span><span>Coste</span><span />
        </div>
        <ul className="plan-rows" aria-label="Planes guardados">
          {visible.map(plan => <li className="plan-columns plan-row" key={plan.id}>
            <div className="plan-id"><b>Plan {plan.id}</b><small>{scenarios.get(plan.scenario) ?? `Escenario ${plan.scenario}`}</small></div>
            <div className="plan-date"><PlanDate value={plan.date}/></div>
            <div className="plan-method"><b>{method(plan)}</b><small>{plan.vehicle}</small></div>
            <div className="plan-batch"><b>{numbers.format(plan.orders)} {plan.orders === 1 ? 'pedido' : 'pedidos'}</b>
              <small>{numbers.format(plan.trips)} {plan.trips === 1 ? 'viaje' : 'viajes'}</small></div>
            <div className="plan-cost"><b>{euros.format(plan.cost)}</b></div>
            <a className="btn btn-compact plan-open" href={planLink(plan.id)} aria-label={`Ver plan ${plan.id}`}>Ver plan<ChevronRight size={15}/></a>
          </li>)}
        </ul>
      </>}
      {matches.length > 0 && <div className="plan-pagination">
        <span role="status">{start + 1}–{start + visible.length} de {numbers.format(matches.length)} {matches.length === 1 ? 'plan' : 'planes'}</span>
        {matches.length > plansPerPage && <div>
          <button className="btn btn-compact" aria-label="Página anterior" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft size={17}/></button>
          <button className="btn btn-compact" aria-label="Página siguiente" disabled={start + plansPerPage >= matches.length} onClick={() => setPage(page + 1)}><ChevronRight size={17}/></button>
        </div>}
      </div>}
    </section>
  </div>
}

function BackToPlans() {
  return <a className="btn" href="#planes"><ArrowLeft size={17}/> Volver a planes</a>
}

function PlanDetails({depot, current, scenario, cohort}: {depot: Point; current: Saved; scenario?: string; cohort: Saved[]}) {
  const [selected, setSelected] = useState<number>()
  const [routes, setRoutes] = useState<Trip[]>()
  const [playback, setPlayback] = useState<Playback>()
  const [time, setTime] = useState(0)
  const [error, setError] = useState('')
  const [simulating, setSimulating] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    api<{routes: Trip[]}>('/plans/' + current.id,{signal:controller.signal}).then(r => setRoutes(r.routes))
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [current.id])
  const trip = routes?.find(r => r.id === selected)

  async function simulate() {
    if (!trip) return
    setSimulating(true); setError('')
    try {
      const data = await api<Playback>(`/plans/${current.id}/trips/${trip.id}/playback`)
      setPlayback(data); setTime(data.inicio); setMobileOpen(false)
    } catch (e) {setError((e as Error).message)} finally {setSimulating(false)}
  }
  function choose(id: number | undefined) { if (!simulating) {setSelected(id);setPlayback(undefined)} }

  const generated = new Date(current.date)
  return <>
    <div className="map-workbench saved-workbench" data-sheet={mobileOpen ? 'result' : undefined}>
      <MapView orders={noOrders} depot={depot} trips={routes} trip={trip} onSelect={() => {}} onTrip={choose}
        playback={vehiclePosition(playback, time)} workbench/>
      <div className="workbench-top" data-map-overlay="top">
        <Title title={`Plan ${current.id}`} description={`Generado el ${dateLabel.format(generated)} a las ${timeLabel.format(generated)} · ${method(current)}`}/>
        <div className="workbench-actions" role="group" aria-label="Acciones del plan"><BackToPlans/></div>
      </div>
      <section id="saved-trips" className="dispatch-panel workbench-panel result-float" data-map-overlay="right" aria-label="Viajes del plan">
        <div className="panel-header"><div className="panel-kicker">{scenario}</div>
          <h2>{trip ? `Camión ${trip.truck} · viaje ${trip.number}` : 'Resumen del reparto'}</h2>
          <p>{trip ? `${trip.stops.length} paradas · ${numbers.format(Math.round(trip.km))} km` : `${current.orders} pedidos · ${current.trips} viajes · ${euros.format(current.cost)}`}</p></div>
        <div className="panel-scroll" key={trip?.id ?? 'overview'}>{routes ? trip ? <TripStops trip={trip}/> : <TripList routes={routes} onSelect={choose}/>
          : !error && <p className="list-empty" role="status">Cargando viajes…</p>}
          {error && <div className="error" role="alert">{error}</div>}
        </div>
        {(!playback || trip) && <div className="panel-footer">
          {!playback && <button className="btn btn-primary full" disabled={!trip || simulating}
            onClick={simulate}><Play size={16}/>{simulating ? 'Preparando viaje…' : 'Simular viaje'}</button>}
          {trip && <button className="btn btn-text full" disabled={simulating} onClick={() => choose(undefined)}>Ver todos los viajes</button>}
        </div>}
      </section>
      {playback && <div className="workbench-playback" data-map-overlay="bottom">
        <PlaybackControl key={trip?.id} data={playback} time={time} change={setTime}/>
      </div>}
      <div className="workbench-dock" data-map-overlay="bottom">
        <button className="btn" aria-controls="saved-trips" aria-expanded={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)}>
          <Route size={17}/> {current.trips} viajes
        </button>
        <button className="btn" onClick={() => document.getElementById('comparar-lote')?.scrollIntoView()}>Comparar</button>
      </div>
    </div>
    <div className="page" id="comparar-lote"><section className="content-card">
      <h2 className="mb-3">Comparar este lote · {current.orders} pedidos</h2>
      <div className="table-wrap"><table>
        <thead><tr>{['Plan','Generado','Método','Camiones','Viajes','Coste','Ocupación','CO₂','Fuera de plazo'].map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{cohort.map(p => <tr key={p.id}><td>{p.id === current.id ? <b>Plan {p.id}</b>
          : <a className="text-button" href={planLink(p.id)}>Plan {p.id}</a>}</td>
          <td>{dateLabel.format(new Date(p.date))} · {timeLabel.format(new Date(p.date))}</td>
          <td>{method(p)}</td><td>{p.trucks}</td><td>{p.trips}</td><td>{euros.format(p.cost)}</td>
          <td>{p.utilization}%</td><td>{numbers.format(Math.round(p.emissions))} kg</td><td>{p.late ?? '—'}</td></tr>)}</tbody>
      </table></div>
    </section></div>
  </>
}

function vehiclePosition(playback: Playback | undefined, time: number): [number,number] | null {
  if (!playback) return null
  const event = playback.eventos.find(e => time >= e.inicio && time < e.fin)
  if (!event) return playback.puntos.at(-1) ?? null
  const [a,b] = [playback.puntos[event.tramo], playback.puntos[event.tramo + 1]]
  if (!a || !b) return a ?? playback.puntos[0]
  const proportion = event.f0 + (event.f1-event.f0)*(time-event.inicio)/Math.max(1,event.fin-event.inicio)
  return [a[0]+(b[0]-a[0])*proportion,a[1]+(b[1]-a[1])*proportion]
}
