import { Download, Search, Upload, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Dialog, matches, OrderSearch, Title } from './components'
import { api, countries, euros, numbers, post, when } from './types'
import type { Order, Workspace } from './types'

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
