import { en } from './i18n-en'
import { favicons } from './Logo'

export type Lang = 'es' | 'en'
export type Theme = 'light' | 'dark'

const keys = {lang: 'routepulse.idioma', theme: 'routepulse.tema'}

function stored<T extends string>(key: string, options: readonly T[], fallback: T): T {
  try {
    const value = localStorage.getItem(key)
    return options.includes(value as T) ? value as T : fallback
  } catch { return fallback }
}
function store(key: string, value: string) {
  try { localStorage.setItem(key, value) } catch { /* el navegador no permite guardar preferencias */ }
}

let lang: Lang = stored(keys.lang, ['es', 'en'], 'es')
let theme: Theme = stored(keys.theme, ['light', 'dark'], 'dark')

export const getLang = () => lang
export const getTheme = () => theme
export const locale = () => lang === 'en' ? 'en-GB' : 'es-ES'

function apply() {
  const root = document.documentElement
  root.lang = lang
  root.dataset.theme = theme
  root.style.colorScheme = theme
  let favicon = document.querySelector<HTMLLinkElement>('link[rel="icon"]')
  if (!favicon) { favicon = document.createElement('link'); favicon.rel = 'icon'; document.head.append(favicon) }
  favicon.type = 'image/svg+xml'; favicon.href = favicons[theme]
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0f1b2b' : '#ffffff')
}
apply()

export function setLang(next: Lang) { lang = next; store(keys.lang, next); apply() }
export function setTheme(next: Theme) { theme = next; store(keys.theme, next); apply() }

/** Traduce un texto de la interfaz. La clave es el texto en español; admite variables {nombre}. */
export function t(text: string, vars?: Record<string, string | number>) {
  const base = lang === 'en' ? en[text] ?? text : text
  return vars ? base.replace(/\{(\w+)\}/g, (match, name: string) => name in vars ? String(vars[name]) : match) : base
}

/** Elige singular o plural: plural(n, '{n} pedido', '{n} pedidos'). */
export const plural = (count: number, one: string, many: string, vars: Record<string, string | number> = {}) =>
  t(count === 1 ? one : many, {...vars, n: vars.n ?? count})

const statuses: Record<string, [string, string]> = {
  Pendiente: ['Pendiente', 'Pending'], EnFabricacion: ['En fabricación', 'In production'], Listo: ['Listo', 'Ready'],
  EnRuta: ['En ruta', 'On the road'], Entregado: ['Entregado', 'Delivered'], Cancelado: ['Cancelado', 'Cancelled'],
}
/** Nombre visible del estado de un pedido (el valor guardado en MySQL no cambia). */
export const statusName = (status: string) => statuses[status]?.[lang === 'en' ? 1 : 0] ?? status
