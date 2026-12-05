"""Estilo común de la interfaz: colores con significado, CSS, cabeceras, indicadores y gráficos.

El tema base (fuente, fondo, color principal, barra lateral) está en .streamlit/config.toml.
Aquí solo se añade lo que el tema no cubre y los componentes que se repiten en todas las páginas.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

import altair as alt
import streamlit as st

# ---------------------------------------------------------------------------
# Colores. Cada uno tiene un único significado en toda la aplicación.
# Paletas comprobadas para daltonismo (separación CVD >= 8) y contraste >= 3:1 sobre blanco.
# ---------------------------------------------------------------------------
TENUE = "#64748B"
PRINCIPAL = "#2563EB"
FUENTE = "Inter, system-ui, sans-serif"

PAISES = {"ES": "#2563EB", "PT": "#059669", "AD": "#7C3AED"}
NOMBRE_PAIS = {"ES": "España", "PT": "Portugal", "AD": "Andorra"}
REGIMENES = {"Ambiente": "#B45309", "Refrigerado": "#2563EB", "Congelado": "#7C3AED"}
CAMIONES = {"12 t": "#2563EB", "18 t": "#059669", "40 t": "#7C3AED"}

PALETAS = {
    "light": {"tinta": "#0F172A", "tenue": TENUE, "linea": "#E2E8F0", "superficie": "#FFFFFF", "superficie2": "#F8FAFC",
              "rejilla": "#E9EEF6", "tag_fondo": "#EFF5FF", "acento": PRINCIPAL, "sombra": "#0F172A09",
              "ok": "#047857", "aviso": "#B45309", "critico": "#B91C1C"},
    "dark": {"tinta": "#F1F5F9", "tenue": "#A0AFC4", "linea": "#263449", "superficie": "#111C2E", "superficie2": "#172439",
             "rejilla": "#24324A", "tag_fondo": "#1A2F52", "acento": "#8DB4FF", "sombra": "#00000024",
             "ok": "#52D1A5", "aviso": "#FDBA62", "critico": "#FB8B92"},
}
ESTILOS = Path(__file__).with_name("tema.css")


def tema() -> str:
    """'dark' si el usuario ha elegido el tema oscuro, si no 'light'."""
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001 - versiones sin st.context.theme
        return "light"


def paleta() -> dict:
    return PALETAS[tema()]


def aplicar_estilo() -> None:
    p = paleta()
    variables = {
        "scheme": tema(), "ink": p["tinta"], "muted": p["tenue"], "line": p["linea"], "surface": p["superficie"],
        "soft": p["superficie2"], "tag": p["tag_fondo"], "accent": p["acento"], "shadow": p["sombra"],
        "ok": p["ok"], "warn": p["aviso"], "error": p["critico"],
    }
    css = "".join(f"--rp-{nombre}:{valor};" for nombre, valor in variables.items())
    st.html(f"<style>:root{{{css}}}\n{ESTILOS.read_text(encoding='utf-8')}</style>")


def cabecera(seccion: str, titulo: str, descripcion: str = "", contexto: str = "") -> None:
    """Cabecera de página: sección, título, una línea de qué hace la página y un dato de contexto a la derecha."""
    parrafo = "<p>" + escape(descripcion) + "</p>" if descripcion else ""
    st.html(f"""<div class="cab"><div><div class="ruta">{escape(seccion)}</div><h1>{escape(titulo)}</h1>
        {parrafo}</div>
        <div class="contexto">{escape(contexto)}</div></div>""")


def indicadores(items: list[tuple], *, iconos: tuple[str, ...] = ()) -> None:
    """Tarjetas de indicadores. Cada item: (etiqueta, valor[, nota[, tono]]) con tono '', 'ok', 'aviso' o 'critico'.

    El valor puede llevar unidad separada con '|': "22|camiones".
    """
    celdas = []
    for i, it in enumerate(items):
        etiqueta, valor = it[0], str(it[1])
        nota = it[2] if len(it) > 2 else ""
        tono = it[3] if len(it) > 3 else ""
        num, _, unidad = valor.partition("|")
        html_unidad = "<small>" + escape(unidad) + "</small>" if unidad else ""
        html_nota = "<div class='n " + tono + "'>" + escape(nota) + "</div>" if nota else ""
        icono = f"<span class='rp-icon' aria-hidden='true'>{escape(iconos[i])}</span>" if i < len(iconos) else ""
        celdas.append(f"<div class='{tono}'>{icono}<div class='l'>{escape(etiqueta)}</div>"
                      f"<div class='v'>{escape(num)}{html_unidad}</div>{html_nota}</div>")
    clase = "ind ind--inicio" if iconos else "ind"
    st.html(f"<div class='{clase}' style='--n:{len(items)}'>{''.join(celdas)}</div>")


def seccion(titulo: str, nota: str = "") -> None:
    st.html(f"<div class='sec'><h3>{escape(titulo)}</h3><span>{escape(nota)}</span></div>")


def pasos(etapas: tuple[str, ...], actual: int, *, salida=st) -> None:
    items = [f'<span{" aria-current=step" if n == actual else ""}>{escape(etapa)}</span>'
             for n, etapa in enumerate(etapas, start=1)]
    salida.html(f'<div class="rp-pasos" aria-label="Progreso">{"".join(items)}</div>')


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
