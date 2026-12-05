import { ChevronLeft, ChevronRight, Clock3, Search, Truck, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { countries, numbers, when } from './types'
import type { Order, Trip } from './types'

export function Dialog({title, close, children, className = ''}: {
  title: string; close: () => void; children: React.ReactNode; className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => { if (dialog?.open) dialog.close() }
  }, [])
  return <dialog className={`dialog ${className}`} ref={ref} aria-label={title} onClose={close}>
    <div className="dialog-title"><h2>{title}</h2><button aria-label="Cerrar" onClick={() => ref.current?.close()}><X size={20}/></button></div>
    {children}
  </dialog>
}

export function Title({tag, title, description, children}: {tag?: string; title: string; description?: string; children?: React.ReactNode}) {
  return <div className="page-title">
    <div>{tag && <div className="eyebrow">{tag}</div>}<h1>{title}</h1>{description && <p>{description}</p>}</div>
    {children && <div className="title-actions">{children}</div>}
  </div>
}

export function OrderSearch({value, change}: {value: string; change: (value: string) => void}) {
  return <label className="search"><Search size={16}/><input aria-label="Buscar pedidos" placeholder="Buscar pedido, cliente o ciudad"
    value={value} onChange={e => change(e.target.value)}/>{value && <button aria-label="Limpiar búsqueda" onClick={() => change('')}><X size={14}/></button>}</label>
}

export function Pagination({page, size, total, onPage, singular = 'resultado', plural = 'resultados'}: {
  page: number; size: number; total: number; onPage: (page: number) => void; singular?: string; plural?: string
}) {
  const start = (page - 1) * size
  const end = Math.min(page * size, total)
  return <div className="list-pagination">
    <span role="status">{total ? `${start + 1}–${end} de ` : ''}{numbers.format(total)} {total === 1 ? singular : plural}</span>
    {total > size && <div>
      <button className="btn btn-compact" aria-label="Página anterior" disabled={page === 1} onClick={() => onPage(page - 1)}><ChevronLeft size={17}/></button>
      <button className="btn btn-compact" aria-label="Página siguiente" disabled={end >= total} onClick={() => onPage(page + 1)}><ChevronRight size={17}/></button>
    </div>}
  </div>
}

export const matches = (order: Order, search: string) =>
  (order.id + ' ' + order.city + ' ' + order.customer + ' ' + (countries[order.country] ?? order.country))
    .toLowerCase().includes(search.trim().toLowerCase())

export function TripList({routes, onSelect}: {routes: Trip[]; onSelect: (id: number) => void}) {
  return <div className="trip-list">
    <h3>Viajes</h3>
    {routes.map(r => <div key={r.id}>
      <button className="trip-row" onClick={() => onSelect(r.id)}>
        <span className="trip-icon"><Truck size={16}/></span><span><b>Camión {r.truck} · viaje {r.number}</b>
          <small>{r.stops.length} paradas · {numbers.format(Math.round(r.km))} km</small></span><ChevronRight size={16}/>
      </button>
    </div>)}
  </div>
}

export function TripStops({trip}: {trip: Trip}) {
  return <ol className="stops" aria-label="Paradas del viaje">{trip.stops.map((stop, i) => <li key={i}>
    <span className="stop-index">{i + 1}</span><div><b>{stop.city}</b><small>Pedido #{stop.order}</small></div>
    <div><b>{when(stop.arrival)}</b><small>Límite {when(stop.deadline)}</small></div>
  </li>)}
    <li className="timing"><Clock3 size={15}/> <span>Salida {when(trip.departure)} · Regreso {when(trip.return)}</span></li>
  </ol>
}
