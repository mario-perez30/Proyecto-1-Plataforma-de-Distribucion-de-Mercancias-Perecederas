import { ChevronLeft, ChevronRight, Clock3, Search, Truck, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { countries, countryName, numbers, when } from './types'
import { plural, t } from './i18n'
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
    <div className="dialog-title"><h2>{title}</h2><button aria-label={t('Cerrar')} onClick={() => ref.current?.close()}><X size={20}/></button></div>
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
  return <label className="search"><Search size={16}/><input aria-label={t('Buscar pedidos')} placeholder={t('Buscar pedido, cliente o ciudad')}
    value={value} onChange={e => change(e.target.value)}/>{value && <button aria-label={t('Limpiar búsqueda')} onClick={() => change('')}><X size={14}/></button>}</label>
}

export function Pagination({page, size, total, onPage, singular = 'resultado', plural: many = 'resultados'}: {
  page: number; size: number; total: number; onPage: (page: number) => void; singular?: string; plural?: string
}) {
  const start = (page - 1) * size
  const end = Math.min(page * size, total)
  return <div className="list-pagination">
    <span role="status">{total ? t('{start}–{end} de ', {start: start + 1, end}) : ''}{numbers.format(total)} {t(total === 1 ? singular : many)}</span>
    {total > size && <div>
      <button className="btn btn-compact" aria-label={t('Página anterior')} disabled={page === 1} onClick={() => onPage(page - 1)}><ChevronLeft size={17}/></button>
      <button className="btn btn-compact" aria-label={t('Página siguiente')} disabled={end >= total} onClick={() => onPage(page + 1)}><ChevronRight size={17}/></button>
    </div>}
  </div>
}

export const matches = (order: Order, search: string) =>
  (order.id + ' ' + order.city + ' ' + order.customer + ' ' + (countries[order.country] ?? order.country) + ' ' + countryName(order.country))
    .toLowerCase().includes(search.trim().toLowerCase())

export function TripList({routes, onSelect}: {routes: Trip[]; onSelect: (id: number) => void}) {
  return <div className="trip-list">
    <h3>{t('Viajes')}</h3>
    {routes.map(r => <div key={r.id}>
      <button className="trip-row" onClick={() => onSelect(r.id)}>
        <span className="trip-icon"><Truck size={16}/></span><span><b>{t('Camión {truck} · viaje {number}', {truck: r.truck, number: r.number})}</b>
          <small>{plural(r.stops.length, '{n} parada', '{n} paradas')} · {numbers.format(Math.round(r.km))} km</small></span><ChevronRight size={16}/>
      </button>
    </div>)}
  </div>
}

export function TripStops({trip}: {trip: Trip}) {
  return <ol className="stops" aria-label={t('Paradas del viaje')}>{trip.stops.map((stop, i) => <li key={i}>
    <span className="stop-index">{i + 1}</span><div><b>{stop.city}</b><small>{t('Pedido #{id}', {id: stop.order})}</small></div>
    <div><b>{when(stop.arrival)}</b><small>{t('Límite {date}', {date: when(stop.deadline)})}</small></div>
  </li>)}
    <li className="timing"><Clock3 size={15}/> <span>{t('Salida {out} · Regreso {back}', {out: when(trip.departure), back: when(trip.return)})}</span></li>
  </ol>
}
