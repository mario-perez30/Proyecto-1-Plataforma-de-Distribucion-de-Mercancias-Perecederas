/** Logo de IA Delivery (anillo con camión). Sus colores cambian con el tema claro u oscuro. */
export function Logo({size = 44}: {size?: number}) {
  return <svg className="brand-logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
    <circle cx="32" cy="32" r="24" fill="none" stroke="var(--logo-ring)" strokeWidth="4"/>
    <g fill="none" stroke="var(--logo-truck)" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round">
      <path d="M17 37 V24 H34 V37"/><path d="M34 28 H40.5 L46 33.5 V37 H44.5"/><path d="M24.5 37 H37.5"/>
    </g>
    <circle cx="21" cy="38.5" r="3.4" fill="var(--logo-truck)"/><circle cx="41" cy="38.5" r="3.4" fill="var(--logo-truck)"/>
  </svg>
}

const icon = (ring: string, truck: string) => 'data:image/svg+xml,' + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="24" fill="none" stroke="${ring}" stroke-width="4"/>`
  + `<g fill="none" stroke="${truck}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M17 37 V24 H34 V37"/>`
  + `<path d="M34 28 H40.5 L46 33.5 V37 H44.5"/><path d="M24.5 37 H37.5"/></g><circle cx="21" cy="38.5" r="3.4" fill="${truck}"/>`
  + `<circle cx="41" cy="38.5" r="3.4" fill="${truck}"/></svg>`)
/** Icono de la pestaña del navegador para cada tema. */
export const favicons = {light: icon('#132238', '#F07D2C'), dark: icon('#F3F6FA', '#FFB472')}
