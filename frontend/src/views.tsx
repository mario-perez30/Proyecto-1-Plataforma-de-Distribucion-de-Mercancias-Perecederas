import { Check, Copy, Download, Search, Upload, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Dialog, matches, OrderSearch, Pagination, Title } from './components'
import { api, catalogsReady, countries, countryName, euros, numbers, post, when } from './types'
import { statusName, t } from './i18n'
import type { Order, Workspace } from './types'

type ImportResult = {
  orders: {reference: string; lines: number; units: number}[]
  errors: ImportIssue[]
  created: Record<string, number>
}

type ImportIssue = {sheet: string; row: number; field: string; message: string}

function ImportIssues({issues}: {issues: ImportIssue[]}) {
  if (!issues.length) return null
  return <div className="table-wrap import-issues"><table>
    <thead><tr><th>{t('Hoja')}</th><th>{t('Fila')}</th><th>{t('Campo')}</th><th>{t('Incidencia')}</th></tr></thead>
    <tbody>{issues.map((e, i) => <tr key={i}><td>{e.sheet}</td><td>{e.row || '—'}</td><td>{e.field}</td><td>{e.message}</td></tr>)}</tbody>
  </table></div>
}

export function ScenarioDialog({close, onCreated}: {close: () => void; onCreated: (id: number) => void}) {
  const [name, setName] = useState('')
  const [type, setType] = useState('Real')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  return <Dialog title={t('Nuevo escenario')} close={close}>
    <p>{t('Agrupa los pedidos de una operación o de una simulación. Podrás guardar varios planes en el mismo escenario.')}</p>
    <form onSubmit={async e => {
      e.preventDefault()
      if (busy) return
      setBusy(true); setError('')
      try { onCreated((await api<{id: number}>('/scenarios', post({name, type}))).id) }
      catch (e) { setError((e as Error).message); setBusy(false) }
    }}>
      <label className="form-field">{t('Nombre')}<input required maxLength={150} value={name}
        placeholder={t('Operación diaria')} onChange={e => setName(e.target.value)}/></label>
      <label className="form-field">{t('Uso')}<select value={type} onChange={e => setType(e.target.value)}>
        <option value="Real">{t('Operación')}</option><option value="Simulacion">{t('Simulación')}</option>
      </select></label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="toolbar"><button className="btn btn-primary" disabled={busy || !name.trim()}>
        {t(busy ? 'Creando…' : 'Crear escenario')}
      </button></div>
    </form>
  </Dialog>
}

export function ImportDialog({workspace, close, onDone}: {workspace: Workspace; close: () => void; onDone: (id: number) => void}) {
  const [scenario, setScenario] = useState(workspace.scenario)
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<ImportResult>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const created = Object.entries(result?.created ?? {})
  async function submit(confirm: boolean) {
    if (!file || scenario === null) return
    const data = new FormData()
    data.set('scenario', String(scenario)); data.set('file', file); data.set('confirm', String(confirm))
    setBusy(true); setError('')
    try { setResult(await api<ImportResult>('/orders/import', {method:'POST', body:data})) }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <Dialog title={t('Importar pedidos')} close={close}>
    <p>{t('Completa las hojas Pedidos y Líneas. Usa la misma referencia en ambas y sustituye la fila de ejemplo.')}</p>
    <div className="toolbar"><a className="btn" href="/api/orders/template"><Download size={16}/> {t('Descargar plantilla')}</a></div>
    {!created.length && <>
      <label className="form-field">{t('Escenario de destino')}<select value={scenario ?? ''} disabled={busy} onChange={e => {
        setScenario(Number(e.target.value)); setResult(undefined)
      }}>{workspace.scenarios.map(s => <option key={s.IdEscenario} value={s.IdEscenario}>{s.Nombre}</option>)}</select></label>
      <label className="form-field">{t('Excel completado')}<input type="file" accept=".xlsx" disabled={busy}
        onChange={e => { setFile(e.target.files?.[0]); setResult(undefined); setError('') }}/></label>
      {error && <div className="error" role="alert">{error}</div>}
      <ImportIssues issues={result?.errors ?? []}/>
      {result && !result.errors.length && <div className="table-wrap"><table>
        <thead><tr><th>{t('Referencia')}</th><th>{t('Líneas')}</th><th>{t('Unidades')}</th></tr></thead>
        <tbody>{result.orders.map(o => <tr key={o.reference}><td>{o.reference}</td><td>{o.lines}</td><td>{o.units}</td></tr>)}</tbody>
      </table></div>}
      <div className="toolbar">{result && !result.errors.length
        ? <button className="btn btn-primary" disabled={busy} onClick={() => submit(true)}>{t('Confirmar importación')}</button>
        : <button className="btn btn-primary" disabled={!file || busy} onClick={() => submit(false)}>{t(busy ? 'Validando…' : 'Validar archivo')}</button>}</div>
    </>}
    {created.length > 0 && scenario !== null && <>
      <p role="status">{t('{n} pedidos incorporados al lote pendiente.', {n: created.length})}</p>
      <ul className="my-3">{created.map(([ref, id]) => <li key={ref}>{ref} · {t('Pedido #{id}', {id})}</li>)}</ul>
      <button className="btn btn-primary" onClick={() => onDone(scenario)}>{t('Planificar este escenario')}</button>
    </>}
  </Dialog>
}

type CatalogItem = {id: number; name: string; detail: string | number | null}
type CatalogPage = {items: CatalogItem[]; total: number; page: number; pageSize: number}
const catalog = {clients: 'Clientes', destinations: 'Destinos', products: 'Productos'} as const
const catalogDetail = {clients: 'CIF', destinations: 'País', products: 'Vida útil'} as const
type Catalog = keyof typeof catalog

function CatalogSearch({kind, onPick}: {kind: Catalog; onPick?: (item: CatalogItem) => void}) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{key: string; data?: CatalogPage; error?: string}>()
  const [copied, setCopied] = useState<{id: number; ok: boolean}>()
  const url = `/catalog/${kind}?q=${encodeURIComponent(query.trim())}&page=${page}`
  const key = `${url}#${attempt}`
  const current = result?.key === key ? result : undefined
  const resultPage = current?.data
  useEffect(() => {
    const controller = new AbortController()
    const timeout = setTimeout(() => {
      api<CatalogPage>(url, {signal:controller.signal})
        .then(data => {if (!controller.signal.aborted) setResult({key, data})})
        .catch(e => { if (!controller.signal.aborted) setResult({key, error:e.message}) })
    }, 140)
    return () => { clearTimeout(timeout); controller.abort() }
  }, [key, url])
  async function copy(id: number) {
    setCopied(undefined)
    try { await navigator.clipboard.writeText(String(id)); setCopied({id, ok:true}) }
    catch { setCopied({id, ok:false}) }
  }
  return <>
    <label className="search data-search"><Search size={16}/><input aria-label={t('Buscar {catalog}', {catalog: t(catalog[kind]).toLowerCase()})} value={query}
      onChange={e => {setQuery(e.target.value);setPage(1);setCopied(undefined)}}
      placeholder={t(kind === 'destinations' ? 'Buscar por ciudad, país o código' : 'Buscar por nombre o código')}/></label>
    {copied && <p className="data-feedback" role="status">{copied.ok ? t('Código {id} copiado.', {id: copied.id})
      : t('No se pudo copiar. Selecciona el código {id} en la tabla.', {id: copied.id})}</p>}
    {!current && <p className="list-empty" role="status">{t('Buscando en el catálogo…')}</p>}
    {current?.error && <div className="error" role="alert">{current.error} <button className="text-button" onClick={() => setAttempt(n => n + 1)}>{t('Volver a intentar')}</button></div>}
    {resultPage && <>
      {resultPage.items.length ? <div className="table-wrap"><table className="catalog-table">
        <thead><tr><th>{t('Código')}</th><th>{t('Nombre')}</th><th>{t(catalogDetail[kind])}</th><th><span className="sr-only">{t('Acciones')}</span></th></tr></thead>
        <tbody>{resultPage.items.map(i => <tr key={i.id}><td>{i.id}</td><td>{i.name}</td>
          <td>{i.detail === null ? '—' : kind === 'products' ? t('{n} días', {n: i.detail}) : kind === 'destinations' ? t(String(i.detail)) : i.detail}</td>
          <td>{onPick ? <button className="text-button" onClick={() => onPick(i)}>{t('Elegir')}</button>
            : <button className="btn btn-compact copy-code" aria-label={t('Copiar código {id}', {id: i.id})} title={t('Copiar código {id}', {id: i.id})}
              onClick={() => copy(i.id)}>{copied?.ok && copied.id === i.id ? <><Check size={15}/><span>{t('Copiado')}</span></>
                : <><Copy size={15}/><span>{t('Copiar')}</span></>}</button>}</td></tr>)}</tbody>
      </table></div> : <p className="list-empty">{t(query.trim() ? 'No hay resultados para esta búsqueda.' : 'Este catálogo está vacío.')}</p>}
      <Pagination page={resultPage.page} size={resultPage.pageSize} total={resultPage.total} onPage={next => {setPage(next);setCopied(undefined)}}/>
    </>}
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
  return <Dialog title={t('Nuevo pedido')} close={close}>
    <p>{t('Escenario')} <b>{workspace.scenarios.find(s => s.IdEscenario === workspace.scenario)?.Nombre ?? workspace.scenario}</b></p>
    <div className="toolbar">
      <button className="btn" onClick={() => setSearch('clients')}>{client?.name ?? t('Elegir cliente')}</button>
      <button className="btn" onClick={() => setSearch('destinations')}>{destination?.name ?? t('Elegir destino')}</button>
      <button className="btn" onClick={() => setSearch('products')}>{t('Añadir producto')}</button>
    </div>
    {search && <CatalogSearch key={search} kind={search} onPick={item => {
      if (search === 'clients') setClient(item)
      if (search === 'destinations') setDestination(item)
      if (search === 'products' && !lines.some(l => l.item.id === item.id)) setLines([...lines, {item,quantity:1}])
      setSearch(undefined)
    }}/>}
    <div className="toolbar">
      <label className="form-field">{t('Fecha del pedido')}<input type="datetime-local" value={date} onChange={e => setDate(e.target.value)}/></label>
      <label className="form-field">{t('Prioridad')}<select value={priority} onChange={e => setPriority(Number(e.target.value))}>
        {[1,2,3,4,5].map(n => <option key={n}>{n}</option>)}</select></label>
    </div>
    {lines.map(({item, quantity}) => <div className="toolbar" key={item.id}>
      <span>{item.name}</span><input aria-label={t('Cantidad de {name}', {name: item.name})} type="number" min={1} max={500}
        value={quantity} onChange={e => setLines(lines.map(l => l.item.id === item.id ? {...l, quantity:Number(e.target.value)} : l))}/>
      <button aria-label={t('Quitar {name}', {name: item.name})} onClick={() => setLines(lines.filter(l => l.item.id !== item.id))}><X size={16}/></button>
    </div>)}
    {error && <div className="error">{error}</div>}
    <button className="btn btn-primary" disabled={!client || !destination || !date || !lines.length || busy}
      onClick={submit}>{t(busy ? 'Guardando…' : 'Guardar pedido')}</button>
  </Dialog>
}

type CatalogImport = {counts: Record<string, number>; errors: ImportIssue[]; saved: boolean}

function CatalogImportDialog({close, onSaved}: {close: () => void; onSaved: () => void}) {
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<CatalogImport>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(confirm: boolean) {
    if (!file) return
    const body = new FormData()
    body.set('file', file); body.set('confirm', String(confirm))
    setBusy(true); setError('')
    try {
      const response = await api<CatalogImport>('/catalog/import', {method: 'POST', body})
      setResult(response)
      if (response.saved) onSaved()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return <Dialog title={t('Importar catálogos')} close={close}>
    <p>{t('Completa las hojas de clientes, destinos o productos. Conserva los códigos para usarlos después en los pedidos.')}</p>
    {!result?.saved && <>
      <div className="toolbar"><a className="btn" href="/api/catalog/template"><Download size={16}/> {t('Descargar plantilla')}</a></div>
      <label className="form-field">{t('Excel completado')}<input type="file" accept=".xlsx" disabled={busy}
        onChange={e => {setFile(e.target.files?.[0]); setResult(undefined); setError('')}}/></label>
    </>}
    {error && <p className="error" role="alert">{error}</p>}
    <ImportIssues issues={result?.errors ?? []}/>
    {result && !result.errors.length && <div className="catalog-import-summary" role="status">
      <b>{t(result.saved ? 'Catálogos guardados' : 'Archivo listo para importar')}</b>
      <dl>{Object.entries(result.counts).map(([name, count]) => <div key={name}><dt>{t(name)}</dt><dd>{numbers.format(count)}</dd></div>)}</dl>
    </div>}
    <div className="toolbar">{result?.saved
      ? <button className="btn btn-primary" onClick={close}>{t('Listo')}</button>
      : <button className="btn btn-primary" disabled={!file || busy} onClick={() => submit(!!result && !result.errors.length)}>
        {t(busy ? 'Procesando…' : result && !result.errors.length ? 'Confirmar importación' : 'Validar archivo')}
      </button>}</div>
  </Dialog>
}

export function CatalogView({workspace, onRefresh}: {workspace: Workspace; onRefresh: () => void}) {
  const [tab, setTab] = useState<Catalog>('products')
  const [importing, setImporting] = useState(false)
  const [revision, setRevision] = useState(0)
  return <div className="page">
    <Title tag={t('GESTIÓN DE DATOS')} title={t('Catálogo')} description={t('Consulta los códigos que se utilizan al crear o importar pedidos.')}>
      <button className="btn btn-primary" onClick={() => setImporting(true)}><Upload size={16}/> {t('Importar catálogos')}</button>
    </Title>
    {!catalogsReady(workspace) && <div className="content-card catalog-next">
      <b>{t('Prepara tus catálogos')}</b><p>{t('Para importar pedidos necesitas clientes, destinos y productos. Descarga la plantilla o abre el importador para comenzar.')}</p>
      <a className="btn" href="/api/catalog/template"><Download size={16}/> {t('Descargar plantilla')}</a>
    </div>}
    <div className="content-card data-card">
      <div className="toolbar" role="group" aria-label={t('Tipo de catálogo')}>{Object.entries(catalog).map(([id, name]) =>
        <button key={id} className={'btn' + (tab === id ? ' btn-primary' : '')} aria-pressed={tab === id}
          onClick={() => setTab(id as Catalog)}>{t(name)}</button>)}</div>
      <CatalogSearch key={tab + revision} kind={tab}/>
    </div>
    {catalogsReady(workspace) && !workspace.orders.length && <div className="catalog-next"><a className="btn" href="#planificar">{t('Continuar a pedidos')}</a></div>}
    {importing && <CatalogImportDialog close={() => setImporting(false)}
      onSaved={() => {setRevision(n => n + 1); onRefresh()}}/>}
  </div>
}

const ordersPerPage = 20
export function OrdersView({workspace, scenario, loading, onScenario, onNewScenario, onImport, onRefresh, onPlan}: {
  workspace: Workspace; scenario: number | null; loading: boolean; onScenario: (id: number) => void
  onNewScenario: () => void; onImport: () => void; onRefresh: () => void; onPlan: () => void
}) {
  const [search, setSearch] = useState('')
  const [country, setCountry] = useState('')
  const [status, setStatus] = useState('')
  const [newOrder, setNewOrder] = useState(false)
  const [newId, setNewId] = useState<number>()
  const [detail, setDetail] = useState<Order>()
  const [page, setPage] = useState(1)
  const orders = workspace.orders.filter(o => (!country || country === o.country) && (!status || status === o.status) && matches(o, search))
  const visiblePage = Math.min(page, Math.max(1, Math.ceil(orders.length / ordersPerPage)))
  const visible = orders.slice((visiblePage - 1) * ordersPerPage, visiblePage * ordersPerPage)
  const canAdd = !loading && scenario !== null && catalogsReady(workspace)
  return <div className="page">
      <Title tag={t('GESTIÓN DE DATOS')} title={t('Pedidos')} description={t('Consulta el estado y el límite de entrega de cada pedido.')}>
        <button className="btn" disabled={!canAdd} onClick={onImport}><Upload size={15}/> {t('Importar Excel')}</button>
        <button className="btn btn-primary" disabled={!canAdd} onClick={() => setNewOrder(true)}>{t('Nuevo pedido')}</button>
      </Title>
      {!loading && !catalogsReady(workspace) && <div className="content-card catalog-next">
        <p>{t('Para registrar pedidos, prepara primero los catálogos de clientes, destinos y productos.')}</p>
        <a className="btn" href="#datos">{t('Ir a Datos')}</a>
      </div>}
      {newId && <div className="content-card toolbar" role="status">{t('Pedido #{id} guardado.', {id: newId})}<button className="btn" onClick={onPlan}>{t('Planificar')}</button></div>}
      <div className="content-card data-card">
        <div className="toolbar order-toolbar">
          <label className="form-field">{t('Escenario')}<select value={scenario ?? ''} disabled={loading} onChange={e => onScenario(Number(e.target.value))}>
            {scenario === null && <option value="" disabled>{t('Elige un escenario')}</option>}
            {workspace.scenarios.map(s => <option key={s.IdEscenario} value={s.IdEscenario}>{s.Nombre}</option>)}
          </select></label>
          <button className="btn" disabled={loading} onClick={onNewScenario}>{t('Nuevo escenario')}</button>
          <OrderSearch value={search} change={value => {setSearch(value);setPage(1)}}/>
          <select aria-label={t('País')} value={country} onChange={e => {setCountry(e.target.value);setPage(1)}}><option value="">{t('Todos los países')}</option>
            {Object.keys(countries).map(id => <option key={id} value={id}>{countryName(id)}</option>)}</select>
          <select aria-label={t('Estado')} value={status} onChange={e => {setStatus(e.target.value);setPage(1)}}><option value="">{t('Todos los estados')}</option>
            {[...new Set(workspace.orders.map(o => o.status))].map(s => <option key={s} value={s}>{statusName(s)}</option>)}</select>
        </div>
        {loading ? <p className="list-empty" role="status">{t('Cargando pedidos del escenario…')}</p> : <>
          {visible.length ? <div className="table-wrap"><table className="orders-table">
            <thead><tr><th>{t('Pedido')}</th><th className="order-extra">{t('Cliente')}</th><th>{t('Destino')}</th><th>{t('Estado')}</th>
              <th className="order-extra">{t('Unidades')}</th><th>{t('Límite de entrega')}</th><th><span className="sr-only">{t('Acciones')}</span></th></tr></thead>
            <tbody>{visible.map(o => <tr key={o.id}><td>#{o.id}</td><td className="order-extra">{o.customer}</td>
              <td><b>{o.city}</b><small>{countryName(o.country)}</small></td><td><span className="order-status" data-pending={o.status === 'Pendiente'}>{statusName(o.status)}</span></td>
              <td className="order-extra">{numbers.format(o.units)}</td><td>{when(o.deadline)}</td>
              <td><button className="text-button" aria-label={t('Ver detalles del pedido {id}', {id: o.id})} onClick={() => setDetail(o)}>{t('Ver')}</button></td></tr>)}</tbody>
          </table></div> : <p className="list-empty">{t(workspace.orders.length ? 'No hay pedidos que coincidan.' : 'Este escenario no tiene pedidos.')}</p>}
          <Pagination page={visiblePage} size={ordersPerPage} total={orders.length} onPage={setPage} singular="pedido" plural="pedidos"/>
        </>}
      </div>
    {newOrder && <NewOrder workspace={workspace} close={() => setNewOrder(false)}
      done={id => {setNewOrder(false);setNewId(id);onRefresh()}}/>}
    {detail && workspace.scenario !== null && <OrderDetails order={detail} scenario={workspace.scenario} close={() => setDetail(undefined)}/>}
  </div>
}

type OrderLine = {number: number; product: number; name: string; quantity: number}

function OrderDetails({order, scenario, close}: {order: Order; scenario: number; close: () => void}) {
  const [lines, setLines] = useState<OrderLine[]>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    api<{lines: OrderLine[]}>(`/orders/${order.id}/lines?scenario=${scenario}`, {signal:controller.signal})
      .then(data => {if (!controller.signal.aborted) setLines(data.lines)})
      .catch(e => {if (!controller.signal.aborted) setError(e.message)})
    return () => controller.abort()
  }, [order.id, scenario, attempt])
  return <Dialog title={t('Pedido #{id}', {id: order.id})} close={close} className="order-detail">
    <p>{order.customer} · {order.city}, {countryName(order.country)} · {statusName(order.status)}</p>
    <dl className="order-detail-dates">
      <div><dt>{t('Listo para salir')}</dt><dd>{when(order.ready)}</dd></div>
      <div><dt>{t('Límite de entrega')}</dt><dd>{when(order.deadline)}</dd></div>
    </dl>
    <h3>{t('Productos del pedido')}</h3>
    {error && <div className="error" role="alert">{error} <button className="text-button" onClick={() => {setError('');setAttempt(n => n + 1)}}>{t('Volver a intentar')}</button></div>}
    {!lines && !error && <p className="list-empty" role="status">{t('Cargando productos…')}</p>}
    {lines && (lines.length ? <div className="table-wrap order-lines"><table>
      <thead><tr><th>{t('Código')}</th><th>{t('Producto')}</th><th>{t('Unidades')}</th></tr></thead>
      <tbody>{lines.map(line => <tr key={line.number}><td>{line.product}</td><td>{line.name}</td><td>{numbers.format(line.quantity)}</td></tr>)}</tbody>
    </table></div> : <p className="list-empty">{t('Este pedido no tiene productos registrados.')}</p>)}
    <dl className="order-detail-meta">
      {Object.entries({'Fecha del pedido':when(order.ordered), 'Inicio de fabricación':when(order.production),
        'Caducidad':when(order.expiry), 'Prioridad':order.priority, 'Líneas':order.lines, 'Importe':euros.format(order.amount)}).map(([name,value]) =>
        <div key={name}><dt><small>{t(name)}</small></dt><dd>{value}</dd></div>)}
    </dl>
  </Dialog>
}
