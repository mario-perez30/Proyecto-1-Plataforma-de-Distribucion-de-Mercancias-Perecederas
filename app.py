"""Interfaz del prototipo: planificador de rutas de IA DELIVERY SL.

Ejecutar con:  .venv/Scripts/streamlit run app.py

Menú lateral, por secciones:
    Operación      Resumen, Mapa de la red y Simulación (el camión se mueve por el mapa con su conductor,
                   carga, velocidad, pausas y descansos).
    Planificación  Planificar rutas con uno de los cinco algoritmos y Comparar escenarios guardados.
    Datos          Pedidos, Nuevo pedido, Productos y destinos, Flota y conductores.
    Configuración  Parámetros de costes, normativa y combustible.

El tema (colores, tipografía) está en .streamlit/config.toml y los componentes comunes en interfaz/estilo.py.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from interfaz.estilo import (paleta, tema, CAMIONES, NOMBRE_PAIS, PAISES, PRINCIPAL, REGIMENES, TENUE, aplicar_estilo, cabecera,
                             ETIQUETA_MILES, euros, euros_corto, indicadores, leyenda, miles, mostrar, seccion)
from optimizador.datos import cargar_escenario, conectar, listar_escenarios, listar_tipos_vehiculo
from optimizador.persistencia import guardar_solucion
from optimizador.planificador import planificar
from optimizador.simulacion import cargar_rutas, carga_de_pedidos, datos_animacion, trazados_de_viaje, viaje_de_ruta

st.set_page_config(page_title="IA DELIVERY · Planificación de reparto", page_icon=":material/local_shipping:",
                   layout="wide")
aplicar_estilo()

CARPETA = Path(__file__).parent / "interfaz"
PLANTILLA_SIMULACION = CARPETA / "simulacion.html"
PLANTILLA_RED = CARPETA / "red.html"
ALGORITMOS = {"Flota mínima y menor coste": "flota",
              "Menos viajes (generación de columnas)": "columnas", "OR-Tools": "ortools",
              "Clarke-Wright": "clarke-wright", "Envío directo (un camión por pedido)": "directo"}
NOMBRE_ALGORITMO = {v: k for k, v in ALGORITMOS.items()}
FORMATO_FECHA = "DD/MM/YYYY HH:mm"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def consulta(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Ejecuta una consulta y devuelve un DataFrame."""
    conn = conectar()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return pd.DataFrame(cur.fetchall())
    finally:
        conn.close()


def corto(tipo: str) -> str:
    """'Camión rígido frigorífico bitemperatura 12 t' -> 'Rígido 12 t'."""
    return tipo.replace("Camión rígido frigorífico bitemperatura", "Rígido") \
               .replace("Tráiler frigorífico bitemperatura", "Tráiler")


def toneladas(tipo: str) -> str:
    return tipo.rsplit(" ", 2)[-2] + " t" if tipo.endswith(" t") else tipo


@st.cache_data(show_spinner=False)
def rutas_de_planificacion(id_plan: int):
    """Escenario, matriz de km y rutas de una planificación (en caché por IdPlanificacion)."""
    conn = conectar()
    try:
        return cargar_rutas(conn, id_plan)
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def carga(ids: tuple[int, ...]) -> dict:
    conn = conectar()
    try:
        return carga_de_pedidos(conn, list(ids))
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def trazados(id_plan: int, id_ruta: int, _esc, _viaje) -> list:
    """Trazado por carretera de cada tramo de la ruta (GeometriaTramos u OSRM la primera vez)."""
    conn = conectar()
    try:
        return trazados_de_viaje(conn, _esc, _viaje)
    finally:
        conn.close()


def resumen_planes() -> pd.DataFrame:
    df = consulta("SELECT IdPlanificacion AS Plan, IdEscenario, Algoritmo, TipoVehiculo AS Camion, NumCamiones, "
                  "NumRutas AS Viajes, ROUND(KmTotales) AS Km, CosteTotal, ROUND(KgCO2 / 1000, 1) AS CO2_t, "
                  "OcupacionMediaPct, PedidosPlanificados, PedidosFueraDePlazo, TiempoCalculoSeg, FechaEjecucion "
                  "FROM vw_ResumenPlanificacion ORDER BY IdPlanificacion DESC")
    if not df.empty:
        for c in ("CosteTotal", "CO2_t", "OcupacionMediaPct", "TiempoCalculoSeg", "Km"):
            df[c] = df[c].astype(float)
    return df


def etiqueta_plan(fila) -> str:
    return f"Plan {fila['Plan']} · {fila['Algoritmo']} · {corto(fila['Camion'])} · {fila['NumCamiones']} camiones"


def abrir_simulacion(id_plan: int) -> None:
    st.session_state["plan"] = int(id_plan)
    st.switch_page(P_SIMULACION)


def tabla(df: pd.DataFrame, **kw) -> None:
    st.dataframe(df, hide_index=True, use_container_width=True, **kw)


# ---------------------------------------------------------------------------
# Conexión
# ---------------------------------------------------------------------------
try:
    _conn = conectar()
    with _conn.cursor() as _cur:
        ESCENARIOS = listar_escenarios(_cur)
        TIPOS = listar_tipos_vehiculo(_cur)
    _conn.close()
except Exception as e:  # noqa: BLE001 - se muestra cualquier fallo de conexión al usuario
    cabecera("Sin conexión", "No se puede abrir la base de datos BDIADelivery")
    st.error(f"{e}", icon=":material/database_off:")
    st.markdown("Arranca MySQL en XAMPP o configura las variables `BDIA_HOST`, `BDIA_USER` y `BDIA_PASSWORD`. "
                "Después recarga la página.")
    st.stop()


# ---------------------------------------------------------------------------
# Mapa de la red (destinos con pedidos y rutas de una planificación)
# ---------------------------------------------------------------------------
def datos_red(id_plan: int | None, con_resto: bool, id_escenario: int | None = None) -> dict:
    """JSON para interfaz/red.html: almacén, destinos con pedidos y, si hay plan, sus rutas."""
    alm = consulta("SELECT Latitud, Longitud FROM Almacenes WHERE EsPrincipal = 1").iloc[0]
    filtro = "WHERE p.IdEscenario = %s" if id_escenario else ""
    dest = consulta("SELECT d.IdDestino, d.Ciudad, d.IdPais, d.Latitud, d.Longitud, COUNT(*) AS Pedidos, "
                    "SUM(p.UnidadesTotales) AS Unidades FROM Pedidos p JOIN Destinos d ON d.IdDestino = p.IdDestino "
                    f"{filtro} GROUP BY d.IdDestino, d.Ciudad, d.IdPais, d.Latitud, d.Longitud",
                    (id_escenario,) if id_escenario else ())
    datos = {
        "almacen": {"lat": float(alm["Latitud"]), "lon": float(alm["Longitud"])},
        "destinos": [{"id": int(r.IdDestino), "ciudad": r.Ciudad, "pais": r.IdPais, "lat": float(r.Latitud),
                      "lon": float(r.Longitud), "pedidos": int(r.Pedidos), "unidades": int(r.Unidades)}
                     for r in dest.itertuples()],
        "rutas": [],
    }
    if con_resto:
        resto = consulta("SELECT Latitud, Longitud FROM Destinos WHERE IdDestino NOT IN "
                         "(SELECT DISTINCT IdDestino FROM Pedidos)")
        datos["resto"] = [[round(float(a), 4), round(float(b), 4)] for a, b in resto.itertuples(index=False)]
    if id_plan is None:
        return datos

    rutas = consulta("SELECT IdRuta, NumCamion, NumViaje, KmTotales, UnidadesCargadas FROM Rutas "
                     "WHERE IdPlanificacion = %s ORDER BY NumCamion, NumViaje", (id_plan,))
    paradas = consulta("SELECT p.IdRuta, p.Orden, p.IdDestino, d.Ciudad, d.Latitud, d.Longitud FROM ParadasRuta p "
                       "JOIN Rutas r ON r.IdRuta = p.IdRuta JOIN Destinos d ON d.IdDestino = p.IdDestino "
                       "WHERE r.IdPlanificacion = %s ORDER BY p.IdRuta, p.Orden", (id_plan,))
    # Trazados por carretera ya guardados (los que ha pedido la simulación); el resto, en línea recta
    geo = {}
    try:
        g = consulta("SELECT g.PuntoOrigen, g.PuntoDestino, g.Puntos FROM GeometriaTramos g")
        geo = {(int(a), int(b)): json.loads(p) for a, b, p in g.itertuples(index=False)} if not g.empty else {}
    except Exception:  # noqa: BLE001 - sin la tabla (script 06), todo en línea recta
        geo = {}
    a0 = (datos["almacen"]["lat"], datos["almacen"]["lon"])
    for r in rutas.itertuples():
        ps = paradas[paradas["IdRuta"] == r.IdRuta]
        nodos = [(0, a0)] + [(int(x.IdDestino), (float(x.Latitud), float(x.Longitud))) for x in ps.itertuples()] + [(0, a0)]
        linea = []
        for (ia, pa), (ib, pb) in zip(nodos, nodos[1:]):
            tramo = geo.get((ia, ib))
            puntos = [[q[0], q[1]] for q in tramo[::3]] + [[tramo[-1][0], tramo[-1][1]]] if tramo else [list(pa), list(pb)]
            linea.extend(puntos)
        datos["rutas"].append({"id": int(r.IdRuta), "camion": int(r.NumCamion), "viaje": int(r.NumViaje),
                               "km": float(r.KmTotales), "unidades": int(r.UnidadesCargadas),
                               "paradas": ps["Ciudad"].tolist(), "trazado": linea})
    return datos


def plantilla(ruta: Path, datos: dict) -> str:
    """HTML de un mapa con sus datos incrustados; con el tema oscuro, el cuerpo lleva la clase 'oscuro'."""
    html = ruta.read_text(encoding="utf-8").replace("/*__DATOS__*/null", json.dumps(datos, ensure_ascii=False))
    return html.replace("<body>", '<body class="oscuro">', 1) if tema() == "dark" else html


def mapa_red(datos: dict, alto: int, titulo: str = "", subtitulo: str = "") -> None:
    datos = {**datos, "titulo": titulo, "subtitulo": subtitulo}
    html = plantilla(PLANTILLA_RED, datos)
    components.html(html, height=alto, scrolling=False)


# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------
def pagina_resumen() -> None:
    ped = consulta("SELECT p.IdPedido, p.Estado, p.UnidadesTotales, p.ImporteTotal, p.FechaListoEnvio, "
                   "p.FechaLimiteEntrega, p.HorasDisponiblesReparto, d.Ciudad, d.IdPais, c.Nombre AS Cliente "
                   "FROM Pedidos p JOIN Destinos d ON d.IdDestino = p.IdDestino "
                   "JOIN Clientes c ON c.IdCliente = p.IdCliente")
    flota = consulta("SELECT Estado, COUNT(*) AS N FROM Vehiculos GROUP BY Estado")
    planes = resumen_planes()
    pend = ped[ped["Estado"] == "Pendiente"]
    cabecera("Operación", "Resumen",
             "Pedidos que esperan salir de Mataró, su plazo de entrega y el estado de la flota.",
             f"Datos a {date.today():%d/%m/%Y}")

    limite = pend["FechaLimiteEntrega"].min() if len(pend) else None
    disponibles = int(flota.loc[flota["Estado"] == "Disponible", "N"].sum()) if not flota.empty else 0
    mejor = planes.loc[planes["NumCamiones"].idxmin()] if not planes.empty else None
    dias = (limite - datetime.now()).days if limite is not None else None
    indicadores([
        ("Pedidos pendientes", miles(len(pend)), f"de {miles(len(ped))} registrados"),
        ("Unidades a repartir", miles(pend["UnidadesTotales"].sum())),
        ("Importe pendiente", euros_corto(float(pend["ImporteTotal"].sum()))),
        ("Primer límite de entrega", f"{limite:%d/%m}" if limite is not None else "—",
         (f"a las {limite:%H:%M} · en {dias} días" if dias >= 0 else "vencido") if dias is not None else "",
         "critico" if dias is not None and dias < 2 else "aviso" if dias is not None and dias < 4 else ""),
        ("Camiones disponibles", f"{disponibles}|de {int(flota['N'].sum()) if not flota.empty else 0}"),
        ("Flota mínima calculada", f"{int(mejor['NumCamiones'])}|camiones" if mejor is not None else "—",
         f"plan {mejor['Plan']} · {corto(mejor['Camion'])}" if mejor is not None else "sin planificaciones"),
    ])

    izq, der = st.columns([3, 2], gap="large")
    with izq:
        seccion("Destinos con pedidos", "Tamaño del punto: unidades pedidas")
        mapa_red(datos_red(None, False), 520)
    with der:
        seccion("Menos margen para entregar", "Los 10 más urgentes")
        urg = pend.sort_values(["FechaLimiteEntrega", "IdPedido"]).head(10)
        tabla(urg[["IdPedido", "Ciudad", "IdPais", "FechaLimiteEntrega", "HorasDisponiblesReparto"]],
              height=388, column_config={
                  "IdPedido": st.column_config.NumberColumn("Pedido", format="%d"),
                  "IdPais": st.column_config.TextColumn("País", width="small"),
                  "UnidadesTotales": st.column_config.NumberColumn("Uds", format="localized"),
                  "FechaLimiteEntrega": st.column_config.DatetimeColumn("Límite", format=FORMATO_FECHA),
                  "HorasDisponiblesReparto": st.column_config.ProgressColumn(
                      "Horas de reparto", format="%d h", min_value=0, max_value=168, color=PRINCIPAL),
              })
        seccion("Unidades por país")
        por_pais = pend.groupby("IdPais").agg(Pedidos=("IdPedido", "count"), Unidades=("UnidadesTotales", "sum")) \
                       .reset_index()
        por_pais["País"] = por_pais["IdPais"].map(NOMBRE_PAIS)
        barras = alt.Chart(por_pais).mark_bar(cornerRadiusEnd=3, height=16).encode(
            x=alt.X("Unidades:Q", title="Unidades", axis=alt.Axis(labelExpr=ETIQUETA_MILES, tickCount=4)),
            y=alt.Y("País:N", title=None, sort="-x"),
            color=alt.Color("IdPais:N", scale=alt.Scale(domain=list(PAISES), range=list(PAISES.values())), legend=None),
            tooltip=[alt.Tooltip("País:N"), alt.Tooltip("Pedidos:Q"), alt.Tooltip("Unidades:Q", format=",.0f")])
        texto = barras.mark_text(align="left", dx=5, color=TENUE, fontSize=11).encode(
            text=alt.Text("Pedidos:Q", format="d"), color=alt.value(TENUE))
        mostrar(barras + texto, 110)
        st.caption("La cifra junto a cada barra es el número de pedidos.")


# ---------------------------------------------------------------------------
# Mapa de la red
# ---------------------------------------------------------------------------
def pagina_mapa() -> None:
    cabecera("Operación", "Mapa de la red",
             "Destinos de España, Portugal y Andorra y las rutas de una planificación. "
             "Haz clic en una ruta de la lista para resaltarla.")
    planes = resumen_planes()
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    opciones = [None] + planes["Plan"].tolist()
    previo = st.session_state.get("plan")
    defecto = opciones.index(previo) if previo is not None and previo in opciones else (1 if len(opciones) > 1 else 0)
    id_plan = c1.selectbox("Planificación", opciones, index=defecto,
                           format_func=lambda i: "Solo destinos, sin rutas" if i is None
                           else etiqueta_plan(planes[planes["Plan"] == i].iloc[0]))
    con_resto = c2.toggle("Mostrar destinos sin pedidos", value=False)
    if id_plan is None:
        mapa_red(datos_red(None, con_resto), 640)
        return
    st.session_state["plan"] = id_plan
    fila = planes[planes["Plan"] == id_plan].iloc[0]
    datos = datos_red(int(id_plan), con_resto, int(fila["IdEscenario"]))
    mapa_red(datos, 640, f"{len(datos['rutas'])} viajes · {fila['NumCamiones']} camiones",
             f"{corto(fila['Camion'])} · {miles(fila['Km'])} km · {euros(fila['CosteTotal'])}")
    st.caption("Los tramos que ya se han reproducido en la simulación se dibujan por carretera; "
               "el resto, en línea recta entre paradas.")
    if st.button("Abrir esta planificación en la simulación", icon=":material/play_circle:"):
        abrir_simulacion(int(id_plan))


# ---------------------------------------------------------------------------
# Simulación en tiempo real
# ---------------------------------------------------------------------------
def pagina_simulacion() -> None:
    cabecera("Operación", "Simulación de un viaje",
             "Reproduce un viaje guardado: posición del camión, horas de conducción, pausas y descansos "
             "según el Reglamento (CE) 561/2006, carga a bordo y entregas.")
    planes = resumen_planes()
    if planes.empty:
        st.info("Todavía no hay planificaciones. Calcula una en Planificar rutas.", icon=":material/info:")
        return
    ids = planes["Plan"].tolist()
    defecto = ids.index(st.session_state["plan"]) if st.session_state.get("plan") in ids else 0
    id_plan = st.selectbox("Planificación", ids, index=defecto,
                           format_func=lambda i: etiqueta_plan(planes[planes["Plan"] == i].iloc[0]))
    st.session_state["plan"] = id_plan

    with st.spinner("Cargando rutas…"):
        esc, km, rutas = rutas_de_planificacion(int(id_plan))

    lista = pd.DataFrame([{
        "Camión": r["NumCamion"], "Viaje": r["NumViaje"], "Matrícula": r["Matricula"] or "—",
        "Conductor": r["Conductor"] or "Sin asignar",
        "Ruta": " – ".join([p["Ciudad"] for p in r["Paradas"]]),
        "Paradas": len(r["Paradas"]), "Unidades": r["UnidadesCargadas"], "Km": round(float(r["KmTotales"])),
        "Salida": r["FechaSalida"], "Regreso": r["FechaRegreso"],
    } for r in rutas])

    seccion("Viajes de la planificación", "Selecciona una fila para reproducirla")
    sel = st.dataframe(lista, hide_index=True, use_container_width=True, height=212, on_select="rerun",
                       selection_mode="single-row", key=f"rutas_{id_plan}", column_config={
                           "Unidades": st.column_config.NumberColumn(format="localized"),
                           "Km": st.column_config.NumberColumn(format="localized"),
                           "Salida": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
                           "Regreso": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
                           "Ruta": st.column_config.TextColumn(width="large"),
                       })
    fila = sel.selection.rows[0] if sel.selection.rows else 0
    ruta = rutas[fila]

    viaje = viaje_de_ruta(esc, km, ruta)
    carga_pedidos = carga(tuple(p.pedido.id for p in viaje.paradas))
    with st.spinner("Trazando la ruta por carretera…"):
        geo = trazados(int(id_plan), int(ruta["IdRuta"]), esc, viaje)
    if not any(geo):
        st.warning("Sin conexión con el servicio de rutas: el trayecto se dibuja en línea recta.",
                   icon=":material/wifi_off:")
    datos = datos_animacion(esc, viaje, ruta, carga_pedidos, geo)
    html = plantilla(PLANTILLA_SIMULACION, datos)
    seccion(f"Camión {ruta['NumCamion']} · viaje {ruta['NumViaje']}",
            f"{viaje.salida:%d/%m %H:%M} – {viaje.regreso:%d/%m %H:%M}")
    components.html(html, height=548, scrolling=False)

    pausas = sum(1 for e in viaje.eventos if e["tipo"] == "pausa")
    descansos = sum(1 for e in viaje.eventos if e["tipo"] == "descanso")
    margen = min((p.pedido.limite - p.llegada).total_seconds() / 3600 for p in viaje.paradas)
    indicadores([
        ("Paradas", str(len(viaje.paradas))),
        ("Horas al volante", f"{miles(viaje.horas_conduccion, 1)}|h"),
        ("Pausas · descansos", f"{pausas} · {descansos}"),
        ("Margen mínimo", f"{miles(margen)}|h", "hasta el límite",
         "critico" if margen < 0 else "aviso" if margen < 12 else "ok"),
        ("Coste del viaje", euros(viaje.coste_total)),
        ("CO2", f"{miles(viaje.kg_co2)}|kg"),
    ])

    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        seccion("Qué transporta", "Unidades por familia y régimen de temperatura")
        filas = [{"Pedido": p.pedido.id, "Destino": ruta["Paradas"][i]["Ciudad"], "Familia": c["categoria"],
                  "Temperatura": c["regimen"], "Unidades": c["unidades"], "Líneas": c["lineas"]}
                 for i, p in enumerate(viaje.paradas) for c in carga_pedidos.get(p.pedido.id, [])]
        tabla(pd.DataFrame(filas), height=min(300, 35 * (len(filas) + 1) + 3), column_config={
            "Pedido": st.column_config.NumberColumn(format="%d"),
            "Unidades": st.column_config.NumberColumn(format="localized")})
        leyenda(REGIMENES)
    with c2:
        seccion("Itinerario", "Llegada frente al límite de entrega")
        tabla(pd.DataFrame([{
            "#": n, "Destino": ruta["Paradas"][n - 1]["Ciudad"], "Llegada": p.llegada, "Límite": p.pedido.limite,
            "Margen": (p.pedido.limite - p.llegada).total_seconds() / 3600,
        } for n, p in enumerate(viaje.paradas, start=1)]), height=35 * (len(viaje.paradas) + 1) + 3, column_config={
            "Llegada": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
            "Límite": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
            "Margen": st.column_config.NumberColumn("Margen (h)", format="%.0f")})


# ---------------------------------------------------------------------------
# Planificar
# ---------------------------------------------------------------------------
def pagina_planificar() -> None:
    cabecera("Planificación", "Planificar rutas",
             "Calcula las rutas, los viajes de cada camión y la flota propia mínima para un escenario de pedidos.")
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([2, 3, 3, 1])
        esc_sel = c1.selectbox("Escenario", ESCENARIOS,
                               format_func=lambda e: f"{e['Nombre']} · {e['Pedidos']} pedidos")
        tipo_sel = c2.selectbox("Camión (flota homogénea)", TIPOS,
                                format_func=lambda t: f"{corto(t['TipoVehiculo'])} · {miles(t['CapacidadUnidades'])} uds"
                                                      f" · {miles(float(t['CosteTotalKm']), 2)} €/km")
        alg_nombre = c3.selectbox("Algoritmo", list(ALGORITMOS))
        segundos = c4.number_input("Segundos", 5, 300, 60, help="Tiempo máximo de búsqueda (aproximado). "
                                   "Con OR-Tools, por cada grupo de pedidos listos a la vez. "
                                   "Con el tráiler de 40 t, más tiempo puede dar un resultado mejor.")
        extra = 0
        if ALGORITMOS[alg_nombre] == "flota":
            extra = st.number_input("Camiones de más, para entregar antes", 0, 10, 0,
                                    help="Después de buscar la flota mínima, se añaden estos camiones y se reparten "
                                         "los mismos viajes para que los pedidos lleguen antes. El coste no cambia.")
        b1, b2 = st.columns([1, 4], vertical_alignment="center")
        calcular = b1.button("Calcular rutas", type="primary", icon=":material/route:", use_container_width=True)
        guardar = b2.checkbox("Guardar la planificación (necesario para verla en el mapa y en la simulación)", value=True)

    if calcular:
        with st.spinner("Calculando rutas, flota mínima y conductores…"):
            conn = conectar()
            try:
                esc = cargar_escenario(conn, esc_sel["IdEscenario"], tipo_sel["IdTipoVehiculo"])
                sol = planificar(esc, ALGORITMOS[alg_nombre], segundos=int(segundos), camiones_extra=int(extra))
                id_plan = guardar_solucion(conn, esc, sol) if guardar else None
            finally:
                conn.close()
        st.session_state["ultima"] = (esc, sol, id_plan)

    if "ultima" not in st.session_state:
        st.caption("Elige escenario, camión y algoritmo y pulsa Calcular rutas. "
                   "«Flota mínima y menor coste» es el que responde a la pregunta del enunciado.")
        return
    esc, sol, id_plan = st.session_state["ultima"]
    ahorro = sol.coste_externalizado - sol.coste_total

    seccion("Resultado", f"{sol.algoritmo} · {corto(esc.tipo.nombre)} · calculado en {sol.tiempo_calculo_s:.1f} s"
            + (f" · guardado como plan {id_plan}" if id_plan else " · sin guardar"))
    indicadores([
        ("Camiones", str(sol.num_camiones)),
        ("Viajes", str(len(sol.viajes))),
        ("Km totales", miles(sol.km_total)),
        ("Coste flota propia", euros(sol.coste_total)),
        ("Frente a externalizar", euros(abs(ahorro)), "de ahorro" if ahorro > 0 else "de sobrecoste",
         "ok" if ahorro > 0 else "critico"),
        ("Fuera de plazo", str(sol.pedidos_fuera_plazo), "pedidos", "critico" if sol.pedidos_fuera_plazo else "ok"),
        ("CO2", f"{miles(sol.kg_co2 / 1000, 1)}|t"),
    ])
    entrega = [(p.llegada - p.pedido.listo).total_seconds() / 3600 for v in sol.viajes for p in v.paradas]
    indicadores([
        ("Entrega media", f"{miles(sol.entrega_media_h, 1)}|h", "desde que el pedido está listo"),
        ("Entrega más tardía", f"{miles(max(entrega, default=0), 1)}|h"),
        ("Vida útil mínima al llegar", f"{miles(sol.vida_util_minima_h, 1)}|h", "el pedido que llega más justo"),
        ("Conductores", str(sol.parametros_algoritmo.get("conductores_necesarios", "—")),
         "con descansos y límites semanales"),
    ])
    if sol.garantia:
        if sol.demostrado:
            st.success(sol.garantia, icon=":material/verified:")
        else:
            st.info(sol.garantia, icon=":material/info:")
    if id_plan and st.button(f"Ver el plan {id_plan} en la simulación", icon=":material/play_circle:"):
        abrir_simulacion(id_plan)

    filas = [{"Camión": f"Camión {c:02d}", "Viaje": nv, "Salida": v.salida, "Regreso": v.regreso,
              "Pedidos": ", ".join(map(str, v.ids_pedidos)), "Unidades": v.unidades,
              "Ocupación": 100 * v.unidades / esc.tipo.capacidad, "Km": round(v.km_total),
              "Coste": round(v.coste_total), "Holgura": round(v.holgura_h, 1)}
             for c, indices in enumerate(sol.camiones, start=1)
             for nv, v in ((nv, sol.viajes[i]) for nv, i in enumerate(indices, start=1))]
    df = pd.DataFrame(filas)

    seccion("Calendario de la flota", "Cada barra es un viaje: de la salida de Mataró al regreso")
    gantt = alt.Chart(df).mark_bar(height=11, cornerRadius=2, color=PRINCIPAL).encode(
        x=alt.X("Salida:T", title=None, axis=alt.Axis(format="%d/%m %Hh", labelAngle=0, tickCount=8)),
        x2="Regreso:T",
        y=alt.Y("Camión:N", title=None, sort="ascending", axis=alt.Axis(labelFontSize=10)),
        tooltip=[alt.Tooltip("Camión:N"), alt.Tooltip("Viaje:Q"),
                 alt.Tooltip("Salida:T", format="%d/%m %H:%M"), alt.Tooltip("Regreso:T", format="%d/%m %H:%M"),
                 alt.Tooltip("Pedidos:N"), alt.Tooltip("Km:Q", format=",.0f"),
                 alt.Tooltip("Ocupación:Q", format=".0f", title="Ocupación %")])
    mostrar(gantt, max(160, 18 * sol.num_camiones + 40))

    seccion("Viajes", f"{len(df)} viajes")
    tabla(df, column_config={
        "Salida": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
        "Regreso": st.column_config.DatetimeColumn(format=FORMATO_FECHA),
        "Unidades": st.column_config.NumberColumn(format="localized"),
        "Ocupación": st.column_config.ProgressColumn("Ocupación", format="%.0f %%", min_value=0, max_value=100,
                                                     color=PRINCIPAL),
        "Km": st.column_config.NumberColumn(format="localized"),
        "Coste": st.column_config.NumberColumn("Coste (€)", format="localized"),
        "Holgura": st.column_config.NumberColumn("Holgura (h)", format="%.1f"),
    })


# ---------------------------------------------------------------------------
# Comparar escenarios
# ---------------------------------------------------------------------------
def pagina_comparativa() -> None:
    cabecera("Planificación", "Comparar escenarios",
             "Coste, camiones y emisiones de todas las planificaciones guardadas, por algoritmo y tipo de camión.")
    res = resumen_planes()
    if res.empty:
        st.info("Todavía no hay planificaciones guardadas.", icon=":material/info:")
        return
    res["Camión"] = res["Camion"].map(toneladas)
    res["Etiqueta"] = "Plan " + res["Plan"].astype(str) + " · " + res["Algoritmo"] + " · " + res["Camión"]
    mejor = res.loc[res["CosteTotal"].idxmin()]
    menos = res.loc[res["NumCamiones"].idxmin()]
    indicadores([
        ("Planificaciones", str(len(res))),
        ("Menor coste", euros(mejor["CosteTotal"]), f"plan {mejor['Plan']} · {mejor['Algoritmo']} · {mejor['Camión']}"),
        ("Menos camiones", f"{int(menos['NumCamiones'])}|camiones", f"plan {menos['Plan']} · {menos['Camión']}"),
        ("Menos CO2", f"{miles(res['CO2_t'].min(), 1)}|t"),
        ("Pedidos fuera de plazo", str(int(res["PedidosFueraDePlazo"].max())), "peor caso",
         "critico" if res["PedidosFueraDePlazo"].max() else "ok"),
    ])

    color = alt.Color("Camión:N", legend=None, scale=alt.Scale(domain=list(CAMIONES), range=list(CAMIONES.values())))
    leyenda({f"Camión de {t}": c for t, c in CAMIONES.items()})
    tip = [alt.Tooltip("Etiqueta:N", title="Plan"), alt.Tooltip("NumCamiones:Q", title="Camiones"),
           alt.Tooltip("Viajes:Q"), alt.Tooltip("CosteTotal:Q", title="Coste €", format=",.0f"),
           alt.Tooltip("CO2_t:Q", title="CO2 t", format=".1f"), alt.Tooltip("OcupacionMediaPct:Q", title="Ocupación %")]

    c1, c2 = st.columns([1, 1], gap="large")
    with c1:
        seccion("Coste frente a camiones", "Abajo a la izquierda, mejor")
        puntos = alt.Chart(res).mark_circle(size=110, opacity=1, stroke=paleta()["superficie"], strokeWidth=1.5).encode(
            x=alt.X("NumCamiones:Q", title="Camiones", scale=alt.Scale(zero=False, padding=12),
                    axis=alt.Axis(tickMinStep=1, format="d")),
            y=alt.Y("CosteTotal:Q", title="Coste total (€)", scale=alt.Scale(zero=False, padding=12),
                    axis=alt.Axis(labelExpr=ETIQUETA_MILES)),
            color=color, tooltip=tip)
        rotulos = puntos.mark_text(align="left", dx=8, dy=-6, fontSize=10.5).encode(
            text="Plan:N", color=alt.value(TENUE))
        mostrar(puntos + rotulos, 320)
    with c2:
        seccion("Coste total por planificación", "Ordenado de menor a mayor")
        barras = alt.Chart(res).mark_bar(cornerRadiusEnd=3, height=14).encode(
            x=alt.X("CosteTotal:Q", title="Coste total (€)", axis=alt.Axis(labelExpr=ETIQUETA_MILES, tickCount=5)),
            y=alt.Y("Etiqueta:N", title=None, sort="x", axis=alt.Axis(labelLimit=260)),
            color=color, tooltip=tip)
        mostrar(barras, max(200, 26 * len(res) + 60))

    c3, c4 = st.columns([1, 1], gap="large")
    with c3:
        seccion("Emisiones de CO2", "Toneladas por planificación")
        mostrar(alt.Chart(res).mark_bar(cornerRadiusEnd=3, height=14).encode(
            x=alt.X("CO2_t:Q", title="CO2 (t)"), y=alt.Y("Etiqueta:N", title=None, sort="x",
                                                        axis=alt.Axis(labelLimit=260)),
            color=color, tooltip=tip), max(200, 26 * len(res) + 60))
    with c4:
        seccion("Ocupación media de la caja", "Porcentaje de la capacidad usada")
        mostrar(alt.Chart(res).mark_bar(cornerRadiusEnd=3, height=14).encode(
            x=alt.X("OcupacionMediaPct:Q", title="Ocupación media (%)", scale=alt.Scale(domain=[0, 100])),
            y=alt.Y("Etiqueta:N", title=None, sort="-x", axis=alt.Axis(labelLimit=260)),
            color=color, tooltip=tip), max(200, 26 * len(res) + 60))

    seccion("Todas las planificaciones")
    res["CosteTotal"] = res["CosteTotal"].round()
    tabla(res.drop(columns=["Etiqueta", "Camion", "IdEscenario"]), column_config={
        "Plan": st.column_config.NumberColumn(format="%d"),
        "NumCamiones": st.column_config.NumberColumn("Camiones"),
        "Km": st.column_config.NumberColumn(format="localized"),
        "CosteTotal": st.column_config.NumberColumn("Coste (€)", format="localized"),
        "CO2_t": st.column_config.NumberColumn("CO2 (t)", format="%.1f"),
        "OcupacionMediaPct": st.column_config.ProgressColumn("Ocupación", format="%.0f %%", min_value=0, max_value=100,
                                                     color=PRINCIPAL),
        "PedidosPlanificados": st.column_config.NumberColumn("Pedidos"),
        "PedidosFueraDePlazo": st.column_config.NumberColumn("Fuera de plazo"),
        "TiempoCalculoSeg": st.column_config.NumberColumn("Cálculo (s)", format="%.1f"),
        "FechaEjecucion": st.column_config.DatetimeColumn("Calculado", format=FORMATO_FECHA),
    }, column_order=["Plan", "Algoritmo", "Camión", "NumCamiones", "Viajes", "Km", "CosteTotal", "CO2_t",
                     "OcupacionMediaPct", "PedidosPlanificados", "PedidosFueraDePlazo", "TiempoCalculoSeg",
                     "FechaEjecucion"])
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    plan = a.selectbox("Abrir una planificación", res["Plan"].tolist(),
                       format_func=lambda i: etiqueta_plan(res[res["Plan"] == i].iloc[0]))
    if b.button("Ver en la simulación", icon=":material/play_circle:", use_container_width=True):
        abrir_simulacion(int(plan))


# ---------------------------------------------------------------------------
# Pedidos
# ---------------------------------------------------------------------------
def pagina_pedidos() -> None:
    cabecera("Datos", "Pedidos",
             "Pedidos con sus fechas de fabricación, caducidad y límite de entrega, y las horas que quedan para repartir.")
    ped = consulta("SELECT p.IdPedido, p.IdEscenario, c.Nombre AS Cliente, d.Ciudad, d.IdPais AS Pais, p.NumLineas, "
                   "p.UnidadesTotales, p.ImporteTotal, p.Prioridad, p.FechaPedido, p.FechaInicioFabricacion, "
                   "p.FechaListoEnvio, p.FechaCaducidad, p.FechaLimiteEntrega, p.HorasDisponiblesReparto, p.Estado "
                   "FROM Pedidos p JOIN Clientes c ON c.IdCliente = p.IdCliente "
                   "JOIN Destinos d ON d.IdDestino = p.IdDestino ORDER BY p.FechaLimiteEntrega, p.IdPedido")
    ped["ImporteTotal"] = ped["ImporteTotal"].astype(float)
    f1, f2, f3, f4 = st.columns([3, 2, 3, 1.3], vertical_alignment="bottom")
    paises = f1.multiselect("País", sorted(ped["Pais"].unique()), default=sorted(ped["Pais"].unique()),
                            format_func=lambda x: NOMBRE_PAIS.get(x, x))
    estados = f2.multiselect("Estado", sorted(ped["Estado"].unique()), default=sorted(ped["Estado"].unique()))
    texto = f3.text_input("Buscar", placeholder="Cliente, ciudad o número de pedido")
    if f4.button("Nuevo pedido", icon=":material/add:", use_container_width=True):
        st.switch_page(P_NUEVO)
    ped = ped[ped["Pais"].isin(paises) & ped["Estado"].isin(estados)]
    if texto:
        t = texto.strip().lower()
        ped = ped[ped["Cliente"].str.lower().str.contains(t, regex=False) | ped["Ciudad"].str.lower().str.contains(
            t, regex=False) | ped["IdPedido"].astype(str).eq(t)]
    horas_min = int(ped["HorasDisponiblesReparto"].min()) if len(ped) else 0
    indicadores([
        ("Pedidos", miles(len(ped))),
        ("Líneas", miles(ped["NumLineas"].sum())),
        ("Unidades", miles(ped["UnidadesTotales"].sum())),
        ("Importe", euros_corto(float(ped["ImporteTotal"].sum()))),
        ("Horas de reparto (mínimo)", f"{horas_min}|h", "para el pedido más justo",
         "critico" if horas_min < 24 else "aviso" if horas_min < 72 else ""),
    ])
    tabla(ped, height=560, column_config={
        "IdPedido": st.column_config.NumberColumn("Pedido", format="%d"),
        "IdEscenario": st.column_config.NumberColumn("Esc.", format="%d", width="small"),
        "Pais": st.column_config.TextColumn("País", width="small"),
        "NumLineas": st.column_config.NumberColumn("Líneas"),
        "UnidadesTotales": st.column_config.NumberColumn("Unidades", format="localized"),
        "ImporteTotal": st.column_config.NumberColumn("Importe (€)", format="localized"),
        "FechaPedido": st.column_config.DatetimeColumn("Pedido el", format=FORMATO_FECHA),
        "FechaInicioFabricacion": st.column_config.DateColumn("Fabricación", format="DD/MM/YYYY"),
        "FechaListoEnvio": st.column_config.DateColumn("Listo", format="DD/MM/YYYY"),
        "FechaCaducidad": st.column_config.DatetimeColumn("Caducidad", format=FORMATO_FECHA),
        "FechaLimiteEntrega": st.column_config.DatetimeColumn("Límite de entrega", format=FORMATO_FECHA),
        "HorasDisponiblesReparto": st.column_config.ProgressColumn("Horas de reparto", format="%d h", min_value=0,
                                                                   max_value=168, color=PRINCIPAL),
    })


def pagina_nuevo_pedido() -> None:
    """Alta de un pedido: cliente, destino, fecha, prioridad y líneas (producto y cantidad)."""
    cabecera("Datos", "Nuevo pedido",
             "Alta de un pedido con sus líneas. La base de datos calcula las fechas de fabricación, "
             "caducidad y límite de entrega.")
    clientes = consulta("SELECT IdCliente, Nombre, CIF FROM Clientes ORDER BY Nombre")
    destinos = consulta("SELECT d.IdDestino, d.Ciudad, d.Direccion, d.IdPais, p.Nombre AS Provincia "
                        "FROM Destinos d JOIN Provincias p ON p.IdProvincia = d.IdProvincia "
                        "ORDER BY d.IdPais, p.Nombre, d.Ciudad, d.IdDestino")
    productos = consulta("SELECT p.IdProducto, p.Nombre, c.Nombre AS Familia, r.Nombre AS Temperatura, "
                         "p.PrecioVenta, p.TiempoFabricacionMedioDias AS Fab, p.CaducidadDias AS Cad "
                         "FROM Productos p JOIN Categorias c ON c.IdCategoria = p.IdCategoria "
                         "JOIN RegimenesTemperatura r ON r.IdRegimen = c.IdRegimen ORDER BY p.Nombre")
    lineas: list[dict] = st.session_state.setdefault("lineas_pedido", [])

    if "pedido_creado" in st.session_state:
        p, carretera = st.session_state.pop("pedido_creado")
        st.success(f"Pedido {p['IdPedido']} creado: {p['NumLineas']} líneas, {miles(p['UnidadesTotales'])} uds, "
                   f"{euros(float(p['ImporteTotal']))}. Listo para envío el {p['FechaListoEnvio']:%d/%m/%Y}, "
                   f"caduca el {p['FechaCaducidad']:%d/%m/%Y} y debe entregarse antes del "
                   f"{p['FechaLimiteEntrega']:%d/%m/%Y %H:%M}.", icon=":material/check_circle:")
        if not carretera:
            st.warning("No se han podido calcular los tramos por carretera del destino (sin conexión con OSRM): "
                       "hasta que se calculen, el optimizador usará distancias en línea recta.",
                       icon=":material/wifi_off:")
        if st.button("Planificar ahora", icon=":material/route:"):
            st.switch_page(P_PLANIFICAR)

    seccion("1. Cliente y destino")
    with st.container(border=True):
        c1, c2, c3 = st.columns(3)
        cliente = c1.selectbox("Cliente", clientes.to_dict("records"), format_func=lambda c: f"{c['Nombre']} · {c['CIF']}")
        pais = c2.selectbox("País", sorted(destinos["IdPais"].unique()), format_func=lambda x: NOMBRE_PAIS.get(x, x))
        provincia = c3.selectbox("Provincia / distrito / parroquia",
                                 sorted(destinos[destinos["IdPais"] == pais]["Provincia"].unique()))
        opciones = destinos[(destinos["IdPais"] == pais) & (destinos["Provincia"] == provincia)].to_dict("records")
        destino = st.selectbox("Destino (centro logístico del cliente)", opciones,
                               format_func=lambda d: f"{d['Ciudad']} · {d['Direccion']} (destino {d['IdDestino']})")
        c4, c5, c6, c7 = st.columns([2, 2, 1, 2])
        escenario = c4.selectbox("Escenario", ESCENARIOS, format_func=lambda e: f"{e['Nombre']} ({e['Tipo']})")
        dia = c5.date_input("Fecha del pedido", value=date.today(), format="DD/MM/YYYY")
        hora = c6.time_input("Hora", value=time(9, 0))
        prioridad = c7.slider("Prioridad (1 = máxima)", 1, 5, 3)

    seccion("2. Líneas del pedido", "Hasta 500 unidades por línea")
    with st.container(border=True):
        a, b, c, d = st.columns([2, 4, 1, 1], vertical_alignment="bottom")
        familia = a.selectbox("Familia", sorted(productos["Familia"].unique()))
        producto = b.selectbox(
            "Producto", productos[productos["Familia"] == familia].to_dict("records"),
            format_func=lambda p: f"{p['Nombre']} · {p['PrecioVenta']} € · fabricación {p['Fab']} d · caduca a los {p['Cad']} d")
        cantidad = c.number_input("Cantidad", 1, 500, 100)
        if d.button("Añadir", icon=":material/add:", use_container_width=True):
            existente = next((x for x in lineas if x["IdProducto"] == producto["IdProducto"]), None)
            if existente:
                existente["Cantidad"] = min(500, existente["Cantidad"] + int(cantidad))
            else:
                lineas.append({"IdProducto": producto["IdProducto"], "Producto": producto["Nombre"],
                               "Familia": producto["Familia"], "Temperatura": producto["Temperatura"],
                               "Precio": float(producto["PrecioVenta"]), "Fab": int(producto["Fab"]),
                               "Cad": int(producto["Cad"]), "Cantidad": int(cantidad)})

        if not lineas:
            st.caption("Todavía no hay líneas. Elige un producto y pulsa Añadir.")
            return
        editado = st.data_editor(
            pd.DataFrame(lineas), num_rows="dynamic", hide_index=True, use_container_width=True, key="editor_lineas",
            column_config={"Cantidad": st.column_config.NumberColumn(min_value=1, max_value=500, step=1),
                           "Precio": st.column_config.NumberColumn("Precio (€)", format="%.2f"),
                           "Fab": st.column_config.NumberColumn("Fabricación (d)"),
                           "Cad": st.column_config.NumberColumn("Caducidad (d)")},
            disabled=["IdProducto", "Producto", "Familia", "Temperatura", "Precio", "Fab", "Cad"])
        lineas[:] = editado.dropna(subset=["IdProducto"]).to_dict("records")
        if not lineas:
            return

    unidades = sum(int(x["Cantidad"]) for x in lineas)
    importe = sum(int(x["Cantidad"]) * x["Precio"] for x in lineas)
    listo = dia + timedelta(days=1 + max(x["Fab"] for x in lineas))
    caduca = listo + timedelta(days=min(x["Cad"] for x in lineas))
    seccion("3. Revisión")
    indicadores([
        ("Líneas", str(len(lineas))),
        ("Unidades", miles(unidades)),
        ("Importe", euros(importe, 2)),
        ("Listo para envío", f"{listo:%d/%m/%Y}", "estimado"),
        ("Caducidad", f"{caduca:%d/%m/%Y}", "estimada, la del producto más perecedero"),
    ])
    if unidades > max(t["CapacidadUnidades"] for t in TIPOS):
        st.warning("El pedido no cabe en ningún tipo de camión: el enunciado exige entregarlo en un solo vehículo.",
                   icon=":material/warning:")

    g1, g2, _ = st.columns([1, 1, 4])
    if g2.button("Vaciar líneas", icon=":material/delete:", use_container_width=True):
        lineas.clear()
        st.rerun()
    if g1.button("Guardar pedido", type="primary", icon=":material/save:", use_container_width=True):
        from optimizador.pedidos import asegurar_carretera, crear_pedido
        conn = conectar()
        try:
            pedido = crear_pedido(conn, cliente["IdCliente"], destino["IdDestino"], escenario["IdEscenario"],
                                  [(int(x["IdProducto"]), int(x["Cantidad"])) for x in lineas],
                                  fecha=datetime.combine(dia, hora), prioridad=prioridad)
        except ValueError as e:
            st.error(str(e), icon=":material/error:")
            return
        finally:
            conn.close()
        with st.spinner("Calculando las carreteras del destino…"):
            conn = conectar()
            try:
                carretera = asegurar_carretera(conn, destino["IdDestino"])
            finally:
                conn.close()
        lineas.clear()
        st.session_state["pedido_creado"] = (pedido, carretera)
        st.rerun()


# ---------------------------------------------------------------------------
# Productos y destinos
# ---------------------------------------------------------------------------
def pagina_catalogo() -> None:
    cabecera("Datos", "Productos y destinos",
             "Catálogo de productos con su régimen de temperatura y caducidad, y centros logísticos de los clientes.")
    t1, t2 = st.tabs(["Productos", "Destinos"])
    with t1:
        prod = consulta("SELECT p.IdProducto, p.Nombre, c.Nombre AS Familia, r.Nombre AS Temperatura, "
                        "CONCAT(ROUND(r.TempMinC), ' a ', ROUND(r.TempMaxC), ' °C') AS Rango, p.PrecioVenta, "
                        "p.TiempoFabricacionMedioDias AS Fab, p.CaducidadDias AS Cad, "
                        "COALESCE(SUM(l.Cantidad), 0) AS Pedidas "
                        "FROM Productos p JOIN Categorias c ON c.IdCategoria = p.IdCategoria "
                        "JOIN RegimenesTemperatura r ON r.IdRegimen = c.IdRegimen "
                        "LEFT JOIN LineasPedido l ON l.IdProducto = p.IdProducto "
                        "GROUP BY p.IdProducto, p.Nombre, c.Nombre, r.Nombre, r.TempMinC, r.TempMaxC, p.PrecioVenta, "
                        "p.TiempoFabricacionMedioDias, p.CaducidadDias ORDER BY c.Nombre, p.Nombre")
        prod["PrecioVenta"] = prod["PrecioVenta"].astype(float)
        prod["Pedidas"] = prod["Pedidas"].astype(int)
        regs = st.segmented_control("Régimen de temperatura", list(REGIMENES), selection_mode="multi",
                                    default=list(REGIMENES))
        vista = prod[prod["Temperatura"].isin(regs or list(REGIMENES))]
        indicadores([
            ("Productos", miles(len(vista))),
            ("Familias", str(vista["Familia"].nunique())),
            ("Caducidad más corta", f"{int(vista['Cad'].min()) if len(vista) else 0}|días"),
            ("Fabricación más larga", f"{int(vista['Fab'].max()) if len(vista) else 0}|días"),
        ])
        izq, der = st.columns([3, 2], gap="large")
        with izq:
            tabla(vista, height=480, column_config={
                "IdProducto": st.column_config.NumberColumn("Id", format="%d", width="small"),
                "PrecioVenta": st.column_config.NumberColumn("Precio (€)", format="%.2f"),
                "Fab": st.column_config.NumberColumn("Fabricación (d)"),
                "Cad": st.column_config.NumberColumn("Caducidad (d)"),
                "Pedidas": st.column_config.NumberColumn("Uds pedidas", format="localized"),
            })
        with der:
            seccion("Caducidad por familia", "Días desde que el producto está listo")
            fam = vista.groupby(["Familia", "Temperatura"], as_index=False)["Cad"].min()
            mostrar(alt.Chart(fam).mark_bar(cornerRadiusEnd=3, height=14).encode(
                x=alt.X("Cad:Q", title="Caducidad mínima (días)"),
                y=alt.Y("Familia:N", title=None, sort="x"),
                color=alt.Color("Temperatura:N", scale=alt.Scale(domain=list(REGIMENES), range=list(REGIMENES.values())),
                                title="Régimen"),
                tooltip=["Familia", "Temperatura", alt.Tooltip("Cad:Q", title="Días")]), 30 * len(fam) + 70)
    with t2:
        dest = consulta("SELECT d.IdDestino, d.Ciudad, pr.Nombre AS Provincia, d.IdPais, d.CodigoPostal, d.Direccion, "
                        "d.HoraApertura, d.HoraCierre, d.TiempoDescargaMin, d.DistanciaKmOrigen, "
                        "COUNT(p.IdPedido) AS Pedidos FROM Destinos d "
                        "JOIN Provincias pr ON pr.IdProvincia = d.IdProvincia "
                        "LEFT JOIN Pedidos p ON p.IdDestino = d.IdDestino "
                        "GROUP BY d.IdDestino, d.Ciudad, pr.Nombre, d.IdPais, d.CodigoPostal, d.Direccion, "
                        "d.HoraApertura, d.HoraCierre, d.TiempoDescargaMin, d.DistanciaKmOrigen "
                        "ORDER BY d.IdPais, pr.Nombre, d.Ciudad")
        for c in ("HoraApertura", "HoraCierre"):
            dest[c] = dest[c].map(lambda v: f"{int(v.total_seconds() // 3600):02d}:{int(v.total_seconds() % 3600 // 60):02d}"
                                  if pd.notna(v) else "")
        dest["DistanciaKmOrigen"] = dest["DistanciaKmOrigen"].astype(float)
        a, b, c = st.columns([2, 3, 1], vertical_alignment="bottom")
        paises = a.multiselect("País", list(PAISES), default=list(PAISES), format_func=NOMBRE_PAIS.get,
                               key="dest_pais")
        busca = b.text_input("Buscar", placeholder="Ciudad, provincia o código postal", key="dest_busca")
        solo = c.toggle("Solo con pedidos", value=False)
        vista = dest[dest["IdPais"].isin(paises)]
        if busca:
            t = busca.strip().lower()
            vista = vista[vista["Ciudad"].str.lower().str.contains(t, regex=False)
                          | vista["Provincia"].str.lower().str.contains(t, regex=False)
                          | vista["CodigoPostal"].astype(str).str.startswith(t)]
        if solo:
            vista = vista[vista["Pedidos"] > 0]
        indicadores([(NOMBRE_PAIS[p], miles(int((vista["IdPais"] == p).sum())), "destinos") for p in PAISES]
                    + [("Con pedidos", miles(int((vista["Pedidos"] > 0).sum()))),
                       ("Más lejano", f"{miles(vista['DistanciaKmOrigen'].max() if len(vista) else 0)}|km",
                        "en línea recta desde Mataró")])
        tabla(vista, height=520, column_config={
            "IdDestino": st.column_config.NumberColumn("Id", format="%d", width="small"),
            "IdPais": st.column_config.TextColumn("País", width="small"),
            "CodigoPostal": st.column_config.TextColumn("CP"),
            "HoraApertura": st.column_config.TextColumn("Abre"),
            "HoraCierre": st.column_config.TextColumn("Cierra"),
            "TiempoDescargaMin": st.column_config.NumberColumn("Descarga (min)"),
            "DistanciaKmOrigen": st.column_config.NumberColumn("Km a Mataró", format="localized"),
        })


# ---------------------------------------------------------------------------
# Flota y conductores
# ---------------------------------------------------------------------------
def pagina_flota() -> None:
    cabecera("Datos", "Flota y conductores",
             "Camiones y conductores de la empresa y el trabajo de cada uno en una planificación.")
    planes = resumen_planes()
    id_plan = st.selectbox("Trabajo en la planificación", planes["Plan"].tolist() if not planes.empty else [None],
                           format_func=lambda i: etiqueta_plan(planes[planes["Plan"] == i].iloc[0]) if i else "—")
    cam = consulta(
        "SELECT v.Matricula, t.Nombre AS Tipo, v.KmActuales, v.Estado, COUNT(r.IdRuta) AS Viajes, "
        "ROUND(COALESCE(SUM(r.KmTotales), 0)) AS KmPlan "
        "FROM Vehiculos v JOIN TiposVehiculo t ON t.IdTipoVehiculo = v.IdTipoVehiculo "
        "LEFT JOIN Rutas r ON r.IdVehiculo = v.IdVehiculo AND r.IdPlanificacion = %s "
        "GROUP BY v.IdVehiculo, v.Matricula, t.Nombre, v.KmActuales, v.Estado ORDER BY Viajes DESC, v.IdVehiculo",
        (id_plan,))
    con = consulta(
        "SELECT c.Nombre, c.CosteHoraEmpresa AS EurHora, COUNT(r.IdRuta) AS Viajes, "
        "ROUND(COALESCE(SUM(r.HorasConduccion), 0), 1) AS HorasVolante, ROUND(COALESCE(SUM(r.KmTotales), 0)) AS Km "
        "FROM Conductores c LEFT JOIN Rutas r ON r.IdConductor = c.IdConductor AND r.IdPlanificacion = %s "
        "GROUP BY c.IdConductor, c.Nombre, c.CosteHoraEmpresa ORDER BY Viajes DESC, c.Nombre",
        (id_plan,))
    cam["Tipo"] = cam["Tipo"].map(corto)
    for c in ("KmPlan", "KmActuales"):
        cam[c] = cam[c].astype(float)
    for c in ("EurHora", "HorasVolante", "Km"):
        con[c] = con[c].astype(float)
    indicadores([
        ("Camiones", str(len(cam)), " · ".join(f"{n} {t}" for t, n in cam["Tipo"].value_counts().sort_index().items())),
        ("Disponibles", str(int((cam["Estado"] == "Disponible").sum()))),
        ("Camiones con viajes", str(int((cam["Viajes"] > 0).sum())), "en esta planificación"),
        ("Conductores", str(len(con))),
        ("Conductores con viajes", str(int((con["Viajes"] > 0).sum())), "en esta planificación"),
    ])
    c1, c2 = st.columns(2, gap="large")
    with c1:
        seccion("Camiones")
        tabla(cam, height=460, column_config={
            "KmActuales": st.column_config.NumberColumn("Km actuales", format="localized"),
            "KmPlan": st.column_config.NumberColumn("Km en el plan", format="localized"),
        })
    with c2:
        seccion("Conductores")
        tabla(con, height=460, column_config={
            "EurHora": st.column_config.NumberColumn("€/hora", format="%.2f"),
            "HorasVolante": st.column_config.ProgressColumn("Horas al volante", format="%.1f h", min_value=0, color=PRINCIPAL,
                                                            max_value=max(1.0, float(con["HorasVolante"].max()))),
            "Km": st.column_config.NumberColumn(format="localized"),
        })
    st.caption("Nombres, DNI y matrículas ficticios (database/05_flota_conductores.sql).")


# ---------------------------------------------------------------------------
# Parámetros
# ---------------------------------------------------------------------------
def pagina_parametros() -> None:
    cabecera("Configuración", "Parámetros",
             "Costes por kilómetro, normativa de conducción y precios de combustible que usa el optimizador. "
             "Se cambian en la base de datos.")
    costes = consulta("SELECT TipoVehiculo, CapacidadUnidades, PrecioNetoLitro, CosteCombustibleKm, CostePeajeKm, "
                      "CosteMantenimientoKm, CosteFijoKm, CosteConductorKm, CosteTotalKm, KgCO2Km "
                      "FROM vw_CosteKmTipoVehiculo")
    costes["TipoVehiculo"] = costes["TipoVehiculo"].map(corto)
    seccion("Coste por km de cada camión", "Euros por kilómetro")
    partes = {"CosteCombustibleKm": "Combustible", "CostePeajeKm": "Peajes", "CosteMantenimientoKm": "Mantenimiento",
              "CosteFijoKm": "Fijos", "CosteConductorKm": "Conductor"}
    largo = costes.melt(id_vars="TipoVehiculo", value_vars=list(partes), var_name="Partida", value_name="EurKm")
    largo["Partida"] = largo["Partida"].map(partes)
    largo["EurKm"] = largo["EurKm"].astype(float)
    izq, der = st.columns([2, 3], gap="large")
    with izq:
        mostrar(alt.Chart(largo).mark_bar(height=18, stroke=paleta()["superficie"], strokeWidth=1.5).encode(
            x=alt.X("sum(EurKm):Q", title="€/km"),
            y=alt.Y("TipoVehiculo:N", title=None),
            color=alt.Color("Partida:N", title=None, sort=list(partes.values()),
                            scale=alt.Scale(domain=list(partes.values()),
                                            range=["#2B6CB0", "#C05621", "#2F855A", "#6B46C1", "#B7791F"])),
            order=alt.Order("Partida:N"),
            tooltip=["TipoVehiculo", "Partida", alt.Tooltip("EurKm:Q", format=".3f", title="€/km")]), 170)
    with der:
        tabla(costes, column_config={
            "TipoVehiculo": st.column_config.TextColumn("Camión"),
            "CapacidadUnidades": st.column_config.NumberColumn("Capacidad (uds)", format="localized"),
            "PrecioNetoLitro": st.column_config.NumberColumn("€/litro", format="%.3f"),
            **{k: st.column_config.NumberColumn(v, format="%.3f") for k, v in partes.items()},
            "CosteTotalKm": st.column_config.NumberColumn("Total €/km", format="%.3f"),
            "KgCO2Km": st.column_config.NumberColumn("kg CO2/km", format="%.3f"),
        })
    a, b = st.columns([3, 2], gap="large")
    with a:
        seccion("Parámetros del sistema")
        tabla(consulta("SELECT Clave, Valor, Unidad, Descripcion FROM ParametrosSistema ORDER BY Clave"), height=420,
              column_config={"Descripcion": st.column_config.TextColumn("Descripción", width="large")})
    with b:
        seccion("Precios de combustible")
        tabla(consulta("SELECT pc.IdPais AS País, tc.Nombre AS Combustible, pc.FechaDesde AS Desde, "
                       "pc.PrecioLitro, pc.Fuente FROM PreciosCombustible pc "
                       "JOIN TiposCombustible tc ON tc.IdCombustible = pc.IdCombustible ORDER BY pc.IdPais, tc.Nombre"),
              column_config={"PrecioLitro": st.column_config.NumberColumn("€/litro", format="%.3f"),
                                         "Desde": st.column_config.DateColumn(format="DD/MM/YYYY")})
    st.caption("Los valores económicos son referencias orientativas.")


# ---------------------------------------------------------------------------
# Navegación
# ---------------------------------------------------------------------------
P_RESUMEN = st.Page(pagina_resumen, title="Resumen", icon=":material/dashboard:", url_path="resumen", default=True)
P_MAPA = st.Page(pagina_mapa, title="Mapa de la red", icon=":material/map:", url_path="mapa")
P_SIMULACION = st.Page(pagina_simulacion, title="Simulación", icon=":material/local_shipping:", url_path="simulacion")
P_PLANIFICAR = st.Page(pagina_planificar, title="Planificar rutas", icon=":material/route:", url_path="planificar")
P_COMPARAR = st.Page(pagina_comparativa, title="Comparar escenarios", icon=":material/compare_arrows:",
                     url_path="comparar")
P_PEDIDOS = st.Page(pagina_pedidos, title="Pedidos", icon=":material/inventory_2:", url_path="pedidos")
P_NUEVO = st.Page(pagina_nuevo_pedido, title="Nuevo pedido", icon=":material/add_box:", url_path="nuevo-pedido")
P_CATALOGO = st.Page(pagina_catalogo, title="Productos y destinos", icon=":material/category:", url_path="catalogo")
P_FLOTA = st.Page(pagina_flota, title="Flota y conductores", icon=":material/badge:", url_path="flota")
P_PARAMETROS = st.Page(pagina_parametros, title="Parámetros", icon=":material/tune:", url_path="parametros")

st.logo(str(CARPETA / "marca-lateral.svg"), size="large")  # la barra lateral es oscura en los dos temas

navegacion = st.navigation({
    "Operación": [P_RESUMEN, P_MAPA, P_SIMULACION],
    "Planificación": [P_PLANIFICAR, P_COMPARAR],
    "Datos": [P_PEDIDOS, P_NUEVO, P_CATALOGO, P_FLOTA],
    "Configuración": [P_PARAMETROS],
})

def selector_tema() -> None:
    """Icono arriba a la derecha que abre un menú con tema claro y tema oscuro.

    Streamlit guarda el tema elegido en el navegador (localStorage), una clave por ruta; se escribe para
    todas las páginas y se recarga para que el tema se aplique en toda la aplicación."""
    icono = ":material/dark_mode:" if tema() == "dark" else ":material/light_mode:"
    opciones = [("Light", "Tema claro", ":material/light_mode:"), ("Dark", "Tema oscuro", ":material/dark_mode:")]
    elegido = None
    with st.container(key="selector_tema"):      # colocado arriba a la derecha por CSS (interfaz/estilo.py)
        with st.popover("", icon=icono):
            for valor, texto, ico in opciones:
                if st.button(texto, icon=ico, type="tertiary", key=f"tema_{valor}", width="stretch"):
                    elegido = valor
    if elegido:
        rutas = ["/"] + ["/" + p.url_path for p in (P_RESUMEN, P_MAPA, P_SIMULACION, P_PLANIFICAR, P_COMPARAR,
                                                     P_PEDIDOS, P_NUEVO, P_CATALOGO, P_FLOTA, P_PARAMETROS)]
        components.html(f"""<script>
          const w = window.parent, base = w.location.pathname.replace(/\\/[^/]*$/, "");
          for (const r of {json.dumps(rutas)}) w.localStorage.setItem("stActiveTheme-" + (base + r).replace("//", "/") + "-v2", {json.dumps(json.dumps(elegido))});
          w.location.reload();
        </script>""", height=0)

selector_tema()

with st.sidebar:
    st.html(f"""<div class="pie"><span class="punto"></span>BDIADelivery conectada<br>
        {len(ESCENARIOS)} escenario{'s' if len(ESCENARIOS) != 1 else ''} · {len(TIPOS)} tipos de camión<br>
        Proyecto 1 · Máster FP IA y Big Data (Stucom)</div>""")

navegacion.run()
