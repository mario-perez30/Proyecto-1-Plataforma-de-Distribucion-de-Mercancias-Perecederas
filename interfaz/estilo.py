"""Estilo común de la interfaz: colores con significado, CSS, cabeceras, indicadores y gráficos.

El tema base (fuente, fondo, color principal, barra lateral) está en .streamlit/config.toml.
Aquí solo se añade lo que el tema no cubre y los componentes que se repiten en todas las páginas.
"""

from __future__ import annotations

from html import escape

import altair as alt
import streamlit as st

# ---------------------------------------------------------------------------
# Colores. Cada uno tiene un único significado en toda la aplicación.
# Paletas comprobadas para daltonismo (separación CVD >= 8) y contraste >= 3:1 sobre blanco.
# ---------------------------------------------------------------------------
TINTA = "#1C2321"
TENUE = "#6B7570"
LINEA = "#D6D8D1"
FONDO = "#F5F5F2"
PRINCIPAL = "#1F4E79"           # acciones, selección y ruta recorrida
AMBAR_MARCA = "#F2B544"         # acento de marca: logotipo, página activa y subrayado de títulos (no es un dato)

PAISES = {"ES": "#2B6CB0", "PT": "#C05621", "AD": "#2F855A"}
NOMBRE_PAIS = {"ES": "España", "PT": "Portugal", "AD": "Andorra"}
REGIMENES = {"Ambiente": "#B7791F", "Refrigerado": "#2B6CB0", "Congelado": "#6B46C1"}
CAMIONES = {"12 t": "#2B6CB0", "18 t": "#C05621", "40 t": "#2F855A"}

ESTADO_OK = "#2F855A"
ESTADO_AVISO = "#B7791F"
ESTADO_CRITICO = "#B42318"

FUENTE = "IBM Plex Sans, system-ui, sans-serif"
MONO = "IBM Plex Mono, ui-monospace, monospace"

# Paletas de superficie para cada tema. Los colores de dato (países, camiones...) son los mismos en los dos.
PALETAS = {
    "light": {"tinta": TINTA, "tenue": TENUE, "linea": LINEA, "superficie": "#FFFFFF", "superficie2": "#FAFAF8",
              "rejilla": "#ECEDE8", "tag_fondo": "#E3ECF5", "tag_borde": "#C3D5E8", "acento": PRINCIPAL,
              "sombra": "rgba(28,35,33,", "ok": ESTADO_OK, "aviso": ESTADO_AVISO, "critico": ESTADO_CRITICO},
    "dark": {"tinta": "#E6E8E3", "tenue": "#9AA39E", "linea": "#343B38", "superficie": "#1E2321", "superficie2": "#242A28",
             "rejilla": "#2C3230", "tag_fondo": "#1E3550", "tag_borde": "#2E4F73", "acento": "#9CC3EA",
             "sombra": "rgba(0,0,0,", "ok": "#5FBF8A", "aviso": "#E0A84A", "critico": "#F07A6E"},
}


def tema() -> str:
    """'dark' si el usuario ha elegido el tema oscuro, si no 'light'."""
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001 - versiones sin st.context.theme
        return "light"


def paleta() -> dict:
    return PALETAS[tema()]


def _css(p: dict) -> str:
    """CSS común, con los colores del tema activo (claro u oscuro)."""
    TINTA, TENUE, LINEA, SUP, SUP2 = p["tinta"], p["tenue"], p["linea"], p["superficie"], p["superficie2"]
    TAG_FONDO, TAG_BORDE, ACENTO, SOMBRA = p["tag_fondo"], p["tag_borde"], p["acento"], p["sombra"]
    ESTADO_OK, ESTADO_AVISO, ESTADO_CRITICO = p["ok"], p["aviso"], p["critico"]
    AMBAR = AMBAR_MARCA
    return f"""
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&display=swap');
  .block-container {{ padding-top: 3.2rem; padding-bottom: 3rem; max-width: 1480px; }}
  h1, h2, h3, h4 {{ letter-spacing: -0.01em; }}

  /* Cabecera de página */
  .cab {{ border-bottom: 1px solid {LINEA}; padding-bottom: .9rem; margin-bottom: 1.3rem;
          display: flex; justify-content: space-between; align-items: flex-end; gap: 24px; }}
  .cab .ruta {{ font-size: .72rem; color: {ACENTO}; margin-bottom: .3rem; text-transform: uppercase;
                letter-spacing: .09em; font-weight: 600; }}
  .cab h1 {{ font-size: 1.9rem; font-weight: 600; margin: 0; padding: 0; line-height: 1.2; }}
  .cab h1::after {{ content: ""; display: block; width: 44px; height: 3px; background: {AMBAR};
                   margin-top: .55rem; border-radius: 2px; }}
  .cab p {{ margin: .35rem 0 0; color: {TENUE}; max-width: 760px; font-size: .95rem; }}
  .cab .contexto {{ font-family: {MONO}; font-size: .78rem; color: {TENUE}; text-align: right; white-space: nowrap; }}

  /* Fila de indicadores: una regleta con separadores, no tarjetas sueltas */
  .ind {{ display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr));
          border: 1px solid {LINEA}; border-radius: 4px; background: {SUP}; margin: .2rem 0 1.2rem; }}
  .ind > div {{ padding: .7rem 1rem .75rem; border-left: 1px solid {LINEA}; min-width: 0; }}
  .ind > div:first-child {{ border-left: 0; }}
  .ind .l {{ font-size: .78rem; color: {TENUE}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .ind > div {{ border-top: 3px solid {ACENTO}; }}
  .ind > div.ok {{ border-top-color: {ESTADO_OK}; }}
  .ind > div.aviso {{ border-top-color: {ESTADO_AVISO}; }}
  .ind > div.critico {{ border-top-color: {ESTADO_CRITICO}; }}
  .ind .v {{ font-family: {MONO}; font-size: 1.55rem; font-weight: 500; color: {ACENTO}; margin-top: .2rem;
             font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .ind .v small {{ font-size: .8rem; color: {TENUE}; margin-left: .25rem; font-weight: 400; }}
  .ind .n {{ font-size: .78rem; color: {TENUE}; margin-top: .1rem; white-space: nowrap; overflow: hidden;
             text-overflow: ellipsis; }}
  .ind .n.ok {{ color: {ESTADO_OK}; }}
  .ind .n.aviso {{ color: {ESTADO_AVISO}; }}
  .ind .n.critico {{ color: {ESTADO_CRITICO}; }}

  /* Títulos de bloque */
  .sec {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px;
          margin: .4rem 0 .5rem; }}
  .sec h3 {{ font-size: 1.02rem; font-weight: 600; margin: 0; padding: 0 0 0 11px; border-left: 3px solid {AMBAR};
            line-height: 1.15; }}
  .sec span {{ font-size: .8rem; color: {TENUE}; }}

  /* Leyenda con muestras de color */
  .leyenda {{ display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: .8rem; color: {TENUE}; margin: .4rem 0; }}
  .leyenda i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px;
               vertical-align: -1px; }}

  /* Marca de la barra lateral */
  .pie {{ font-size: .75rem; color: #9FB3C8; line-height: 1.55; border-top: 1px solid rgba(255,255,255,.12);
          padding-top: .8rem; }}
  .pie .punto {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #5FA37F;
                 margin-right: 6px; vertical-align: 1px; }}

  [data-testid="stMetric"] {{ background: {SUP}; border: 1px solid {LINEA}; border-radius: 4px; padding: 10px 14px; }}
  [data-testid="stMetricValue"] {{ font-family: {MONO}; }}
  [data-testid="stVerticalBlockBorderWrapper"] {{ background: {SUP}; }}
  [data-testid="stSidebarNavSeparator"] {{ display: none; }}
  iframe {{ border-radius: 4px; }}
  /* Etiquetas de los filtros múltiples: neutras, no en rojo */
  [data-baseweb="tag"] {{ background: {TAG_FONDO} !important; border: 1px solid {TAG_BORDE}; }}
  [data-baseweb="tag"] span, [data-baseweb="tag"] svg {{ color: {ACENTO} !important; }}

  /* Profundidad: superficies blancas que se separan del fondo con sombras cortas y suaves */
  .ind, [data-testid="stMetric"], [data-testid="stDataFrame"], [data-testid="stVegaLiteChart"],
  iframe, [data-testid="stVerticalBlockBorderWrapper"] {{
      box-shadow: 0 1px 3px {SOMBRA}.08), 0 8px 22px {SOMBRA}.09); }}
  .ind {{ border-color: {LINEA}; }}
  .ind > div {{ transition: background .15s; }}
  .ind > div:hover {{ background: {SUP2}; }}
  [data-testid="stDataFrame"] {{ border-radius: 4px; background: {SUP}; }}
  [data-testid="stVegaLiteChart"] {{ border-radius: 4px; overflow: hidden; }}
  .cab {{ border-bottom: 0; box-shadow: 0 1px 0 {LINEA}, 0 2px 0 {SUP}; }}
  /* Botones con volumen y respuesta al pulsar */
  .stButton > button, .stFormSubmitButton > button, .stDownloadButton > button {{
      box-shadow: 0 1px 0 rgba(255,255,255,.6) inset, 0 1px 2px {SOMBRA}.12), 0 2px 6px {SOMBRA}.06);
      transition: box-shadow .15s, transform .05s; }}
  .stButton > button:hover, .stFormSubmitButton > button:hover {{
      box-shadow: 0 1px 0 rgba(255,255,255,.6) inset, 0 2px 4px {SOMBRA}.14), 0 6px 14px {SOMBRA}.08); }}
  .stButton > button:active, .stFormSubmitButton > button:active {{ transform: translateY(1px);
      box-shadow: 0 1px 2px {SOMBRA}.12) inset; }}
  /* Campos de formulario ligeramente hundidos */
  [data-baseweb="select"] > div, [data-baseweb="input"], [data-baseweb="textarea"] {{
      box-shadow: inset 0 1px 2px {SOMBRA}.06); }}
  /* Barra lateral separada del contenido */
  [data-testid="stSidebar"] {{ box-shadow: 4px 0 18px {SOMBRA}.12); }}
  [data-testid="stSidebarNav"] a {{ border-left: 3px solid transparent; border-radius: 0 4px 4px 0; }}
  [data-testid="stSidebarNav"] a:hover {{ background: rgba(255,255,255,.06) !important; }}
  [data-testid="stSidebarNav"] a[aria-current="page"] {{ background: rgba(255,255,255,.11) !important;
      border-left-color: {AMBAR}; }}
  [data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: #FFFFFF; }}
  [data-testid="stNavSectionHeader"] {{ text-transform: uppercase; letter-spacing: .08em; font-size: .7rem !important;
      color: #8FA8C2 !important; font-weight: 600; }}
  [data-testid="stSidebarHeader"] button, [data-testid="stSidebarCollapseButton"] button {{ color: #A9BCD0; }}
  /* Icono de apariencia (claro / oscuro): discreto, fijo arriba a la derecha */
  .st-key-selector_tema {{ position: fixed; top: .5rem; right: 3.4rem; z-index: 999991; width: auto; }}
  .st-key-selector_tema [data-testid="stPopover"] > div > button,
  .st-key-selector_tema [data-testid="stPopoverButton"] {{ border: 0; background: transparent; box-shadow: none !important;
      color: {TENUE}; padding: 4px 6px; min-height: 0; }}
  .st-key-selector_tema [data-testid="stPopoverButton"]:hover {{ color: {TINTA}; background: {SUP2}; }}
  .st-key-selector_tema [data-testid="stIconMaterial"] {{ font-size: 1.25rem; }}
  .st-key-selector_tema [data-testid="stPopoverButton"] > div > div[aria-hidden="true"] {{ display: none; }}
  /* Opciones del menú: lista sencilla, sin aspecto de botón */
  .st-key-tema_Light button, .st-key-tema_Dark button {{
      justify-content: flex-start; padding: 7px 10px; border: 0; box-shadow: none !important; border-radius: 4px; }}
  .st-key-tema_Light button:hover, .st-key-tema_Dark button:hover {{ background: {SUP2}; }}
  .st-key-tema_Light, .st-key-tema_Dark {{ margin: -4px 0; }}
  /* Pestañas */
  [data-baseweb="tab-list"] {{ box-shadow: inset 0 -1px 0 {LINEA}; }}
</style>
"""


def aplicar_estilo() -> None:
    st.html(_css(paleta()))


def cabecera(seccion: str, titulo: str, descripcion: str = "", contexto: str = "") -> None:
    """Cabecera de página: sección, título, una línea de qué hace la página y un dato de contexto a la derecha."""
    parrafo = "<p>" + escape(descripcion) + "</p>" if descripcion else ""
    st.html(f"""<div class="cab"><div><div class="ruta">{escape(seccion)}</div><h1>{escape(titulo)}</h1>
        {parrafo}</div>
        <div class="contexto">{escape(contexto)}</div></div>""")


def indicadores(items: list[tuple]) -> None:
    """Regleta de indicadores. Cada item: (etiqueta, valor[, nota[, tono]]) con tono '', 'ok', 'aviso' o 'critico'.

    El valor puede llevar unidad separada con '|': "22|camiones".
    """
    celdas = []
    for it in items:
        etiqueta, valor = it[0], str(it[1])
        nota = it[2] if len(it) > 2 else ""
        tono = it[3] if len(it) > 3 else ""
        num, _, unidad = valor.partition("|")
        html_unidad = "<small>" + escape(unidad) + "</small>" if unidad else ""
        html_nota = "<div class='n " + tono + "'>" + escape(nota) + "</div>" if nota else ""
        celdas.append(f"<div class='{tono}'><div class='l'>{escape(etiqueta)}</div>"
                      f"<div class='v'>{escape(num)}{html_unidad}</div>{html_nota}</div>")
    st.html(f"<div class='ind' style='--n:{len(items)}'>{''.join(celdas)}</div>")


def seccion(titulo: str, nota: str = "") -> None:
    st.html(f"<div class='sec'><h3>{escape(titulo)}</h3><span>{escape(nota)}</span></div>")


def leyenda(colores: dict[str, str]) -> None:
    st.html("<div class='leyenda'>" + "".join(f"<span><i style='background:{c}'></i>{escape(k)}</span>"
                                              for k, c in colores.items()) + "</div>")


# ---------------------------------------------------------------------------
# Formato de números (separador de miles español)
# ---------------------------------------------------------------------------
def miles(x: float, dec: int = 0) -> str:
    s = f"{x:,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def euros(x: float, dec: int = 0) -> str:
    return f"{miles(x, dec)} €"


def euros_corto(x: float) -> str:
    """Importe para un indicador: millones con dos decimales, si no, euros enteros ('9,27|M€')."""
    return f"{miles(x / 1e6, 2)}|M€" if abs(x) >= 1e6 else f"{miles(x)}|€"


# Etiquetas de eje con separador de miles español (Vega usa el formato inglés por defecto)
ETIQUETA_MILES = "replace(format(datum.value, ',.0f'), /,/g, '.')"


# ---------------------------------------------------------------------------
# Gráficos (Altair): ejes discretos, rejilla tenue, marcas finas
# ---------------------------------------------------------------------------
def grafico(chart: alt.Chart, alto: int = 260) -> alt.Chart:
    p = paleta()
    return (chart.properties(height=alto, width="container", background=p["superficie"],
                             padding={"left": 6, "right": 14, "top": 10, "bottom": 6})
            .configure(font=FUENTE)
            .configure_view(strokeWidth=0)
            .configure_axis(labelColor=p["tenue"], titleColor=p["tenue"], labelFontSize=11, titleFontSize=11,
                            titleFontWeight=500, domainColor=p["linea"], tickColor=p["linea"], gridColor=p["rejilla"],
                            labelFont=FUENTE, titleFont=FUENTE)
            .configure_legend(labelColor=p["tinta"], titleColor=p["tenue"], labelFontSize=11, titleFontSize=11,
                              titleFontWeight=500, symbolType="square", orient="top")
            .configure_title(fontSize=12, fontWeight=600, color=p["tinta"], anchor="start"))


def mostrar(chart: alt.Chart, alto: int = 260) -> None:
    st.altair_chart(grafico(chart, alto), use_container_width=True, theme=None)
