import { ArrowLeft, ChevronRight, Pause, Play, RotateCcw, Route, Search, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Dialog, Pagination, Title, TripList, TripStops } from './components'
import { MapView } from './MapView'
import { playbackAt, simulationTime, TripRoadDetails, useTripPlayback } from './tripPlayback'
import { algorithms, api, dateFormat, euros, formatHours, numbers, planGoals } from './types'
import { plural, t } from './i18n'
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
  const {event, speed: kmh} = playbackAt(data, time)
  const labels: Record<string, string> = {
    conduccion: t('En carretera'), pausa: t('Pausa corta'), descanso: t('Descanso diario'),
    carga: t('Cargando'), descarga: t('Descargando'), espera: t('Esperando la apertura del destino'),
  }
  return <div className="play-control">
    <strong>{event ? labels[event.tipo] ?? event.tipo : t('Viaje terminado')} · {numbers.format(Math.round(kmh))} km/h</strong>
    <small>{simulationTime(time)} · {data.matricula} · {data.conductor}</small>
    <input aria-label={t('Tiempo de simulación')} type="range" min={data.inicio} max={data.fin} step={60000} value={time}
      onChange={e => change(Number(e.target.value))}/>
    <div className="toolbar">
      <button className="btn btn-compact" onClick={() => { if (time === data.fin) change(data.inicio); setPlaying(!playing) }}>
        {playing ? <Pause size={15}/> : <Play size={15}/>} {t(playing ? 'Pausa' : 'Reproducir')}</button>
      <button className="btn btn-compact" aria-label={t('Reiniciar')} onClick={() => {setPlaying(false);change(data.inicio)}}><RotateCcw size={15}/></button>
      <select aria-label={t('Ritmo de reproducción')} value={speed} onChange={e => setSpeed(Number(e.target.value))}>
        <option value="600">10 min/s</option><option value="3600">1 h/s</option><option value="14400">4 h/s</option>
      </select>
    </div>
  </div>
}

const plansPerPage = 10
const noOrders: Order[] = []
const dateLabel = {format: (date: Date) => dateFormat('planDate', {day:'2-digit', month:'short', year:'numeric'}).format(date)}
const timeLabel = {format: (date: Date) => dateFormat('planTime', {hour:'2-digit', minute:'2-digit'}).format(date)}
const searchable = (text: string) => text.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
const method = (plan: Saved) => t(algorithms[plan.algorithm] ?? plan.algorithm)
const objective = (plan: Saved) => plan.goal === 'cost' ? t('Menos camiones y menor coste')
  : plan.goal ? t(planGoals[plan.goal]) : method(plan)
const meanDelivery = (plan: Saved) => plan.deliveryMeanHours === null ? '—' : formatHours(plan.deliveryMeanHours)
const trucks = (count: number) => plural(count, '{n} camión', '{n} camiones', {n: numbers.format(count)})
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
    <Title title={t('Planes guardados')}/>
    <div className="content-card" role={error ? 'alert' : 'status'}>
      {error ? <>{error} <button className="btn btn-compact" onClick={() => {setError('');setRetry(n => n + 1)}}>{t('Volver a intentar')}</button></>
        : t('Cargando planes…')}
    </div>
  </div>

  return <>
    <div hidden={plan !== undefined}><PlanDirectory plans={plans} scenarios={scenarios}/></div>
    {current && <PlanDetails key={current.id} depot={depot} current={current} scenario={scenarios.get(current.scenario)}
      cohort={plans.filter(p => p.scenario === current.scenario && p.cohort === current.cohort)}
      onDeleted={() => {setPlans(plans.filter(p => p.id !== current.id));window.location.hash = 'planes'}}/>}
    {plan !== undefined && !current && <div className="page">
      <Title title={t('Plan no encontrado')}><BackToPlans/></Title>
      <div className="content-card">{t('El plan {id} no está disponible en el historial.', {id: plan})}</div>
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
    const text = searchable(`Plan ${plan.id} ${scenarios.get(plan.scenario) ?? ''} ${objective(plan)} ${method(plan)} ${plan.vehicle}`)
    const matchesSearch = planNumber ? plan.id === Number(planNumber) : terms.every(term => text.includes(term))
    return (!from || day >= from) && (!to || day <= to) && matchesSearch
  })
  const currentPage = Math.min(page, Math.max(0, Math.ceil(matches.length / plansPerPage) - 1))
  const start = currentPage * plansPerPage
  const visible = matches.slice(start, start + plansPerPage)

  return <div className="page">
    <Title title={t('Planes guardados')} description={t('Busca un plan para consultar sus viajes o comparar el resultado con otros del mismo lote.')}/>
    <section className="content-card plan-directory" aria-label={t('Historial de planes')}>
      <div className="plan-filters">
        <label className="form-field">{t('Buscar plan')}<span className="search"><Search size={16}/>
          <input type="search" value={query} placeholder={t('Plan, escenario, objetivo o método')} onChange={e => {setQuery(e.target.value);setPage(0)}}/>
        </span></label>
        <label className="form-field">{t('Desde')}<input type="date" value={from} max={to || undefined}
          onChange={e => {setFrom(e.target.value);setPage(0)}}/></label>
        <label className="form-field">{t('Hasta')}<input type="date" value={to} min={from || undefined}
          onChange={e => {setTo(e.target.value);setPage(0)}}/></label>
        {(query || from || to) && <button className="btn btn-compact" onClick={() => {setQuery('');setFrom('');setTo('');setPage(0)}}>
          <X size={15}/> {t('Limpiar filtros')}</button>}
      </div>
      {!visible.length ? <p className="list-empty" role="status">{t(plans.length ? 'No hay planes que coincidan con los filtros.' : 'Todavía no hay planes guardados.')}</p> : <>
        <div className="plan-columns plan-column-heading" aria-hidden="true">
          <span>{t('Plan')}</span><span>{t('Fecha de generación')}</span><span>{t('Objetivo y vehículo')}</span><span>{t('Lote y flota')}</span><span>{t('Entrega media y coste')}</span><span />
        </div>
        <ul className="plan-rows" aria-label={t('Planes guardados')}>
          {visible.map(plan => <li className="plan-columns plan-row" key={plan.id}>
            <div className="plan-id"><b>{t('Plan {id}', {id: plan.id})}</b><small>{scenarios.get(plan.scenario) ?? t('Escenario {id}', {id: plan.scenario})}</small></div>
            <div className="plan-date"><PlanDate value={plan.date}/></div>
            <div className="plan-method"><b>{objective(plan)}</b>
              <small>{objective(plan) === method(plan) ? plan.vehicle : `${method(plan)} · ${plan.vehicle}`}</small></div>
            <div className="plan-batch"><b>{plural(plan.orders, '{n} pedido', '{n} pedidos', {n: numbers.format(plan.orders)})}</b>
              <small>{trucks(plan.trucks)} · {plural(plan.trips, '{n} viaje', '{n} viajes', {n: numbers.format(plan.trips)})}</small></div>
            <div className="plan-cost"><small className="plan-mobile-label">{t('Entrega media')}</small>
              <b title={t('Tiempo medio desde que el pedido está listo hasta su entrega')}>{meanDelivery(plan)}</b>
              <small>{euros.format(plan.cost)}</small></div>
            <a className="btn btn-compact plan-open" href={planLink(plan.id)} aria-label={t('Ver plan {id}', {id: plan.id})}>{t('Ver plan')}<ChevronRight size={15}/></a>
          </li>)}
        </ul>
      </>}
      {matches.length > 0 && <Pagination page={currentPage + 1} size={plansPerPage} total={matches.length}
        onPage={next => setPage(next - 1)} singular="plan" plural="planes"/>}
    </section>
  </div>
}

function BackToPlans() {
  return <a className="btn" href="#planes"><ArrowLeft size={17}/> {t('Volver a planes')}</a>
}

function PlanDetails({depot, current, scenario, cohort, onDeleted}: {
  depot: Point; current: Saved; scenario?: string; cohort: Saved[]; onDeleted: () => void
}) {
  const [selected, setSelected] = useState<number>()
  const [routes, setRoutes] = useState<Trip[]>()
  const [running, setRunning] = useState(false)
  const [time, setTime] = useState(0)
  const [error, setError] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    api<{routes: Trip[]}>('/plans/' + current.id,{signal:controller.signal}).then(r => setRoutes(r.routes))
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [current.id])
  const trip = routes?.find(r => r.id === selected)
  const road = useTripPlayback(trip ? `/plans/${current.id}/trips/${trip.id}/playback` : undefined)
  const playback = running ? road.data : undefined

  function simulate() {
    if (!road.data?.carretera_completa) return
    setTime(road.data.inicio); setRunning(true); setMobileOpen(false)
  }
  async function deletePlan() {
    setDeleting(true); setDeleteError('')
    try {
      await api(`/plans/${current.id}`, {method:'DELETE'})
      onDeleted()
    } catch (e) {setDeleteError((e as Error).message)} finally {setDeleting(false)}
  }
  function choose(id: number | undefined) {setSelected(id);setRunning(false)}

  const generated = new Date(current.date)
  return <>
    <div className="map-workbench saved-workbench" data-sheet={mobileOpen ? 'result' : undefined}>
      <MapView orders={noOrders} depot={depot} trips={routes} trip={trip} onSelect={() => {}} onTrip={choose}
        road={road.data} roadStatus={road.status} onRest={value => {if (road.data?.carretera_completa) {simulate();setTime(value)}}}
        playback={playback ? playbackAt(playback, time).position : undefined} workbench/>
      <div className="workbench-top" data-map-overlay="top">
        <Title title={t('Plan {id}', {id: current.id})} description={t('Generado el {date} a las {time} · {goal}', {date: dateLabel.format(generated), time: timeLabel.format(generated), goal: objective(current)})}/>
        <div className="workbench-actions" role="group" aria-label={t('Acciones del plan')}><BackToPlans/>
          <button className="btn delete-plan" aria-label={t('Eliminar plan')} title={t('Eliminar plan')} onClick={() => {setDeleteError('');setConfirmDelete(true)}}>
            <Trash2 size={16}/><span>{t('Eliminar plan')}</span>
          </button>
        </div>
      </div>
      <section id="saved-trips" className="dispatch-panel workbench-panel result-float" data-map-overlay="right" aria-label={t('Viajes del plan')}>
        <div className="panel-header"><div className="panel-kicker">{scenario}</div>
          <h2>{trip ? t('Camión {truck} · viaje {number}', {truck: trip.truck, number: trip.number}) : t('Resumen del reparto')}</h2>
          <p>{trip ? `${plural(trip.stops.length, '{n} parada', '{n} paradas')} · ${numbers.format(Math.round(trip.km))} km`
            : `${plural(current.orders, '{n} pedido', '{n} pedidos')} · ${plural(current.trips, '{n} viaje', '{n} viajes')} · ${euros.format(current.cost)}`}</p></div>
        <div className="panel-scroll" key={trip?.id ?? 'overview'}>{routes ? trip ? <>
          <p className="trip-driver"><small>{t('Conductor')}</small><b>{trip.driver ?? t('Sin asignar')}</b><small>{trip.plate ?? t('Sin matrícula asignada')}</small></p>
          <TripStops trip={trip}/><TripRoadDetails road={road}/>
        </> : <TripList routes={routes} onSelect={choose}/>
          : !error && <p className="list-empty" role="status">{t('Cargando viajes…')}</p>}
          {error && <div className="error" role="alert">{error}</div>}
        </div>
        {(!playback || trip) && <div className="panel-footer">
          {!playback && <button className="btn btn-primary full" disabled={!road.data?.carretera_completa}
            onClick={simulate}><Play size={16}/>{t(road.loading ? 'Cargando trazado…' : 'Simular viaje')}</button>}
          {trip && <button className="btn btn-text full" onClick={() => choose(undefined)}>{t('Ver todos los viajes')}</button>}
        </div>}
      </section>
      {playback && <div className="workbench-playback" data-map-overlay="bottom">
        <PlaybackControl key={trip?.id} data={playback} time={time} change={setTime}/>
      </div>}
      <div className="workbench-dock" data-map-overlay="bottom">
        <button className="btn" aria-controls="saved-trips" aria-expanded={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)}>
          <Route size={17}/> {plural(current.trips, '{n} viaje', '{n} viajes')}
        </button>
        <button className="btn" onClick={() => document.getElementById('comparar-lote')?.scrollIntoView()}>{t('Comparar')}</button>
      </div>
    </div>
    <div className="page" id="comparar-lote"><section className="content-card">
      <h2 className="mb-1">{t('Comparar este lote')} · {plural(current.orders, '{n} pedido', '{n} pedidos')}</h2>
      <p className="comparison-note">{t('La entrega media se mide desde que cada pedido está listo. La diferencia se calcula respecto al plan {id}.', {id: current.id})}</p>
      <div className="table-wrap"><table>
        <thead><tr>{['Plan','Generado','Objetivo','Camiones','Viajes','Entrega media','Coste','Ocupación','CO₂','Fuera de plazo'].map(h => <th key={h}>{t(h)}</th>)}</tr></thead>
        <tbody>{cohort.map(p => <tr key={p.id}><td>{p.id === current.id ? <b>{t('Plan {id}', {id: p.id})}</b>
          : <a className="text-button" href={planLink(p.id)}>{t('Plan {id}', {id: p.id})}</a>}</td>
          <td>{dateLabel.format(new Date(p.date))} · {timeLabel.format(new Date(p.date))}</td>
          <td>{objective(p)}{objective(p) !== method(p) && <small className="delivery-delta">{method(p)}</small>}</td>
          <td>{p.trucks}</td><td>{p.trips}</td><td><DeliveryComparison plan={p} baseline={current}/></td><td>{euros.format(p.cost)}</td>
          <td>{p.utilization}%</td><td>{numbers.format(Math.round(p.emissions))} kg</td><td>{p.late ?? '—'}</td></tr>)}</tbody>
      </table></div>
    </section></div>
    {confirmDelete && <Dialog title={t('Eliminar plan {id}', {id: current.id})} close={() => setConfirmDelete(false)}>
      <p>{t('Se eliminarán el plan, sus viajes y sus paradas. Los pedidos seguirán en el escenario.')}</p>
      {deleteError && <p className="error" role="alert">{deleteError}</p>}
      <form method="dialog" className="settings-actions gap-2"><button className="btn" disabled={deleting}>{t('Cancelar')}</button>
        <button type="button" className="btn btn-danger" onClick={deletePlan} disabled={deleting}>
        {t(deleting ? 'Eliminando…' : 'Eliminar plan')}
      </button></form>
    </Dialog>}
  </>
}

function DeliveryComparison({plan, baseline}: {plan: Saved; baseline: Saved}) {
  const delta = plan.deliveryMeanHours === null || baseline.deliveryMeanHours === null
    ? null : plan.deliveryMeanHours - baseline.deliveryMeanHours
  return <>{meanDelivery(plan)}{plan.id !== baseline.id && delta !== null && <small className="delivery-delta">
    {Math.abs(delta) < .05 ? t('Sin diferencia') : t(delta < 0 ? '{hours} antes' : '{hours} después', {hours: formatHours(Math.abs(delta))})}
  </small>}</>
}
