import { locale, t } from './i18n'
export type Point = { lat: number; lon: number }
export type Order = Point & {
  id: number; destination: number; city: string; country: string; customer: string; units: number
  status: string; priority: number; deadline: string | null; ordered: string; ready: string | null
  expiry: string | null; production: string | null; lines: number; amount: number
}
export type Workspace = {
  scenario: number | null; depot: Point & { city: string }; orders: Order[]; available: number
  scenarios: { IdEscenario: number; Nombre: string; Tipo: string }[]
  catalogs: {clients: number; products: number; destinations: number}
  vehicles: { IdTipoVehiculo: number; TipoVehiculo: string; CapacidadUnidades: number }[]
}
export const catalogsReady = (workspace: Workspace) => Object.values(workspace.catalogs).every(Boolean)
export type Stop = Point & { order: number; city: string; arrival: string; deadline: string | null }
export type Trip = {
  id: number; truck: number; number: number; km: number; units: number; cost: number
  departure: string; return: string; stops: Stop[]; plate?: string; driver?: string; reason?: string
}
export type Draft = {
  draft: string; valid: boolean; algorithm: string; optimal: boolean; guarantee: string; road: boolean
  orders: number; covered: number; trucks: number; km: number; cost: number; external: number
  investment: number; emissions: number; seconds: number; capacity: number; routes: Trip[]; deliveryMeanHours: number
  checks: { missing: number[]; duplicates: number[]; overloaded: number; early: number; late: number }
}
export type Saved = {
  id: number; scenario: number; vehicle: string; algorithm: string; trucks: number; trips: number
  km: number; cost: number; emissions: number; utilization: number; orders: number
  date: string; cohort: string; late: number | null; goal: PlanGoal | 'cost' | null; deliveryMeanHours: number | null
}
export const planGoals = {few: 'Usar menos camiones', arrival: 'Menos camiones y entregas más tempranas', early: 'Entregar antes'} as const
export type PlanGoal = keyof typeof planGoals
export type Playback = {
  inicio: number; fin: number; conductor: string; matricula: string; unidades: number; carretera: boolean; carretera_completa: boolean
  puntos: [number, number][]
  tramos: ({p: [number, number][]; tf: number[]; v: number[]} | null)[]
  eventos: DrivingEvent[]
}
export type DrivingEvent = { inicio: number; fin: number; tipo: string; tramo: number; f0: number; f1: number }

export async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch('/api' + url, init)
  // Si el servidor no responde con JSON (p. ej. un proxy o un error inesperado), mostramos un mensaje claro.
  const body = await res.json().catch(() => null)
  if (!res.ok || body === null) throw new Error(body?.error || t('No se pudo completar la operación.'))
  return body as T
}

export function post(data: unknown): RequestInit {
  return {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)}
}
const formats = new Map<string, Intl.NumberFormat | Intl.DateTimeFormat>()
function cached<T extends Intl.NumberFormat | Intl.DateTimeFormat>(name: string, make: (locale: string) => T): T {
  const key = name + '@' + locale()
  if (!formats.has(key)) formats.set(key, make(locale()))
  return formats.get(key) as T
}
/** Formatos que siguen el idioma elegido en Ajustes. */
export const numberFormat = (name: string, options?: Intl.NumberFormatOptions) => cached(name, l => new Intl.NumberFormat(l, options))
export const dateFormat = (name: string, options?: Intl.DateTimeFormatOptions) => cached(name, l => new Intl.DateTimeFormat(l, options))
export const numbers = {format: (value: number) => numberFormat('numbers').format(value)}
export const formatHours = (hours: number) => `${numberFormat('hours', {maximumFractionDigits: 1}).format(hours)} h`
export const euros = {format: (value: number) =>
  numberFormat('euros', {style: 'currency', currency: 'EUR', maximumFractionDigits: 0}).format(value)}
export const when = (value: string | number | null) => value === null ? '—'
  : dateFormat('stamp', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}).format(new Date(value))
export const countries: Record<string, string> = {ES: 'España', PT: 'Portugal', AD: 'Andorra'}
export const countryName = (id: string) => countries[id] ? t(countries[id]) : id
export const algorithms: Record<string, string> = {
  flota: 'Flota mínima', 'clarke-wright': 'Clarke–Wright', directo: 'Envío directo', ortools: 'OR-Tools', columnas: 'Menos viajes',
}
