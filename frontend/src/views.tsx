import { Download, Pause, Play, RotateCcw, Search, Upload, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { MapView } from './MapView'
import { matches, OrderSearch, Title, TripList } from './components'
import { algorithms, api, countries, euros, numbers, post, when } from './types'
import type { Order, Playback, Point, Saved, Trip, Workspace } from './types'

function Dialog({title, close, children}: {title: string; close: () => void; children: React.ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog className="dialog" ref={ref} aria-label={title} onCancel={close}>
    <div className="dialog-title"><h2>{title}</h2><button aria-label="Cerrar" onClick={close}><X size={20}/></button></div>
    {children}
  </dialog>
}

type ImportResult = {
  orders: {reference: string; lines: number; units: number}[]
  errors: {sheet: string; row: number; field: string; message: string}[]
  created: Record<string, number>
}

export function ImportDialog({workspace, close, onDone}: {workspace: Workspace; close: () => void; onDone: (id: number) => void}) {
  const [scenario, setScenario] = useState(workspace.scenario)
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<ImportResult>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const created = Object.entries(result?.created ?? {})
  async function submit(confirm: boolean) {
    if (!file) return
    const data = new FormData()
    data.set('scenario', String(scenario)); data.set('file', file); data.set('confirm', String(confirm))
    setBusy(true); setError('')
    try { setResult(await api<ImportResult>('/orders/import', {method:'POST', body:data})) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <Dialog title="Importar pedidos" close={close}>
    <p>Completa las hojas Pedidos y Líneas. Usa la misma referencia en ambas y sustituye la fila de ejemplo.</p>
    <div className="toolbar"><a className="btn" href="/api/orders/template"><Download size={16}/> Descargar plantilla</a></div>
    {!created.length && <>
      <label className="form-field">Escenario de destino<select value={scenario} disabled={busy} onChange={e => {
        setScenario(Number(e.target.value)); setResult(undefined)
      }}>{workspace.scenarios.map(s => <option key={s.IdEscenario} value={s.IdEscenario}>{s.Nombre}</option>)}</select></label>
      <label className="form-field">Excel completado<input type="file" accept=".xlsx" disabled={busy}
        onChange={e => { setFile(e.target.files?.[0]); setResult(undefined); setError('') }}/></label>
      {error && <div className="error" role="alert">{error}</div>}
      {result?.errors.length ? <div className="table-wrap"><table>
        <thead><tr><th>Hoja</th><th>Fila</th><th>Campo</th><th>Incidencia</th></tr></thead>
        <tbody>{result.errors.map((e, i) => <tr key={i}><td>{e.sheet}</td><td>{e.row || '—'}</td><td>{e.field}</td><td>{e.message}</td></tr>)}</tbody>
      </table></div> : null}
      {result && !result.errors.length && <div className="table-wrap"><table>
        <thead><tr><th>Referencia</th><th>Líneas</th><th>Unidades</th></tr></thead>
        <tbody>{result.orders.map(o => <tr key={o.reference}><td>{o.reference}</td><td>{o.lines}</td><td>{o.units}</td></tr>)}</tbody>
      </table></div>}
      <div className="toolbar">{result && !result.errors.length
        ? <button className="btn btn-primary" disabled={busy} onClick={() => submit(true)}>Confirmar importación</button>
        : <button className="btn btn-primary" disabled={!file || busy} onClick={() => submit(false)}>{busy ? 'Validando…' : 'Validar archivo'}</button>}</div>
    </>}
    {created.length > 0 && <>
      <p role="status">{created.length} pedidos incorporados al lote pendiente.</p>
      <ul className="my-3">{created.map(([ref, id]) => <li key={ref}>{ref} · Pedido #{id}</li>)}</ul>
      <button className="btn btn-primary" onClick={() => onDone(scenario)}>Planificar este escenario</button>
    </>}
  </Dialog>
}

type CatalogItem = {id: number; name: string; detail: string}
const catalog = {clients: 'Clientes', destinations: 'Destinos', products: 'Productos'} as const
type Catalog = keyof typeof catalog

function CatalogSearch({kind, onPick}: {kind: Catalog; onPick?: (item: CatalogItem) => void}) {
  const [query, setQuery] = useState('')
  const [items, setItems] = useState<CatalogItem[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const timeout = setTimeout(() => {
      api<{items: CatalogItem[]}>('/catalog/' + kind + '?q=' + encodeURIComponent(query), {signal:controller.signal})
        .then(r => { setItems(r.items); setError('') })
        .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    }, 140)
    return () => { clearTimeout(timeout); controller.abort() }
  }, [kind, query])
  return <>
    <label className="search"><Search size={16}/><input aria-label={'Buscar ' + catalog[kind]} value={query} onChange={e => setQuery(e.target.value)}
      placeholder="Buscar por nombre o código"/></label>
    {error && <div className="error">{error}</div>}
    <div className="table-wrap"><table><thead><tr><th>Código</th><th>Nombre</th><th>Detalle</th>{onPick && <th />}</tr></thead>
      <tbody>{items.map(i => <tr key={i.id}><td>{i.id}</td><td>{i.name}</td><td>{i.detail}</td>
        {onPick && <td><button className="text-button" onClick={() => onPick(i)}>Elegir</button></td>}</tr>)}</tbody>
    </table></div>
  </>
}

function NewOrder({workspace, close, done}: {workspace: Workspace; close: () => void; done: (id: number) => void}) {
  const [search, setSearch] = useState<Catalog>()
  const [client, setClient] = useState<CatalogItem>()
  const [destination, setDestination] = useState<CatalogItem>()
  const [lines, setLines] = useState<{item: CatalogItem; quantity: number}[]>([])
  const [date, setDate] = useState(() => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0,16))
  const [priority, setPriority] = useState(3)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit() {
    if (!client || !destination || busy || !lines.length) return
    setBusy(true); setError('')
    try { done((await api<{id: number}>('/orders', post({scenario: workspace.scenario, client:client.id, destination:destination.id,
      date, priority, lines:lines.map(({item, quantity}) => ({product:item.id, quantity}))}))).id) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <Dialog title="Nuevo pedido" close={close}>
    <div className="toolbar">
      <button className="btn" onClick={() => setSearch('clients')}>{client?.name ?? 'Elegir cliente'}</button>
      <button className="btn" onClick={() => setSearch('destinations')}>{destination?.name ?? 'Elegir destino'}</button>
      <button className="btn" onClick={() => setSearch('products')}>Añadir producto</button>
    </div>
    {search && <CatalogSearch key={search} kind={search} onPick={item => {
      if (search === 'clients') setClient(item)
      if (search === 'destinations') setDestination(item)
      if (search === 'products' && !lines.some(l => l.item.id === item.id)) setLines([...lines, {item,quantity:1}])
      setSearch(undefined)
    }}/>}
    <div className="toolbar">
      <label className="form-field">Fecha del pedido<input type="datetime-local" value={date} onChange={e => setDate(e.target.value)}/></label>
      <label className="form-field">Prioridad<select value={priority} onChange={e => setPriority(Number(e.target.value))}>
        {[1,2,3,4,5].map(n => <option key={n}>{n}</option>)}</select></label>
    </div>
    {lines.map(({item, quantity}) => <div className="toolbar" key={item.id}>
      <span>{item.name}</span><input aria-label={'Cantidad de ' + item.name} type="number" min={1} max={500}
        value={quantity} onChange={e => setLines(lines.map(l => l.item.id === item.id ? {...l, quantity:Number(e.target.value)} : l))}/>
      <button aria-label={'Quitar ' + item.name} onClick={() => setLines(lines.filter(l => l.item.id !== item.id))}><X size={16}/></button>
    </div>)}
    {error && <div className="error">{error}</div>}
    <button className="btn btn-primary" disabled={!client || !destination || !date || !lines.length || busy}
      onClick={submit}>{busy ? 'Guardando…' : 'Guardar pedido'}</button>
  </Dialog>
}

export function DataView({workspace, kind, onImport, onRefresh, onPlan}: {
  workspace: Workspace; kind: 'orders' | 'catalog'; onImport: () => void; onRefresh: () => void; onPlan: () => void
}) {
  const [search, setSearch] = useState('')
  const [country, setCountry] = useState('')
  const [status, setStatus] = useState('')
  const [newOrder, setNewOrder] = useState(false)
  const [newId, setNewId] = useState<number>()
  const [detail, setDetail] = useState<Order>()
  const [tab, setTab] = useState<Catalog>('products')
  const orders = workspace.orders.filter(o => (!country || country === o.country) && (!status || status === o.status) && matches(o, search))
  return <div className="page">
    {kind === 'catalog' ? <>
      <Title tag="GESTIÓN DE DATOS" title="Catálogo" description="Busca los códigos que se utilizan al crear o importar pedidos."/>
      <div className="content-card">
        <div className="toolbar">{Object.entries(catalog).map(([id, name]) =>
          <button key={id} className={'btn' + (tab === id ? ' btn-primary' : '')} onClick={() => setTab(id as Catalog)}>{name}</button>)}</div>
        <CatalogSearch key={tab} kind={tab}/>
      </div>
    </> : <>
      <Title tag="GESTIÓN DE DATOS" title="Pedidos" description="Consulta el estado y el límite de entrega de cada pedido.">
        <button className="btn" onClick={onImport}><Upload size={15}/> Importar Excel</button>
        <button className="btn btn-primary" onClick={() => setNewOrder(true)}>Nuevo pedido</button>
      </Title>
      {newId && <div className="content-card toolbar" role="status">Pedido #{newId} guardado.<button className="btn" onClick={onPlan}>Planificar</button></div>}
      <div className="content-card">
        <div className="toolbar">
          <OrderSearch value={search} change={setSearch}/>
          <select aria-label="País" value={country} onChange={e => setCountry(e.target.value)}><option value="">Todos los países</option>
            {Object.entries(countries).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
          <select aria-label="Estado" value={status} onChange={e => setStatus(e.target.value)}><option value="">Todos los estados</option>
            {[...new Set(workspace.orders.map(o => o.status))].map(s => <option key={s}>{s}</option>)}</select>
        </div>
        <div className="table-wrap"><table><thead><tr>{['Pedido','Cliente','Destino','Estado','Unidades','Límite de entrega',''].map(h => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{orders.map(o => <tr key={o.id}><td>#{o.id}</td><td>{o.customer}</td><td>{o.city} · {o.country}</td><td>{o.status}</td>
            <td>{numbers.format(o.units)}</td><td>{when(o.deadline)}</td><td><button className="text-button" onClick={() => setDetail(o)}>Detalles</button></td></tr>)}</tbody>
        </table>{!orders.length && <p className="list-empty">No hay pedidos que coincidan.</p>}</div>
      </div>
    </>}
    {newOrder && <NewOrder workspace={workspace} close={() => setNewOrder(false)}
      done={id => {setNewOrder(false);setNewId(id);onRefresh()}}/>}
    {detail && <Dialog title={'Pedido #' + detail.id} close={() => setDetail(undefined)}>
      <p>{detail.customer} · {detail.city} · {detail.status}</p>
      <dl className="my-3 grid grid-cols-2 gap-3">
        {Object.entries({'Fecha del pedido':when(detail.ordered), 'Inicio de fabricación':when(detail.production),
          'Disponible':when(detail.ready), 'Caducidad':when(detail.expiry), 'Límite de entrega':when(detail.deadline),
          'Prioridad':detail.priority, 'Líneas':detail.lines, 'Importe':euros.format(detail.amount)}).map(([name,value]) =>
          <div key={name}><dt><small>{name}</small></dt><dd>{value}</dd></div>)}
      </dl>
    </Dialog>}
  </div>
}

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

const noOrders: Order[] = []
export function SavedView({depot, workspace, initial}: {depot: Point; workspace: Workspace; initial?: number}) {
  const [plans, setPlans] = useState<Saved[]>([])
  const [plan, setPlan] = useState(initial)
  const [selected, setSelected] = useState<number>()
  const [routes, setRoutes] = useState<Trip[]>([])
  const [playback, setPlayback] = useState<Playback>()
  const [time, setTime] = useState(0)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [simulating, setSimulating] = useState(false)
  useEffect(() => {
    api<{plans: Saved[]}>('/plans').then(r => {setPlans(r.plans);setPlan(p => p ?? r.plans[0]?.id)})
      .catch(e => setError(e.message)).finally(() => setLoading(false))
  }, [])
  useEffect(() => {
    if (!plan) return
    const controller = new AbortController()
    setSelected(undefined); setPlayback(undefined); setRoutes([]); setError('')
    api<{routes: Trip[]}>('/plans/' + plan,{signal:controller.signal}).then(r => setRoutes(r.routes))
      .catch(e => {if (!controller.signal.aborted) setError(e.message)})
    return () => controller.abort()
  }, [plan])
  const current = plans.find(p => p.id === plan)
  const cohort = current ? plans.filter(p => p.scenario === current.scenario && p.cohort === current.cohort) : []
  const trip = routes.find(r => r.id === selected)
  async function simulate() {
    if (!plan || !trip) return
    setSimulating(true); setError('')
    try {
      const data = await api<Playback>('/plans/' + plan + '/trips/' + trip.id + '/playback')
      setPlayback(data); setTime(data.inicio)
    } catch (e) {setError((e as Error).message)} finally {setSimulating(false)}
  }
  const position = useMemo<[number,number] | null>(() => {
    if (!playback) return null
    const event = playback.eventos.find(e => time >= e.inicio && time < e.fin)
    if (!event) return playback.puntos.at(-1) ?? null
    const [a,b] = [playback.puntos[event.tramo], playback.puntos[event.tramo + 1]]
    if (!a || !b) return a ?? playback.puntos[0]
    const proportion = event.f0 + (event.f1-event.f0)*(time-event.inicio)/Math.max(1,event.fin-event.inicio)
    return [a[0]+(b[0]-a[0])*proportion,a[1]+(b[1]-a[1])*proportion]
  }, [playback,time])
  function choose(id: number | undefined) { if (!simulating) {setSelected(id);setPlayback(undefined)} }
  return <div className="page dispatch">
    <Title tag="HISTORIAL DE REPARTO" title="Planes guardados" description="Compara los resultados de un mismo lote y revisa sus viajes.">
      <select className="selected-plan" aria-label="Plan guardado" value={plan ?? ''} disabled={simulating}
        onChange={e => setPlan(Number(e.target.value))}>{plans.map(p => <option key={p.id} value={p.id}>
          Plan {p.id} · {p.orders} pedidos · {algorithms[p.algorithm] ?? p.algorithm}</option>)}</select>
    </Title>
    {error && <div className="error" role="alert">{error}</div>}
    {!current ? <div className="content-card">{loading ? 'Cargando planes…' : 'Todavía no hay planes guardados.'}</div> : <>
      <div className="dispatch-grid">
        <section className="dispatch-panel">
          <div className="panel-header"><div className="panel-kicker">{workspace.scenarios.find(s => s.IdEscenario === current.scenario)?.Nombre}</div>
            <h2>Plan {current.id}</h2><p>{current.orders} pedidos · {current.trips} viajes · {euros.format(current.cost)}</p></div>
          <div className="panel-scroll"><TripList routes={routes} selected={trip} onSelect={choose}/></div>
          {playback ? <PlaybackControl key={trip?.id} data={playback} time={time} change={setTime}/>
            : <div className="panel-footer"><button className="btn btn-primary full" disabled={!trip || simulating}
              onClick={simulate}><Play size={16}/>{simulating ? 'Preparando viaje…' : 'Simular viaje'}</button></div>}
        </section>
        <MapView orders={noOrders} depot={depot} trips={routes} trip={trip} onSelect={() => {}} onTrip={choose} playback={position}/>
      </div>
      <section className="content-card mt-4">
        <h2 className="mb-3">Comparar este lote · {current.orders} pedidos</h2>
        <div className="table-wrap"><table>
          <thead><tr>{['Plan','Método','Camiones','Viajes','Coste','Ocupación','CO₂','Fuera de plazo'].map(h => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{cohort.map(p => <tr key={p.id}><td><button className="text-button" disabled={simulating} onClick={() => setPlan(p.id)}>Plan {p.id}</button></td>
            <td>{algorithms[p.algorithm] ?? p.algorithm}</td><td>{p.trucks}</td><td>{p.trips}</td><td>{euros.format(p.cost)}</td>
            <td>{p.utilization}%</td><td>{numbers.format(Math.round(p.emissions))} kg</td><td>{p.late ?? '—'}</td></tr>)}</tbody>
        </table></div>
      </section>
    </>}
  </div>
}
