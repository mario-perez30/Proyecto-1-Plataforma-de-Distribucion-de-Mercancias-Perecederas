"""Rutas por carretera real con OSRM (Open Source Routing Machine) sobre OpenStreetMap.

* Matriz de km y tiempos entre Mataró y los destinos con pedidos (API "table").
  Se calcula una vez y se guarda en database/07_matriz_carretera.sql:
      python -m optimizador.carreteras --hasta-pedido 133 --sql database/07_matriz_carretera.sql
* Trazado de cada tramo con la velocidad de cada segmento (API "route"),
  bajo demanda y en caché en la tabla GeometriaTramos.

Velocidad del camión en un segmento (o en un tramo completo):
    v_camion = min(VelocidadMaxCamionKmh, FactorVelocidadCamion x v_coche)
así el camión va a 90 km/h por autovía y más despacio por nacionales y ciudad.

Se usa el servidor público de demostración de OSRM con pocas peticiones y
pausas entre ellas. Datos de rutas (c) colaboradores de OpenStreetMap (ODbL).
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.request

from pymysql.err import ProgrammingError

OSRM = "https://router.project-osrm.org"
AGENTE = "BDIADelivery-prototipo-academico/0.1"
BLOQUE = 40           # puntos por bloque en la API table (el servidor limita a 100)
PAUSA_S = 1.0         # pausa entre peticiones al servidor público
ALMACEN = 0           # identificador del almacén principal en las tablas de carreteras


def _get(url: str, *, timeout: float = 60) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        datos = json.load(r)
    if datos.get("code") != "Ok":
        raise RuntimeError(f"OSRM respondió {datos.get('code')}: {datos.get('message', '')}")
    return datos


def _coords(puntos: list[tuple[float, float]]) -> str:
    return ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in puntos)


def velocidad_camion(v_coche_kmh: float, v_max: float = 90.0, factor: float = 0.88) -> float:
    """Velocidad del camión en un tramo a partir de la de un turismo."""
    return max(5.0, min(v_max, factor * v_coche_kmh))


def minutos_camion(km: float, minutos_coche: float, v_max: float = 90.0, factor: float = 0.88) -> float:
    """Tiempo del camión para un tramo completo (con su velocidad media de turismo)."""
    if km <= 0 or minutos_coche <= 0:
        return 0.0
    return 60 * km / velocidad_camion(km / (minutos_coche / 60), v_max, factor)


def calcular_matriz(puntos: dict[int, tuple[float, float]], v_max: float = 90.0,
                    factor: float = 0.88, *, faltantes: set[tuple[int, int]] | None = None,
                    timeout: float = 60) -> dict[tuple[int, int], tuple[float, float, float]]:
    """Km, minutos de coche y minutos de camión entre todos los pares de puntos.

    puntos: {id: (lat, lon)} con id 0 = almacén e IdDestino para los destinos.
    """
    ids = list(puntos)
    bloques = [ids[i:i + BLOQUE] for i in range(0, len(ids), BLOQUE)]
    matriz: dict[tuple[int, int], tuple[float, float, float]] = {}
    for a in bloques:
        for b in bloques:
            if faltantes is not None and not any((pa, pb) in faltantes for pa in a for pb in b):
                continue
            todos = a + [x for x in b if x not in a]
            src = ";".join(str(todos.index(x)) for x in a)
            dst = ";".join(str(todos.index(x)) for x in b)
            url = (f"{OSRM}/table/v1/driving/{_coords([puntos[x] for x in todos])}"
                   f"?sources={src}&destinations={dst}&annotations=distance,duration")
            r = _get(url, timeout=timeout)
            for i, pa in enumerate(a):
                for j, pb in enumerate(b):
                    if faltantes is not None and ((pa, pb) not in faltantes
                                                  or r["distances"][i][j] is None or r["durations"][i][j] is None):
                        continue
                    km = (r["distances"][i][j] or 0) / 1000
                    mc = (r["durations"][i][j] or 0) / 60
                    matriz[(pa, pb)] = (km, mc, minutos_camion(km, mc, v_max, factor))
            time.sleep(PAUSA_S)
    return matriz


def completar_matriz(conn, puntos: dict[int, tuple[float, float]]) -> None:
    """Completa los tramos del lote y conserva la caché de otros escenarios."""
    with conn.cursor() as cur:
        cur.execute("SELECT Clave, Valor FROM ParametrosSistema WHERE Clave IN "
                    "('UsarCarreteras', 'VelocidadMaxCamionKmh', 'FactorVelocidadCamion')")
        parametros = {fila["Clave"]: float(fila["Valor"]) for fila in cur.fetchall()}
        if parametros.get("UsarCarreteras") != 1:
            return
        marcas = ", ".join(["%s"] * len(puntos))
        try:
            cur.execute(f"SELECT PuntoOrigen, PuntoDestino FROM TramosCarretera "
                        f"WHERE PuntoOrigen IN ({marcas}) AND PuntoDestino IN ({marcas})", (*puntos, *puntos))
        except ProgrammingError as error:
            if error.args[0] == 1146:
                return
            raise
        existentes = {(fila["PuntoOrigen"], fila["PuntoDestino"]) for fila in cur.fetchall()}
    faltantes = {(a, b) for a in puntos for b in puntos if a != b} - existentes
    if not faltantes:
        return
    # Libera la instantánea de lectura antes de consultar el servicio externo.
    conn.rollback()
    try:
        matriz = calcular_matriz(puntos, parametros.get("VelocidadMaxCamionKmh", 90),
                                 parametros.get("FactorVelocidadCamion", 0.88), faltantes=faltantes, timeout=8)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError):
        return
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO TramosCarretera (PuntoOrigen, PuntoDestino, Km, MinutosCoche, MinutosCamion) "
                        "VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE PuntoOrigen = PuntoOrigen",
                        [(a, b, km, mc, mt) for (a, b), (km, mc, mt) in matriz.items()])
    conn.commit()


def trazado(origen: tuple[float, float], destino: tuple[float, float], v_max: float = 90.0,
            factor: float = 0.88) -> tuple[list[list[float]], float, float]:
    """Trazado por carretera entre dos puntos.

    Devuelve ([[lat, lon, km_acumulado, km/h del camión], ...], km, minutos de camión).
    Conserva los vértices para que el vehículo siga las curvas de la carretera.
    """
    url = (f"{OSRM}/route/v1/driving/{_coords([origen, destino])}"
           f"?overview=full&geometries=geojson&annotations=distance,duration")
    r = _get(url, timeout=12)["routes"][0]
    coords = r["geometry"]["coordinates"]
    ann = r["legs"][0]["annotation"]
    if len(coords) < 2 or len(coords) != len(ann["distance"]) + 1 or len(ann["distance"]) != len(ann["duration"]):
        raise ValueError("El trazado no coincide con las anotaciones de OSRM.")
    puntos = [[coords[0][1], coords[0][0], 0.0, 0.0]]
    km_acum, minutos = 0.0, 0.0
    for k, (d, t) in enumerate(zip(ann["distance"], ann["duration"])):
        v = velocidad_camion(d * 3.6 / t if t > 0 else v_max, v_max, factor)
        km_acum += d / 1000
        minutos += 60 * d / (1000 * v)
        lon, lat = coords[k + 1]
        puntos.append([lat, lon, round(km_acum, 6), round(v, 1)])
    return puntos, km_acum, minutos


def cargar_trazado(conn, a: int, b: int, pa: tuple[float, float], pb: tuple[float, float],
                   v_max: float = 90.0, factor: float = 0.88) -> list[list[float]] | None:
    """Trazado del tramo a -> b desde la caché GeometriaTramos o, si no está, desde OSRM.

    Devuelve None si no hay conexión con OSRM.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT Puntos FROM GeometriaTramos WHERE PuntoOrigen = %s AND PuntoDestino = %s", (a, b))
        fila = cur.fetchone()
        if fila:
            return json.loads(fila["Puntos"])
        try:
            puntos, km, minutos = trazado(pa, pb, v_max, factor)
        except (OSError, RuntimeError, ValueError, KeyError, IndexError):
            return None
        cur.execute("INSERT INTO GeometriaTramos (PuntoOrigen, PuntoDestino, Km, MinutosCamion, Puntos) "
                    "VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE PuntoOrigen = PuntoOrigen",
                    (a, b, round(km, 3), round(minutos, 2), json.dumps(puntos)))
    conn.commit()
    return puntos


def tramos_de_punto(nuevo: int, puntos: dict[int, tuple[float, float]], v_max: float = 90.0,
                    factor: float = 0.88) -> list[tuple[int, int, float, float, float]]:
    """Tramos entre un punto nuevo y todos los demás, en los dos sentidos (para un destino nuevo)."""
    otros = [p for p in puntos if p != nuevo]
    filas = []
    for i in range(0, len(otros), 80):
        bloque = otros[i:i + 80]
        coords = _coords([puntos[nuevo]] + [puntos[x] for x in bloque])
        resto = ";".join(str(k) for k in range(1, len(bloque) + 1))
        for ida in (True, False):
            src, dst = ("0", resto) if ida else (resto, "0")
            r = _get(f"{OSRM}/table/v1/driving/{coords}?sources={src}&destinations={dst}&annotations=distance,duration")
            for k, x in enumerate(bloque):
                d = r["distances"][0][k] if ida else r["distances"][k][0]
                t = r["durations"][0][k] if ida else r["durations"][k][0]
                km, mc = (d or 0) / 1000, (t or 0) / 60
                a, b = (nuevo, x) if ida else (x, nuevo)
                filas.append((a, b, round(km, 3), round(mc, 2), round(minutos_camion(km, mc, v_max, factor), 2)))
            time.sleep(PAUSA_S)
    return filas


def puntos_con_pedidos(conn, hasta_pedido: int | None = None) -> dict[int, tuple[float, float]]:
    """Almacén principal (0) y destinos que tienen algún pedido (opcionalmente, solo hasta un IdPedido)."""
    with conn.cursor() as cur:
        cur.execute("SELECT Latitud, Longitud FROM Almacenes WHERE EsPrincipal = 1")
        a = cur.fetchone()
        puntos = {ALMACEN: (float(a["Latitud"]), float(a["Longitud"]))}
        cur.execute("SELECT DISTINCT d.IdDestino, d.Latitud, d.Longitud FROM Destinos d "
                    "JOIN Pedidos p ON p.IdDestino = d.IdDestino "
                    "WHERE %s IS NULL OR p.IdPedido <= %s ORDER BY d.IdDestino", (hasta_pedido, hasta_pedido))
        for f in cur.fetchall():
            puntos[f["IdDestino"]] = (float(f["Latitud"]), float(f["Longitud"]))
    return puntos


def escribir_sql(matriz: dict[tuple[int, int], tuple[float, float, float]], ruta: str) -> None:
    filas = [f"({a}, {b}, {km:.3f}, {mc:.2f}, {mt:.2f})" for (a, b), (km, mc, mt) in sorted(matriz.items())]
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        f.write("-- =====================================================================\n"
                "-- BDIADelivery - MATRIZ DE KM Y TIEMPOS POR CARRETERA (generado)\n"
                "-- python -m optimizador.carreteras --hasta-pedido 133 --sql database/07_matriz_carretera.sql\n"
                "-- Fuente: OSRM sobre OpenStreetMap (c) colaboradores de OpenStreetMap (ODbL)\n"
                "-- Punto 0 = Mataró; resto = IdDestino. Ejecutar después de 06.\n"
                "-- =====================================================================\n\n"
                "USE `BDIADelivery`;\nSET NAMES utf8mb4;\n\n"
                "-- Datos calculados: se vacían para no mezclar tramos de coordenadas anteriores.\n"
                "-- Los trazados se vuelven a pedir a OSRM al abrir cada ruta en la simulación.\n"
                "TRUNCATE TABLE `TramosCarretera`;\nTRUNCATE TABLE `GeometriaTramos`;\n\n")
        for i in range(0, len(filas), 1000):
            f.write("INSERT INTO `TramosCarretera` (`PuntoOrigen`, `PuntoDestino`, `Km`, `MinutosCoche`, "
                    "`MinutosCamion`) VALUES\n" + ",\n".join(filas[i:i + 1000]) + ";\n")
        f.write("\nSELECT COUNT(*) AS Tramos FROM `TramosCarretera`;\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m optimizador.carreteras",
                                 description="Calcula la matriz de km y tiempos por carretera con OSRM.")
    ap.add_argument("--sql", required=True, help="Archivo SQL de salida (database/07_matriz_carretera.sql)")
    ap.add_argument("--hasta-pedido", type=int, help="Solo destinos de pedidos hasta este IdPedido "
                                                     "(133 = los del repositorio)")
    args = ap.parse_args(argv)
    from .datos import conectar
    conn = conectar()
    try:
        puntos = puntos_con_pedidos(conn, args.hasta_pedido)
    finally:
        conn.close()
    print(f"Calculando {len(puntos)} x {len(puntos)} tramos por carretera con OSRM…")
    matriz = calcular_matriz(puntos)
    escribir_sql(matriz, args.sql)
    sin_ruta = sum(1 for (a, b), (km, _, _) in matriz.items() if a != b and km == 0)
    print(f"{len(matriz)} tramos escritos en {args.sql} ({sin_ruta} sin ruta)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
