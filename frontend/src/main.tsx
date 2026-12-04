import { Activity, ArrowDownToLine, Box, CalendarClock, ChevronDown, ChevronRight, CircleCheck, ClipboardList,
  Compass, Database, MapPin, PanelsTopLeft, Route, SlidersHorizontal, Truck, Upload } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { DataView, ImportDialog } from './views'
import { SavedView } from './PlansView'
import { MapView } from './MapView'
import { Dialog, matches, OrderSearch, Title, TripList } from './components'
import { algorithms, api, countries, euros, numbers, post, when } from './types'
import type { Draft, Workspace } from './types'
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
  const [activePlan, setActivePlan] = useState(currentPlan)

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
  return <div className="app-shell">
    <aside className="rail">
      <a className="brand-sign" href="#planificar" aria-label="RoutePulse, inicio"><Route size={23}/></a>
      <nav aria-label="Navegación principal">
        {screens.map(({id, icon: Icon, title}) =>
          <a key={id} href={'#' + id} title={title} aria-label={title} aria-current={screen === id ? 'page' : undefined}>
            <Icon size={20} strokeWidth={1.7}/><span>{title === 'Planes guardados' ? 'Planes' : title}</span>
          </a>)}
      </nav>
      <div className="rail-footer" title="IA DELIVERY SL">IA</div>
    </aside>
    <div className="main-shell min-w-0">
      <header className="topbar">
        <div className="brand-text"><strong>RoutePulse</strong><span /> <small>IA DELIVERY SL</small></div>
        <div className="top-actions">
          <span className="online"><i className={problem ? 'offline' : ''}/>{problem ? 'Sin conexión' : loading ? 'Cargando datos' : 'Datos conectados'}</span>
          {workspace && <button className="btn btn-compact" onClick={() => setImporting(true)}><Upload size={15}/> Importar pedidos</button>}
        </div>
      </header>
      <main>
        {problem ? <div className="empty-wide" role="alert"><h1>No se pudo cargar el espacio de trabajo</h1><p>{problem}</p>
          <button className="btn btn-primary" onClick={reload}>Volver a intentar</button></div>
          : !workspace ? <div className="empty-wide"><span className="spinner"/> Cargando pedidos…</div>
          : <>
            <div className={screen === 'planificar' ? '' : 'hidden'}>
              <Planner key={workspace.scenario} workspace={workspace} loading={loading} onScenario={setScenario}
                onImport={() => setImporting(true)} onSaved={openPlan}/>
            </div>
            {screen === 'pedidos' && <DataView workspace={workspace} kind="orders" onImport={() => setImporting(true)}
              onRefresh={reload} onPlan={() => navigate('planificar')}/>}
            {screen === 'planes' && <SavedView depot={workspace.depot} workspace={workspace} plan={activePlan} />}
            {screen === 'datos' && <DataView workspace={workspace} kind="catalog" onImport={() => setImporting(true)}
              onRefresh={reload} onPlan={() => navigate('planificar')}/>}
          </>}
      </main>
    </div>
    {importing && workspace && <ImportDialog workspace={workspace} close={() => setImporting(false)}
      onDone={id => { setScenario(id); reload(); setImporting(false); navigate('planificar') }}/>}
  </div>
}

function Planner({workspace, loading, onScenario, onImport, onSaved}: {
  workspace: Workspace; loading: boolean; onScenario: (id: number) => void; onImport: () => void; onSaved: (id: number) => void
}) {
  const [query, setQuery] = useState('')
  const [country, setCountry] = useState('')
  const [active, setActive] = useState<number>()
  const [custom, setCustom] = useState(false)
  const [selection, setSelection] = useState<Set<number>>(new Set())
  const [vehicle, setVehicle] = useState(() => workspace.vehicles.find(v => v.TipoVehiculo.includes('40 t'))?.IdTipoVehiculo
    ?? workspace.vehicles[0]?.IdTipoVehiculo ?? 0)
  const [goal, setGoal] = useState('few')
  const [algorithm, setAlgorithm] = useState('flota')
  const [seconds, setSeconds] = useState(15)
  const [extra, setExtra] = useState(1)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [draft, setDraft] = useState<Draft>()
  const [tripId, setTripId] = useState<number>()
  const [saved, setSaved] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const pending = useMemo(() => workspace.orders.filter(o => o.status === 'Pendiente'), [workspace.orders])
  const picked = useMemo(() => custom ? pending.filter(o => selection.has(o.id)) : pending, [pending, custom, selection])
  const visible = pending.filter(o => (!country || o.country === country) && matches(o, query))
  const selectedOrder = picked.find(o => o.id === active)
  const trip = draft?.routes.find(r => r.id === tripId)
  const selectionCountries = new Set(picked.map(o => o.country))
  const update = () => { setError(''); setDraft(undefined); setTripId(undefined); setSaved(undefined) }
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
        orders: custom ? picked.map(o => o.id) : null, algorithm: goal === 'early' ? 'flota' : algorithm, seconds,
        extra: goal === 'early' ? extra : 0}))
      setDraft(result)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function save() {
    if (!draft) return
    setSaving(true); setError('')
    try { setSaved((await api<{id: number}>('/plans', post({draft: draft.draft}))).id) }
    catch (e) { setError((e as Error).message) } finally { setSaving(false) }
  }

  return <div className="page dispatch">
    <Title title="Planificador de rutas"
      description="Elige el lote, calcula las rutas y revisa cómo se reparte cada pedido.">
      <div className="scenario-select"><span>Escenario</span><select aria-label="Escenario" value={workspace.scenario}
        disabled={busy || saving || loading} onChange={e => onScenario(Number(e.target.value))}>
        {workspace.scenarios.map(s => <option key={s.IdEscenario} value={s.IdEscenario}>{s.Nombre}</option>)}
      </select><ChevronDown size={16}/></div>
    </Title>
    <div className="dispatch-grid planner-grid">
      <section className={draft ? 'dispatch-panel' : 'dispatch-panel orders-panel'} aria-label={draft ? 'Resultado de planificación' : 'Lote de reparto'}>
        {draft ? <>
          <div className="panel-header"><div className="panel-kicker"><Activity size={15}/> RESULTADO DEL REPARTO</div>
            <h2>{draft.valid ? draft.optimal ? 'Objetivo demostrado' : 'Mejor plan encontrado' : 'Revisa el resultado'}</h2>
            <p>{numbers.format(draft.covered)} de {numbers.format(draft.orders)} pedidos previstos · {draft.road ? 'Distancias por carretera' : 'Distancias estimadas'}</p>
          </div>
          <div className="panel-scroll">
            <div className="outcomes">
              <Metric icon={Truck} label="Camiones" value={draft.trucks}/>
              <Metric icon={Route} label="Viajes" value={draft.routes.length}/>
              <Metric icon={CircleCheck} label="Fuera de plazo" value={draft.checks.late}/>
              <Metric icon={MapPin} label="Distancia" value={numbers.format(Math.round(draft.km)) + ' km'}/>
            </div>
            <div className="pricing"><div><span>Coste de reparto</span><strong>{euros.format(draft.cost)}</strong></div>
              <div><span>Compra de la flota completa</span><b>{euros.format(draft.investment)}</b></div></div>
            {!draft.valid && <div className="notice" role="alert">
              {draft.checks.missing.length > 0 && <p>Pedidos sin ruta: {draft.checks.missing.join(', ')}</p>}
              {draft.checks.duplicates.length > 0 && <p>Pedidos repetidos: {draft.checks.duplicates.join(', ')}</p>}
              <p>{draft.checks.overloaded} viajes sobrecargados · {draft.checks.early} cargas anticipadas · {draft.checks.late} entregas tardías</p>
              {draft.routes.filter(r => r.reason).map(r => <p key={r.id}>Camión {r.truck}, viaje {r.number}: {r.reason}</p>)}
            </div>}
            <details className="advanced"><summary>Detalles del cálculo <ChevronDown size={15}/></summary>
              <p>{draft.guarantee || 'El cálculo muestra la mejor solución encontrada.'}</p>
              <p>{algorithms[draft.algorithm]} · {draft.seconds.toFixed(1)} s · {numbers.format(Math.round(draft.emissions))} kg CO₂</p>
              <p>Referencia de externalización: {euros.format(draft.external)}</p>
            </details>
            <TripList routes={draft.routes} selected={trip} onSelect={setTripId}/>
          </div>
          <div className="panel-footer">
            {error && <p className="error" role="alert">{error}</p>}
            {saved ? <button className="btn btn-primary full mobile-cta" onClick={() => onSaved(saved)}>Abrir plan {saved}</button>
              : <button className="btn btn-primary full mobile-cta" disabled={!draft.valid || saving} onClick={save}>
                  <ArrowDownToLine size={17}/>{saving ? 'Guardando…' : 'Guardar planificación'}</button>}
            <button className="btn btn-text full" onClick={update} disabled={saving}>Editar lote</button>
          </div>
        </> : <>
          <div className="panel-header"><div className="panel-kicker"><Box size={15}/> PEDIDOS POR ENTREGAR</div>
            <h2>Lote de reparto</h2><p>{custom ? 'Selecciona los pedidos que quieres calcular.' : 'Todos los pedidos pendientes están incluidos.'}</p>
            <div className="batch-summary"><div><strong>{numbers.format(picked.length)}</strong><span> pedidos</span></div>
              <div><MapPin size={14}/>{selectionCountries.size} {selectionCountries.size === 1 ? 'país' : 'países'}</div></div>
          </div>
          <div className="panel-filters">
            <OrderSearch value={query} change={setQuery}/>
            <div className="filter-line">
              <select aria-label="Filtrar por país" value={country} onChange={e => setCountry(e.target.value)}>
                <option value="">Todos los países</option>{Object.entries(countries).map(([id, name]) => <option value={id} key={id}>{name}</option>)}
              </select>
              <button className="text-button" disabled={busy} onClick={() => {
                if (!custom) setSelection(new Set(pending.map(o => o.id)))
                setCustom(!custom); update()
              }}>{custom ? 'Usar todos' : 'Personalizar lote'}</button>
            </div>
            {custom && <button className="text-button" disabled={busy} onClick={() => setSelection(new Set())}>Quitar selección</button>}
          </div>
          <div className="order-list" aria-label="Pedidos pendientes">
            {visible.length === 0 && <div className="list-empty">{pending.length ? 'No hay coincidencias.' : 'No hay pedidos pendientes.'}
              {!pending.length && <button className="text-button" onClick={onImport}>Importar pedidos</button>}</div>}
            {visible.map(o => <div className={'order-row' + (o.id === active ? ' active' : '')} key={o.id} id={'order-' + o.id}>
              {custom && <input type="checkbox" checked={selection.has(o.id)} disabled={busy} onChange={() => toggleOrder(o.id)}
                aria-label={'Incluir pedido ' + o.id}/>}
              <button className="order-name" onClick={() => chooseOrder(o.id)}>
                <span><b>{o.city}</b><span className="country">{o.country}</span></span>
                <small>#{o.id} · {o.customer}</small>
              </button><div className="order-time"><b>{when(o.deadline)}</b><small>{numbers.format(o.units)} uds</small></div>
            </div>)}
          </div>
          <div className="panel-footer">
            <button className="settings-trigger" aria-haspopup="dialog" disabled={busy || loading} onClick={() => setSettingsOpen(true)}>
              <span className="settings-icon"><SlidersHorizontal size={17}/></span>
              <span><b>Objetivo y vehículo</b><small>{goal === 'early' ? 'Entregar antes' : 'Usar menos camiones'}</small></span>
              <ChevronRight className="settings-chevron" size={17}/>
            </button>
            {error && <p className="error" role="alert">{error}</p>}
            <button className="btn btn-primary full mobile-cta" disabled={busy || loading || !picked.length || !vehicle} onClick={calculate}>
              {busy ? <span className="spinner"/> : <Route size={18}/>}
              {busy ? 'Calculando rutas…' : 'Calcular rutas'}
            </button>
          </div>
        </>}
      </section>
      <div className="map-column min-w-0">
        <MapView orders={picked} depot={workspace.depot} active={draft ? undefined : selectedOrder}
          trips={draft?.routes} trip={trip} onSelect={chooseOrder} onTrip={setTripId}/>
        <div className="dispatch-meta"><span><CalendarClock size={15}/> Próximo límite <b>{when(picked.find(o => o.deadline)?.deadline ?? null)}</b></span>
          <span><Truck size={15}/> <b>{workspace.available}</b> vehículos disponibles</span></div>
      </div>
    </div>
    {settingsOpen && <Dialog title="Objetivo y vehículo" className="settings-dialog" close={() => setSettingsOpen(false)}>
      <div className="settings-fields">
        <label className="form-field">Objetivo<select value={goal} onChange={e => setGoal(e.target.value)}>
          <option value="few">Usar menos camiones</option><option value="early">Entregar antes</option>
        </select></label>
        <label className="form-field">Tipo de vehículo<select value={vehicle} onChange={e => setVehicle(Number(e.target.value))}>
          {workspace.vehicles.map(v => <option value={v.IdTipoVehiculo} key={v.IdTipoVehiculo}>{v.TipoVehiculo}</option>)}
        </select></label>
      </div>
      <details className="settings-advanced">
        <summary><SlidersHorizontal size={16}/> <span>Opciones avanzadas</span> <ChevronDown className="settings-chevron" size={16}/></summary>
        <div className="settings-fields">
          {goal === 'early' ? <label className="form-field">Camiones adicionales<input type="number" min={1} max={10} value={extra}
            onChange={e => setExtra(Number(e.target.value))}/></label>
            : <label className="form-field">Algoritmo<select value={algorithm} onChange={e => setAlgorithm(e.target.value)}>
              {Object.entries(algorithms).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>}
          <label className="form-field">Tiempo de búsqueda (s)<input type="number" min={5} max={300} value={seconds}
            onChange={e => setSeconds(Number(e.target.value))}/></label>
        </div>
      </details>
      <form method="dialog" className="settings-actions"><button className="btn btn-primary">Listo</button></form>
    </Dialog>}
  </div>
}

function Metric({icon: Icon, value, label}: {icon: typeof Truck; value: number | string; label: string}) {
  return <div className="metric"><Icon size={16}/><strong>{value}</strong><span>{label}</span></div>
}

createRoot(document.getElementById('root')!).render(<App/>)
