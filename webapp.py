"""API y servidor local de RoutePulse. El cálculo y la persistencia viven en optimizador."""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from flask import Flask, abort, request, send_from_directory
from flask.json.provider import DefaultJSONProvider
from pymysql import MySQLError
from werkzeug.exceptions import HTTPException

from optimizador.datos import cargar_escenario, conectar, listar_escenarios, listar_tipos_vehiculo
from optimizador.importacion_pedidos import importar_pedidos, leer_plantilla, validar_catalogo
from optimizador.modelo import Escenario, Solucion
from optimizador.pedidos import crear_pedido
from optimizador.persistencia import guardar_solucion
from optimizador.planificador import ALGORITMOS, planificar
from optimizador.simulacion import carga_de_pedidos, cargar_rutas, datos_animacion, trazados_de_viaje, viaje_de_ruta

RAIZ = Path(__file__).resolve().parent
DIST = RAIZ / "frontend" / "dist"
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 9 * 1024**2


class JSON(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, timedelta):
            return str(value)
        return DefaultJSONProvider.default(value)


app.json = JSON(app)


@dataclass
class Borrador:
    escenario: Escenario
    solucion: Solucion
    apto: bool
    vence: float
    guardado: int | None = None


borradores: dict[str, Borrador] = {}
cerrojo = Lock()


@app.errorhandler(ValueError)
def error_datos(error):
    return {"error": str(error)}, 400


@app.errorhandler(MySQLError)
def error_base(error):
    app.logger.warning("La operación SQL falló (código %s)", error.args[0])
    return {"error": "No se pudo completar la operación en la base de datos."}, 503


@app.errorhandler(HTTPException)
def error_http(error):
    return {"error": error.description}, error.code


def filas(sql: str, params: tuple = ()):
    with closing(conectar()) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def entero(valor, desde=1, hasta=2**31 - 1):
    if type(valor) is not int or not desde <= valor <= hasta:
        raise ValueError(f"Se esperaba un número entero entre {desde} y {hasta}.")
    return valor


@app.get("/api/workspace")
def workspace():
    with closing(conectar()) as conn, conn.cursor() as cur:
        escenarios = listar_escenarios(cur)
        tipos = listar_tipos_vehiculo(cur)
        identificador = request.args.get("scenario", type=int)
        if identificador is None and escenarios:
            identificador = escenarios[0]["IdEscenario"]
        cur.execute("SELECT Latitud AS lat, Longitud AS lon, Ciudad AS city FROM Almacenes WHERE EsPrincipal=1")
        almacen = cur.fetchone()
        cur.execute("SELECT COUNT(*) AS available FROM Vehiculos WHERE Estado='Disponible'")
        disponibles = cur.fetchone()["available"]
        cur.execute(
            "SELECT p.IdPedido AS id, p.Estado AS status, p.Prioridad AS priority, p.UnidadesTotales AS units, "
            "p.NumLineas AS `lines`, p.ImporteTotal AS amount, p.FechaPedido AS ordered, p.FechaInicioFabricacion AS production, "
            "p.FechaListoEnvio AS ready, p.FechaLimiteEntrega AS deadline, p.FechaCaducidad AS expiry, "
            "c.Nombre AS customer, d.Ciudad AS city, d.IdPais AS country, d.IdDestino AS destination, "
            "d.Latitud AS lat, d.Longitud AS lon FROM Pedidos p JOIN Clientes c USING(IdCliente) JOIN Destinos d USING(IdDestino) "
            "WHERE p.IdEscenario=%s ORDER BY p.FechaLimiteEntrega IS NULL, p.FechaLimiteEntrega, p.IdPedido", (identificador,))
        pedidos = list(cur.fetchall())
    return {"scenario": identificador, "scenarios": escenarios, "vehicles": tipos, "depot": almacen,
            "orders": pedidos, "available": disponibles}


@app.post("/api/calculate")
def calcular():
    datos = request.get_json()
    escenario = entero(datos.get("scenario"))
    tipo = entero(datos.get("vehicle"))
    segundos = entero(datos.get("seconds", 15), 5, 300)
    extra = entero(datos.get("extra", 0), 0, 10)
    algoritmo = datos.get("algorithm", "flota")
    if algoritmo not in ALGORITMOS:
        raise ValueError("Selecciona un método de cálculo disponible.")
    refinar_coste = datos.get("refineCost", False)
    refinar_llegadas = datos.get("refineArrival", False)
    if type(refinar_coste) is not bool or (refinar_coste and (algoritmo != "flota" or extra)):
        raise ValueError("El objetivo de camiones y coste requiere la búsqueda de flota sin camiones adicionales.")
    if type(refinar_llegadas) is not bool or (refinar_llegadas and (algoritmo != "flota" or extra or refinar_coste)):
        raise ValueError("El objetivo de camiones y entregas requiere la búsqueda de flota sin camiones adicionales.")
    ids = datos.get("orders")
    if ids is not None and not isinstance(ids, list):
        raise ValueError("La selección de pedidos debe ser una lista.")
    with closing(conectar()) as conn:
        esc = cargar_escenario(conn, escenario, tipo, ids_pedidos=tuple(map(entero, ids)) if ids is not None else None)
    if not esc.pedidos:
        raise ValueError("No hay pedidos pendientes en el lote.")
    sol = planificar(esc, algoritmo, segundos=segundos, camiones_extra=extra,
                     refinar_coste=refinar_coste, refinar_llegadas=refinar_llegadas)
    entregas = Counter(p.pedido.id for v in sol.viajes for p in v.paradas)
    esperados = {p.id for p in esc.pedidos}
    carga = timedelta(hours=esc.params.carga_h)
    incidencias = {
        "missing": sorted(esperados - entregas.keys()),
        "duplicates": sorted(i for i, n in entregas.items() if n > 1),
        "overloaded": sum(v.unidades > esc.tipo.capacidad for v in sol.viajes),
        "early": sum(v.salida - carga < p.pedido.listo for v in sol.viajes for p in v.paradas),
        "late": sol.pedidos_fuera_plazo,
    }
    asignados = Counter(i for viajes in sol.camiones for i in viajes)
    apto = entregas.keys() == esperados and not any(incidencias.values()) and all(v.factible for v in sol.viajes)
    apto = apto and asignados == Counter(range(len(sol.viajes))) and all(
        sol.viajes[a].regreso <= sol.viajes[b].salida - carga for viajes in sol.camiones for a, b in zip(viajes, viajes[1:]))
    destinos = filas("SELECT IdDestino, Ciudad FROM Destinos")
    ciudades = {d["IdDestino"]: d["Ciudad"] for d in destinos}
    rutas = []
    for camion, indices in enumerate(sol.camiones, 1):
        for numero, i in enumerate(indices, 1):
            v = sol.viajes[i]
            rutas.append({"id": i + 1, "truck": camion, "number": numero, "km": v.km_total, "units": v.unidades,
                          "departure": v.salida, "return": v.regreso, "cost": v.coste_total, "reason": v.motivo,
                          "stops": [{"order": p.pedido.id, "city": ciudades.get(p.pedido.id_destino, ""),
                                     "lat": p.pedido.lat, "lon": p.pedido.lon, "arrival": p.llegada,
                                     "deadline": p.pedido.limite} for p in v.paradas]})
    clave = uuid4().hex
    with cerrojo:
        for antigua in [k for k, v in borradores.items() if v.vence < monotonic()]:
            borradores.pop(antigua)
        borradores[clave] = Borrador(esc, sol, apto, monotonic() + 1800)
    return {"draft": clave, "valid": apto, "checks": incidencias, "guarantee": sol.garantia,
            "optimal": sol.demostrado, "algorithm": algoritmo, "road": esc.carretera is not None,
            "orders": len(esperados), "covered": sum(entregas[i] == 1 for i in esperados),
            "trucks": sol.num_camiones, "km": sol.km_total, "cost": sol.coste_total, "external": sol.coste_externalizado,
            "deliveryMeanHours": sol.entrega_media_h,
            "investment": sol.num_camiones * esc.tipo.precio_adquisicion, "emissions": sol.kg_co2,
            "seconds": sol.tiempo_calculo_s, "capacity": esc.tipo.capacidad, "routes": rutas}


@app.post("/api/plans")
def guardar():
    propuesta = request.get_json().get("draft")
    with cerrojo:
        item = borradores.get(propuesta) if isinstance(propuesta, str) else None
        if item is None or item.vence < monotonic():
            abort(409, "Vuelve a calcular el plan antes de guardarlo.")
        if not item.apto:
            abort(409, "Revisa las incidencias del plan antes de guardarlo.")
        if item.guardado is None:
            with closing(conectar()) as conn:
                estado = cargar_escenario(conn, item.escenario.id, item.escenario.tipo.id,
                                         ids_pedidos=tuple(p.id for p in item.escenario.pedidos))
                if estado.pedidos != item.escenario.pedidos:
                    abort(409, "Los pedidos del lote han cambiado. Calcula un plan actualizado.")
                item.guardado = guardar_solucion(conn, item.escenario, item.solucion)
        return {"id": item.guardado}


@app.get("/api/plans")
def planes():
    planes_guardados = filas(
        "SELECT IdPlanificacion AS id, IdEscenario AS scenario, Algoritmo AS algorithm, TipoVehiculo AS vehicle, "
        "NumCamiones AS trucks, NumRutas AS trips, KmTotales AS km, CosteTotal AS cost, KgCO2 AS emissions, "
        "OcupacionMediaPct AS utilization, FechaEjecucion AS date FROM vw_ResumenPlanificacion "
        "WHERE NumRutas > 0 ORDER BY IdPlanificacion DESC")
    pedidos = filas(
        "SELECT r.IdPlanificacion AS plan, p.IdPedido AS pedido, MAX(p.LlegadaPrevista > o.FechaLimiteEntrega) AS late "
        "FROM Rutas r JOIN ParadasRuta p USING(IdRuta) JOIN Pedidos o ON o.IdPedido=p.IdPedido "
        "GROUP BY r.IdPlanificacion,p.IdPedido ORDER BY r.IdPlanificacion,p.IdPedido")
    lotes = {}
    for p in pedidos:
        lotes.setdefault(p["plan"], []).append(p)
    for plan in planes_guardados:
        lote = lotes.get(plan["id"], [])
        plan["orders"] = len(lote)
        plan["cohort"] = sha256(",".join(str(p["pedido"]) for p in lote).encode()).hexdigest()
        plan["late"] = sum(p["late"] for p in lote) if all(p["late"] is not None for p in lote) else None
    return {"plans": planes_guardados}


@app.get("/api/plans/<int:identificador>")
def ver_plan(identificador):
    resultados = filas(
        "SELECT r.IdRuta AS id, r.NumCamion AS truck, r.NumViaje AS number, r.KmTotales AS km, "
        "r.UnidadesCargadas AS units, r.FechaSalida AS departure, r.FechaRegreso AS retorno, r.CosteTotal AS cost, "
        "v.Matricula AS plate, c.Nombre AS driver FROM Rutas r LEFT JOIN Vehiculos v USING(IdVehiculo) "
        "LEFT JOIN Conductores c USING(IdConductor) WHERE r.IdPlanificacion=%s ORDER BY r.NumCamion,r.NumViaje", (identificador,))
    if not resultados:
        abort(404, "La planificación no tiene viajes.")
    paradas = filas(
        "SELECT p.IdRuta AS route, p.IdPedido AS `order`, p.LlegadaPrevista AS arrival, o.FechaLimiteEntrega AS deadline, "
        "d.Ciudad AS city, d.Latitud AS lat, d.Longitud AS lon FROM ParadasRuta p JOIN Rutas r USING(IdRuta) "
        "JOIN Pedidos o ON o.IdPedido=p.IdPedido JOIN Destinos d ON d.IdDestino=p.IdDestino "
        "WHERE r.IdPlanificacion=%s ORDER BY p.IdRuta,p.Orden", (identificador,))
    por_ruta = {}
    for p in paradas:
        por_ruta.setdefault(p.pop("route"), []).append(p)
    for r in resultados:
        r["return"] = r.pop("retorno")
        r["stops"] = por_ruta.get(r["id"], [])
    return {"routes": resultados}


@app.delete("/api/plans/<int:identificador>")
def eliminar_plan(identificador):
    with cerrojo, closing(conectar()) as conn, conn.cursor() as cur:
        # Las claves foráneas eliminan las rutas y paradas en la misma transacción.
        cur.execute("DELETE FROM Planificaciones WHERE IdPlanificacion = %s", (identificador,))
        if not cur.rowcount:
            abort(404, "No se encontró la planificación.")
        conn.commit()
        for clave in [k for k, item in borradores.items() if item.guardado == identificador]:
            borradores.pop(clave)
    return {"id": identificador}


@app.get("/api/drafts/<string:clave>/trips/<int:ruta>/playback")
def reproduccion_borrador(clave, ruta):
    with cerrojo:
        item = borradores.get(clave)
        if item is None or item.vence < monotonic():
            abort(404, "Vuelve a calcular el plan para consultar sus viajes.")
    for camion, indices in enumerate(item.solucion.camiones, 1):
        if ruta - 1 in indices:
            viaje = item.solucion.viajes[ruta - 1]
            if not viaje.paradas:
                break
            esc = item.escenario
            destinos = filas("SELECT IdDestino, Ciudad, IdPais FROM Destinos")
            por_id = {d["IdDestino"]: d for d in destinos}
            actual = {"NumCamion": camion, "NumViaje": indices.index(ruta - 1) + 1, "Paradas": [
                {"IdPedido": p.pedido.id, **por_id[p.pedido.id_destino]} for p in viaje.paradas]}
            with closing(conectar()) as conn:
                trazados = trazados_de_viaje(conn, esc, viaje)
            return datos_animacion(esc, viaje, actual, {}, trazados, solo_carretera=True)
    abort(404, "No se encontró el viaje.")


@app.get("/api/plans/<int:plan>/trips/<int:ruta>/playback")
def reproduccion(plan, ruta):
    with closing(conectar()) as conn:
        esc, matriz, rutas = cargar_rutas(conn, plan)
        actual = next((r for r in rutas if r["IdRuta"] == ruta), None)
        if not actual or not actual["Paradas"]:
            abort(404, "No se encontró el viaje.")
        viaje = viaje_de_ruta(esc, matriz, actual)
        carga = carga_de_pedidos(conn, viaje.ids_pedidos)
        trazados = trazados_de_viaje(conn, esc, viaje)
    return datos_animacion(esc, viaje, actual, carga, trazados, solo_carretera=True)


@app.get("/api/orders/template")
def plantilla():
    return send_from_directory(RAIZ / "interfaz", "plantilla_pedidos.xlsx", as_attachment=True)


@app.post("/api/orders/import")
def importar():
    escenario = entero(request.form.get("scenario", type=int))
    archivo = request.files.get("file")
    if archivo is None:
        abort(400, "Selecciona la plantilla de Excel completada.")
    pedidos, errores = leer_plantilla(archivo.read())
    with closing(conectar()) as conn, conn.cursor() as cur:
        capacidad = max((t["CapacidadUnidades"] for t in listar_tipos_vehiculo(cur)), default=0)
        errores.extend(validar_catalogo(conn, escenario, pedidos, capacidad))
        confirmar = request.form.get("confirm") == "true"
        creados = importar_pedidos(conn, escenario, pedidos) if confirmar and not errores else {}
    return {"errors": [{"sheet": e.hoja, "row": e.fila, "field": e.campo, "message": e.mensaje} for e in errores],
            "orders": [{"reference": p.referencia, "client": p.cliente, "destination": p.destino, "date": p.fecha,
                        "lines": len(p.lineas), "units": p.unidades} for p in pedidos], "created": creados}


@app.post("/api/orders")
def nuevo_pedido():
    datos = request.get_json()
    lineas = [(entero(l["product"]), entero(l["quantity"], 1, 500)) for l in datos.get("lines", [])]
    with closing(conectar()) as conn:
        pedido = crear_pedido(conn, entero(datos.get("client")), entero(datos.get("destination")),
                              entero(datos.get("scenario")), lineas, fecha=datetime.fromisoformat(datos.get("date", "")),
                              prioridad=entero(datos.get("priority", 3), 1, 5))
    return {"id": pedido["IdPedido"]}, 201


@app.get("/api/catalog/<string:tipo>")
def catalogo(tipo):
    consultas = {
        "clients": "SELECT IdCliente AS id, Nombre AS name, CIF AS detail FROM Clientes WHERE Nombre LIKE %s OR CAST(IdCliente AS CHAR) = %s",
        "destinations": "SELECT IdDestino AS id, Ciudad AS name, IdPais AS detail FROM Destinos WHERE Ciudad LIKE %s OR CAST(IdDestino AS CHAR) = %s",
        "products": "SELECT IdProducto AS id, Nombre AS name, CONCAT(CaducidadDias,' días de caducidad') AS detail "
                    "FROM Productos WHERE Nombre LIKE %s OR CAST(IdProducto AS CHAR) = %s",
    }
    if tipo not in consultas:
        abort(404)
    consulta = request.args.get("q", "").strip()
    return {"items": filas(consultas[tipo] + " ORDER BY name,id LIMIT 60", (f"%{consulta}%", consulta))}


@app.get("/")
def portada():
    return send_from_directory(DIST, "index.html")


@app.get("/assets/<path:archivo>")
def recurso(archivo):
    return send_from_directory(DIST / "assets", archivo)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8082)
