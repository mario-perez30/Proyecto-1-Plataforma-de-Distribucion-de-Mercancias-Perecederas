import { Activity, ArrowDownToLine, Box, CalendarClock, ChevronDown, ChevronRight, CircleCheck, ClipboardList,
  Compass, Database, MapPin, PanelsTopLeft, Route, SlidersHorizontal, Truck, Upload } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { CatalogView, ImportDialog, OrdersView, ScenarioDialog } from './views'
import { SavedView } from './PlansView'
import { MapView } from './MapView'
import { Dialog, matches, OrderSearch, Title, TripList, TripStops } from './components'
import { TripRoadDetails, useTripPlayback } from './tripPlayback'
import { algorithms, api, catalogsReady, countries, countryName, euros, formatHours, numbers, planGoals as goals, post, when } from './types'
import type { Draft, Workspace } from './types'
import { SettingsButton } from './Settings'
import { getLang, getTheme, plural, t } from './i18n'
import './styles.css'

type Screen = 'planificar' | 'pedidos' | 'planes' | 'datos'
const screens = [
  {id: 'planificar', title: 'Planificar', icon: Compass}, {id: 'pedidos', title: 'Pedidos', icon: ClipboardList},
  {id: 'planes', title: 'Planes guardados', icon: PanelsTopLeft}, {id: 'datos', title: 'Datos', icon: Database},
] as const
const current = (): Screen => screens.find(s => s.id === window.location.hash.slice(1).split('/')[0])?.id ?? 'planificar'
const currentPlan = () => {
  const match = /^#planes\/([1-9]\d*)$/.exec(window.location.hash)
  return match ? Number(match[1]) : undefined
}

function App() {
  const [screen, setScreen] = useState(current)
  const [workspace, setWorkspace] = useState<Workspace>()
  const [scenario, setScenario] = useState<number>()
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(true)
  const [problem, setProblem] = useState('')
  const [importing, setImporting] = useState(false)
  const [creatingScenario, setCreatingScenario] = useState(false)
  const [activePlan, setActivePlan] = useState(currentPlan)
  const [preferences, setPreferences] = useState(() => getLang() + getTheme())

  useEffect(() => {
    const change = () => { setScreen(current()); setActivePlan(currentPlan()) }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setProblem('')
    api<Workspace>('/workspace' + (scenario ? '?scenario=' + scenario : ''), {signal: controller.signal})
      .then(setWorkspace).catch(e => { if (!controller.signal.aborted) setProblem(e.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [scenario, refresh])

  const navigate = (next: Screen) => { setScreen(next); window.location.hash = next }
  const reload = () => setRefresh(n => n + 1)
  const openPlan = (id: number) => { window.location.hash = `planes/${id}` }
  const newScenario = () => setCreatingScenario(true)
  const connection = t(problem ? 'Sin conexión' : loading ? 'Cargando datos' : 'Datos conectados')
  return <div className="app-shell">
    <aside className="rail">
      <a className="rail-brand" href="#planificar" aria-label={t('RoutePulse, IA DELIVERY SL, inicio')} title="RoutePulse · IA DELIVERY SL">
        <span className="brand-sign"><Route size={23}/></span><strong>RoutePulse</strong>
      </a>
      <nav aria-label={t('Navegación principal')}>
        {screens.map(({id, icon: Icon, title}) =>
          <a key={id} href={'#' + id} title={t(title)} aria-label={t(title)} aria-current={screen === id ? 'page' : undefined}>
            <Icon size={20} strokeWidth={1.7}/><span>{t(title === 'Planes guardados' ? 'Planes' : title)}</span>
          </a>)}
      </nav>
      <div className="rail-bottom">
        <div className="rail-status" role="status" title={connection}>
          <i data-state={problem ? 'offline' : loading ? 'loading' : 'online'}/><span>{connection}</span>
        </div>
        <SettingsButton onChange={() => setPreferences(getLang() + getTheme())}/>
      </div>
    </aside>
    <div className="main-shell min-w-0" data-preferences={preferences}>
      <main>
        {problem ? <div className="empty-wide" role="alert"><h1>{t('No se pudo cargar el espacio de trabajo')}</h1><p>{problem}</p>
          <button className="btn btn-primary" onClick={reload}>{t('Volver a intentar')}</button></div>
          : !workspace ? <div className="empty-wide"><span className="spinner"/> {t('Cargando pedidos…')}</div>
          : <>
            <div className={screen === 'planificar' ? '' : 'hidden'}>
              <Planner key={workspace.scenario} workspace={workspace} loading={loading} onScenario={setScenario}
                onNewScenario={newScenario} onImport={() => setImporting(true)} onSaved={openPlan}/>
            </div>
            {screen === 'pedidos' && <OrdersView key={workspace.scenario} workspace={workspace} scenario={scenario ?? workspace.scenario}
              loading={loading || (scenario !== undefined && scenario !== workspace.scenario)} onScenario={setScenario}
              onNewScenario={newScenario} onImport={() => setImporting(true)}
              onRefresh={reload} onPlan={() => navigate('planificar')}/>}
            {screen === 'planes' && <SavedView depot={workspace.depot} workspace={workspace} plan={activePlan} />}
            {screen === 'datos' && <CatalogView workspace={workspace} onRefresh={reload}/>}
          </>}
      </main>
    </div>
    {importing && workspace && <ImportDialog workspace={workspace} close={() => setImporting(false)}
      onDone={id => { setScenario(id); reload(); setImporting(false); navigate('planificar') }}/>}
    {creatingScenario && <ScenarioDialog close={() => setCreatingScenario(false)}
      onCreated={id => {setScenario(id); setCreatingScenario(false)}}/>}
  </div>
}

function Planner({workspace, loading, onScenario, onNewScenario, onImport, onSaved}: {
  workspace: Workspace; loading: boolean; onScenario: (id: number) => void
  onNewScenario: () => void; onImport: () => void; onSaved: (id: number) => void
}) {
  const [query, setQuery] = useState('')
  const [country, setCountry] = useState('')
  const [active, setActive] = useState<number>()
  const [custom, setCustom] = useState(false)
  const [selection, setSelection] = useState<Set<number>>(new Set())
  const [vehicle, setVehicle] = useState(() => workspace.vehicles.find(v => v.TipoVehiculo.includes('40 t'))?.IdTipoVehiculo
    ?? workspace.vehicles[0]?.IdTipoVehiculo ?? 0)
  const [goal, setGoal] = useState<keyof typeof goals>('few')
  const [algorithm, setAlgorithm] = useState('flota')
  const [seconds, setSeconds] = useState(15)
  const [extra, setExtra] = useState(1)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [mobilePanel, setMobilePanel] = useState<'orders' | 'result' | null>(null)
  const [draft, setDraft] = useState<Draft>()
  const [tripId, setTripId] = useState<number>()
  const [saved, setSaved] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const pending = useMemo(() => workspace.orders.filter(o => o.status === 'Pendiente'), [workspace.orders])
  const picked = useMemo(() => custom ? pending.filter(o => selection.has(o.id)) : pending, [pending, custom, selection])
  const visible = (draft ? picked : pending).filter(o => (!country || o.country === country) && matches(o, query))
  const selectedOrder = picked.find(o => o.id === active)
  const trip = draft?.routes.find(r => r.id === tripId)
  const road = useTripPlayback(trip && draft ? `/drafts/${draft.draft}/trips/${trip.id}/playback` : undefined)
  const selectionCountries = new Set(picked.map(o => o.country))
  const firstPlan = !workspace.orders.length
  const update = () => {
    setError(''); setDraft(undefined); setTripId(undefined); setSaved(undefined)
    setMobilePanel(panel => panel === 'result' ? null : panel)
  }
  useEffect(() => { update() }, [workspace.orders])

  const chooseOrder = (id: number) => {
    setActive(id)
    if (!draft) {
      if (!visible.some(o => o.id === id)) { setCountry(''); setQuery('') }
      requestAnimationFrame(() => document.getElementById('order-' + id)?.scrollIntoView({block: 'nearest'}))
    }
  }
  const toggleOrder = (id: number) => {
    const next = new Set(selection)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setSelection(next)
    update()
  }
  async function calculate() {
    setBusy(true); update()
    try {
      const result = await api<Draft>('/calculate', post({scenario: workspace.scenario, vehicle,
        orders: custom ? picked.map(o => o.id) : null, algorithm: goal === 'few' ? algorithm : 'flota', seconds,
        extra: goal === 'early' ? extra : 0, refineArrival: goal === 'arrival'}))
      setDraft(result)
      setMobilePanel('result')
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function save() {
    if (!draft) return
    setSaving(true); setError('')
    try { setSaved((await api<{id: number}>('/plans', post({draft: draft.draft}))).id) }
    catch (e) { setError((e as Error).message) } finally { setSaving(false) }
  }

  const calculateButton = <button className="btn btn-primary full" disabled={busy || loading || !picked.length || !vehicle} onClick={calculate}>
    {busy ? <span className="spinner"/> : <Route size={18}/>} {t(busy ? 'Calculando rutas…' : 'Calcular rutas')}
  </button>
  const calculationStatus = busy && <div className="operation-status" role="status">
    <b>{plural(picked.length, 'Buscando un plan para {n} pedido', 'Buscando un plan para {n} pedidos', {n: numbers.format(picked.length)})}</b>
    <small>{t(goals[goal])}</small>
  </div>

  return <div className="map-workbench planner-workbench" data-sheet={mobilePanel ?? undefined}>
    <MapView orders={draft ? [] : picked} depot={workspace.depot} active={draft ? undefined : selectedOrder}
      trips={draft?.routes} trip={trip} road={road.data} roadStatus={road.status} onSelect={chooseOrder} onTrip={setTripId} workbench/>
    <div className="workbench-top" data-map-overlay="top">
      <Title title={t('Planificador de rutas')}/>
      <div className="workbench-actions" role="group" aria-label={t('Acciones de planificación')}>
        <div className="scenario-select"><span>{t('Escenario')}</span><select aria-label={t('Escenario')} value={workspace.scenario ?? ''}
          disabled={busy || saving || loading} onChange={e => {
            if (e.target.value === 'new') { e.currentTarget.value = String(workspace.scenario ?? ''); onNewScenario() }
            else onScenario(Number(e.target.value))
          }}>
          {workspace.scenario === null && <option value="" disabled>{t('Elige un escenario')}</option>}
          {workspace.scenarios.map(s => <option key={s.IdEscenario} value={s.IdEscenario}>{s.Nombre}</option>)}
          <option value="new">{t('+ Nuevo escenario')}</option>
        </select><ChevronDown size={16}/></div>
        {!firstPlan && <button className="btn workbench-import" aria-label={t('Importar pedidos')} title={t('Importar pedidos')}
          disabled={loading || !catalogsReady(workspace)} onClick={onImport}>
          <Upload size={17}/><span>{t('Importar pedidos')}</span>
        </button>}
      </div>
    </div>
    {firstPlan ? <FirstPlan workspace={workspace} loading={loading} onNewScenario={onNewScenario} onImport={onImport}/> : <>
    {draft && <section id="planner-result" className="dispatch-panel workbench-panel result-float" data-map-overlay="right" aria-label={t('Resultado de planificación')}>
      <div className="panel-header"><div className="panel-kicker"><Activity size={15}/> {t(trip ? 'TRAYECTO SELECCIONADO' : 'RESULTADO DEL REPARTO')}</div>
        <h2>{trip ? t('Camión {truck} · viaje {number}', {truck: trip.truck, number: trip.number}) : t(draft.valid
          ? draft.optimal ? (goal === 'arrival' ? 'Flota mínima demostrada' : 'Objetivo demostrado') : 'Mejor plan encontrado'
          : 'Revisa el resultado')}</h2>
        {trip ? <p>{plural(trip.stops.length, '{n} parada', '{n} paradas')} · {numbers.format(Math.round(trip.km))} km</p>
          : <p>{t('{covered} de {orders} pedidos previstos', {covered: numbers.format(draft.covered), orders: numbers.format(draft.orders)})} · {t(draft.road ? 'Distancias por carretera' : 'Distancias estimadas')}</p>}
      </div>
      <div className="panel-scroll" key={trip?.id ?? 'overview'}>
        {!trip && <>
          <div className="outcomes">
            <Metric icon={Truck} label={t('Camiones')} value={draft.trucks}/>
            <Metric icon={Route} label={t('Viajes')} value={draft.routes.length}/>
            <Metric icon={CircleCheck} label={t('Fuera de plazo')} value={draft.checks.late}/>
            <Metric icon={MapPin} label={t('Distancia')} value={numbers.format(Math.round(draft.km)) + ' km'}/>
          </div>
          {!draft.road && <p className="notice">{t('Sin datos de carretera para todo el lote. El plan usa distancias estimadas.')}</p>}
          <div className="pricing"><div><span>{t('Coste de reparto')}</span><strong>{euros.format(draft.cost)}</strong></div>
            <div><span>{t('Compra de la flota completa')}</span><b>{euros.format(draft.investment)}</b></div></div>
          {!draft.valid && <div className="notice" role="alert">
            {draft.checks.missing.length > 0 && <p>{t('Pedidos sin ruta: {list}', {list: draft.checks.missing.join(', ')})}</p>}
            {draft.checks.duplicates.length > 0 && <p>{t('Pedidos repetidos: {list}', {list: draft.checks.duplicates.join(', ')})}</p>}
            <p>{t('{overloaded} viajes sobrecargados · {early} cargas anticipadas · {late} entregas tardías', {overloaded: draft.checks.overloaded, early: draft.checks.early, late: draft.checks.late})}</p>
            {draft.routes.filter(r => r.reason).map(r => <p key={r.id}>{t('Camión {truck}, viaje {number}: {reason}', {truck: r.truck, number: r.number, reason: r.reason ?? ''})}</p>)}
          </div>}
          <details className="advanced"><summary>{t('Detalles del cálculo')} <ChevronDown size={15}/></summary>
            <p>{draft.guarantee ? t(draft.guarantee) : t('El cálculo muestra la mejor solución encontrada.')}</p>
            <p>{t(goal === 'arrival' ? goals.arrival : algorithms[draft.algorithm] ?? draft.algorithm)} · {draft.seconds.toFixed(1)} s · {numbers.format(Math.round(draft.emissions))} kg CO₂</p>
            <p>{t('Tiempo medio desde que el pedido está listo hasta su entrega: {hours}.', {hours: formatHours(draft.deliveryMeanHours)})}</p>
            <p>{t('Referencia de externalización: {cost}', {cost: euros.format(draft.external)})}</p>
          </details>
        </>}
        {trip ? <><TripStops trip={trip}/><TripRoadDetails road={road}/></> : <TripList routes={draft.routes} onSelect={id => {setTripId(id);setMobilePanel(null)}}/>}
      </div>
      <div className="panel-footer">
        {trip && <button className="btn btn-text full" onClick={() => setTripId(undefined)}>{t('Ver todos los viajes')}</button>}
        {error && <p className="error" role="alert">{error}</p>}
        {saved ? <button className="btn btn-primary full" onClick={() => onSaved(saved)}>{t('Abrir plan {id}', {id: saved})}</button>
          : <button className="btn btn-primary full" disabled={!draft.valid || saving} onClick={save}>
              <ArrowDownToLine size={17}/>{t(saving ? 'Guardando…' : 'Guardar planificación')}</button>}
        <button className="btn btn-text full" onClick={() => {update();setMobilePanel('orders')}} disabled={saving}>{t('Editar lote')}</button>
      </div>
    </section>}
    <section id="planner-orders" className="dispatch-panel orders-panel workbench-panel orders-float" data-map-overlay="left" aria-label={t('Lote de reparto')}>
      <div className="panel-header"><div className="panel-kicker"><Box size={15}/> {t('PEDIDOS POR ENTREGAR')}</div>
        <h2>{t('Lote de reparto')}</h2><p>{t(draft ? 'Pedidos incluidos en el cálculo.' : custom ? 'Selecciona los pedidos que quieres calcular.' : 'Todos los pedidos pendientes están incluidos.')}</p>
        <div className="batch-summary"><div><strong>{numbers.format(picked.length)}</strong><span> {t(picked.length === 1 ? 'pedido' : 'pedidos')}</span></div>
          <div><MapPin size={14}/>{plural(selectionCountries.size, '{n} país', '{n} países')}</div></div>
      </div>
      <dl className="batch-availability">
        <div><dt><CalendarClock size={14}/> {t('Próximo límite')}</dt><dd>{when(picked.find(o => o.deadline)?.deadline ?? null)}</dd></div>
        <div><dt><Truck size={14}/> {t('Vehículos disponibles')}</dt><dd>{numbers.format(workspace.available)}</dd></div>
      </dl>
      <div className="panel-filters">
        <OrderSearch value={query} change={setQuery}/>
        <div className="filter-line">
          <select aria-label={t('Filtrar por país')} value={country} onChange={e => setCountry(e.target.value)}>
            <option value="">{t('Todos los países')}</option>{Object.keys(countries).map(id => <option value={id} key={id}>{countryName(id)}</option>)}
          </select>
          {!draft && <button className="text-button" disabled={busy} onClick={() => {
            if (!custom) setSelection(new Set(pending.map(o => o.id)))
            setCustom(!custom); update()
          }}>{t(custom ? 'Usar todos' : 'Personalizar lote')}</button>}
        </div>
        {custom && !draft && <button className="text-button" disabled={busy} onClick={() => setSelection(new Set())}>{t('Quitar selección')}</button>}
      </div>
      <div className="order-list" aria-label={t('Pedidos pendientes')}>
        {visible.length === 0 && <div className="list-empty">{t(pending.length ? 'No hay coincidencias.' : 'No hay pedidos pendientes.')}
          {!pending.length && <button className="text-button" onClick={onImport}>{t('Importar pedidos')}</button>}</div>}
        {visible.map(o => <div className={'order-row' + (o.id === active ? ' active' : '')} key={o.id} id={'order-' + o.id}>
          {custom && !draft && <input type="checkbox" checked={selection.has(o.id)} disabled={busy} onChange={() => toggleOrder(o.id)}
            aria-label={t('Incluir pedido {id}', {id: o.id})}/>}
          <button className="order-name" disabled={!!draft} onClick={() => chooseOrder(o.id)}>
            <span><b>{o.city}</b><span className="country">{o.country}</span></span>
            <small>#{o.id} · {o.customer}</small>
          </button><div className="order-time"><b>{when(o.deadline)}</b><small>{t('{units} uds', {units: numbers.format(o.units)})}</small></div>
        </div>)}
      </div>
      {!draft && <div className="panel-footer">
        <button className="settings-trigger" aria-haspopup="dialog" disabled={busy || loading} onClick={() => setSettingsOpen(true)}>
          <span className="settings-icon"><SlidersHorizontal size={17}/></span>
          <span><b>{t('Objetivo y vehículo')}</b><small>{t(goals[goal])}</small></span>
          <ChevronRight className="settings-chevron" size={17}/>
        </button>
        {error && <p className="error" role="alert">{error}</p>}
        {calculationStatus}
        <div className="workbench-desktop-action">{calculateButton}</div>
      </div>}
    </section>
    <div className="workbench-dock" data-map-overlay="bottom">
      <button className="btn" aria-controls="planner-orders" aria-expanded={mobilePanel === 'orders'} onClick={() => setMobilePanel(mobilePanel === 'orders' ? null : 'orders')}>
        <Box size={17}/> {plural(picked.length, '{n} pedido', '{n} pedidos', {n: numbers.format(picked.length)})}
      </button>
      {draft ? <button className="btn btn-primary" aria-controls="planner-result" aria-expanded={mobilePanel === 'result'}
        onClick={() => setMobilePanel(mobilePanel === 'result' ? null : 'result')}><Activity size={17}/> {t('Resultado')}</button> : calculateButton}
    </div>
    {!draft && error && <p className="error workbench-mobile-error" role="alert">{error}</p>}
    {busy && mobilePanel !== 'orders' && <div className="workbench-mobile-status">{calculationStatus}</div>}
    {settingsOpen && <Dialog title={t('Objetivo y vehículo')} className="settings-dialog" close={() => setSettingsOpen(false)}>
      <div className="settings-fields">
        <label className="form-field">{t('Objetivo')}<select value={goal} onChange={e => setGoal(e.target.value as keyof typeof goals)}>
          {Object.entries(goals).map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}
        </select></label>
        {goal === 'arrival' && <p>{t('Busca primero una flota pequeña. Con esa flota, intenta reducir el tiempo medio desde que cada pedido está listo hasta su entrega.')}</p>}
        <label className="form-field">{t('Tipo de vehículo')}<select value={vehicle} onChange={e => setVehicle(Number(e.target.value))}>
          {workspace.vehicles.map(v => <option value={v.IdTipoVehiculo} key={v.IdTipoVehiculo}>{v.TipoVehiculo}</option>)}
        </select></label>
      </div>
      <details className="settings-advanced">
        <summary><SlidersHorizontal size={16}/> <span>{t('Opciones avanzadas')}</span> <ChevronDown className="settings-chevron" size={16}/></summary>
        <div className="settings-fields">
          {goal === 'early' ? <label className="form-field">{t('Camiones adicionales')}<input type="number" min={1} max={10} value={extra}
            onChange={e => setExtra(Number(e.target.value))}/></label>
            : goal === 'few' && <label className="form-field">{t('Algoritmo')}<select value={algorithm} onChange={e => setAlgorithm(e.target.value)}>
              {Object.entries(algorithms).map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}</select></label>}
          <label className="form-field">{t('Tiempo de búsqueda (s)')}<input type="number" min={5} max={300} value={seconds}
            onChange={e => setSeconds(Number(e.target.value))}/></label>
        </div>
      </details>
      <form method="dialog" className="settings-actions"><button className="btn btn-primary">{t('Listo')}</button></form>
    </Dialog>}
    </>}
  </div>
}

function FirstPlan({workspace, loading, onNewScenario, onImport}: {
  workspace: Workspace; loading: boolean; onNewScenario: () => void; onImport: () => void
}) {
  const ready = catalogsReady(workspace)
  const missing = [
    !workspace.catalogs.clients && t('clientes'), !workspace.catalogs.destinations && t('destinos'),
    !workspace.catalogs.products && t('productos'),
  ].filter(Boolean).join(', ')
  return <section className="dispatch-panel workbench-panel onboarding-panel" data-map-overlay="left" aria-label={t('Primer reparto')}>
    <div className="panel-header">
      <div className="panel-kicker"><Compass size={16}/> {t('PRIMER REPARTO')}</div>
      <h2>{t('Planifica tu primer reparto')}</h2>
      <p>{t('Prepara tus datos, añade los pedidos y calcula sus rutas desde el almacén de {city}.', {city: workspace.depot.city})}</p>
    </div>
    <ol className="onboarding-steps">
      <li><span className="onboarding-step">{ready ? <CircleCheck size={19}/> : '1'}</span><div>
        <b>{t('Prepara los catálogos')}</b><p>{ready ? t('Clientes, destinos y productos disponibles.') : t('Faltan datos de {missing}.', {missing})}</p>
        {!ready && <a className="btn btn-primary" href="#datos"><Database size={16}/> {t('Abrir Datos')}</a>}
      </div></li>
      <li><span className="onboarding-step">2</span><div>
        <b>{t('Carga tus pedidos')}</b><p>{t('Descarga la plantilla de pedidos y usa los códigos de tus catálogos.')}</p>
        {ready && (workspace.scenario === null
          ? <button className="btn btn-primary" disabled={loading} onClick={onNewScenario}>{t('Nuevo escenario')}</button>
          : <button className="btn btn-primary" disabled={loading} onClick={onImport}><Upload size={16}/> {t('Importar pedidos')}</button>)}
      </div></li>
      <li><span className="onboarding-step">3</span><div>
        <b>{t('Calcula y guarda tus rutas')}</b><p>{t('Al importar los pedidos podrás calcular un plan y guardarlo en Planes.')}</p>
      </div></li>
    </ol>
  </section>
}

function Metric({icon: Icon, value, label}: {icon: typeof Truck; value: number | string; label: string}) {
  return <div className="metric"><Icon size={16}/><strong>{value}</strong><span>{label}</span></div>
}

createRoot(document.getElementById('root')!).render(<App/>)
