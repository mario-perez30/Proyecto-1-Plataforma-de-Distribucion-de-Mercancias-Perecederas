"""Aceptación de 500 pedidos en España, Portugal y Andorra sin base de datos.

Carga en memoria (SQLite) los datos de los scripts SQL versionados (01, 03 y 07),
genera los mismos 500 pedidos sintéticos que tools/probar_carga_500_pedidos.py
(semilla 50040) y compara el envío directo, Clarke-Wright y flota con 120 s de
búsqueda y el tráiler de 40 t. Comprueba que la matriz OSRM cubre todos los tramos.

Uso, desde la raíz del repositorio:
  python -B -m tools.aceptacion_transfronteriza resultados.json

Prueba preparada por Yixin Huang el 03/12/2026 (resultado original en
analysis/resultados_transfronterizos_repeticion_2026-12-03.json).
"""

import json
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime, time
from pathlib import Path
from subprocess import check_output

from optimizador.modelo import Almacen, Escenario, Parametros, Pedido, TarifaExterna, TipoVehiculo
from optimizador.planificador import planificar
from tools.probar_carga_500_pedidos import SEED, comprobar, generar


def cargar_tabla(conn, archivo, tabla, columnas):
    conn.execute(f"CREATE TABLE {tabla} ({columnas})")
    sql = Path("database", archivo).read_text(encoding="utf-8-sig")
    patron = rf"^INSERT INTO `{tabla}`\s*\(.*?\) VALUES\s*\n.*?;\s*$"
    bloques = re.findall(patron, sql, re.MULTILINE | re.DOTALL)
    if not bloques:
        raise ValueError(f"No hay datos de {tabla} en {archivo}")
    for bloque in bloques:
        conn.executescript(re.sub(r"ON DUPLICATE KEY UPDATE [^;]+", "", bloque))


def cargar():
    with sqlite3.connect(":memory:") as conn:
        conn.row_factory = sqlite3.Row
        conn.create_function("POINT", 2, lambda lon, lat: None)
        origen = "01_crear_base_datos.sql"
        corregido = "03_corregir_coordenadas.sql"
        cargar_tabla(conn, origen, "Destinos",
                     "IdDestino, Direccion, Ciudad, IdProvincia, Pais, CodigoPostal, Latitud, Longitud, Coordenadas")
        cargar_tabla(conn, corregido, "tmp_CoordenadasDestinos",
                     "IdDestino, IdProvincia, Ciudad, CodigoPostal, Latitud, Longitud")
        cargar_tabla(conn, corregido, "Provincias", "IdProvincia, Nombre, IdPais")
        cargar_tabla(conn, origen, "Pedidos", "IdPedido, FechaPedido, IdCliente, IdDestino")
        cargar_tabla(conn, origen, "LineasPedido", "IdPedido, NumeroLinea, IdProducto, Cantidad")
        cargar_tabla(conn, origen, "Productos", "IdProducto, Nombre, PrecioVenta, TiempoFabricacionMedioDias, CaducidadDias")
        cargar_tabla(conn, "07_matriz_carretera.sql", "TramosCarretera",
                     "PuntoOrigen, PuntoDestino, Km, MinutosCoche, MinutosCamion")
        destinos = {r["IdDestino"]: dict(r) for r in conn.execute(
            "SELECT d.IdDestino, d.Pais, c.Ciudad, c.Latitud, c.Longitud, COALESCE(p.IdPais, 'ES') AS IdPais "
            "FROM Destinos d JOIN tmp_CoordenadasDestinos c USING(IdDestino) "
            "LEFT JOIN Provincias p ON p.IdProvincia=c.IdProvincia"
        )}
        assert len(destinos) == 1500
        assert all({"España": "ES", "Portugal": "PT", "Andorra": "AD"}[r["Pais"]] == r["IdPais"]
                   for r in destinos.values())
        base = [dict(r) for r in conn.execute("SELECT * FROM Pedidos ORDER BY IdPedido")]
        for fila in base:
            fila["FechaPedido"] = datetime.fromisoformat(fila["FechaPedido"])
        catalogo = [dict(r) for r in conn.execute("SELECT * FROM Productos ORDER BY IdProducto")]
        cantidades = [r[0] for r in conn.execute("SELECT Cantidad FROM LineasPedido ORDER BY IdPedido, NumeroLinea")]
        carretera = {(a, b): (km, minutos / 60) for a, b, km, minutos in conn.execute(
            "SELECT PuntoOrigen, PuntoDestino, Km, MinutosCamion FROM TramosCarretera"
        )}
        assert len(base) == 133 and len(cantidades) == 17689 and len(carretera) == 16129
    return base, catalogo, cantidades, destinos, carretera


def cobertura(ids, destinos):
    return dict(Counter(destinos[i]["IdPais"] for i in ids if i != 0))


def main(salida):
    base, catalogo, cantidades, destinos, carretera = cargar()
    pedidos_base = []
    for fila in base:
        d = destinos[fila["IdDestino"]]
        fecha = fila["FechaPedido"]
        pedidos_base.append(Pedido(fila["IdPedido"], d["IdDestino"], d["Latitud"], d["Longitud"],
                                   0, fecha, fecha, fecha, pais=d["IdPais"]))
    # Valores de database/02_mejoras_costes_flota.sql para el almacén ES y el tipo 3.
    litros_km = 0.33 + 3 / 70
    fijo_km = ((190000 - 40000) / 8 + 7000 + 1800) / 130000
    tipo = TipoVehiculo(3, "Tráiler frigorífico bitemperatura 40 t", 33000, 70, round(litros_km, 4),
                        round(litros_km * 2.68, 4), round(litros_km * (1.42 - 0.049), 4), 0.04, 0.165,
                        round(fijo_km, 4), 190000)
    escenario = Escenario(1, Almacen(1, "Mataró", 41.5381, 2.4445), pedidos_base, tipo,
                          Parametros(), TarifaExterna(120, 1.85, 0), carretera)
    pedidos, metadatos, huella = generar(escenario, base, catalogo, cantidades, time(6), 1, 24)
    escenario = replace(escenario, pedidos=pedidos)
    puntos = {0} | {p.id_destino for p in pedidos}
    faltan = [(a, b) for a in puntos for b in puntos
              if a != b and ((a, b) not in carretera or min(carretera[a, b]) <= 0)]
    assert not faltan, faltan[:10]
    assert set(p.pais for p in pedidos) == {"ES", "PT", "AD"}
    matriz_puntos = {a for a, _ in carretera}
    datos = {
        "commit": check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source": "Versioned SQL scripts (in memory), OSRM matrix 07; no live database",
        "seed": SEED, "sha256": huella, "orders": len(pedidos),
        "lines": sum(r["line_count"] for r in metadatos),
        "max_line_units": max(r["max_line_units"] for r in metadatos),
        "max_order_units": max(p.unidades for p in pedidos),
        "catalog_destinations_by_country": cobertura(destinos, destinos),
        "original_orders_by_country": dict(Counter(p.pais for p in pedidos_base)),
        "original_destinations_by_country": cobertura({p.id_destino for p in pedidos_base}, destinos),
        "matrix_destinations_by_country": cobertura(matriz_puntos, destinos),
        "matrix_total_rows": len(carretera),
        "order_countries": dict(Counter(p.pais for p in pedidos)),
        "destinations_by_country": cobertura(puntos, destinos),
        "required_directed_legs": len(puntos) * (len(puntos) - 1), "missing_legs": len(faltan),
        "first_order": metadatos[0]["ordered_at"], "simultaneous_pending_at": metadatos[-1]["ordered_at"],
        "first_ready": min(p.listo for p in pedidos).isoformat(), "last_ready": max(p.listo for p in pedidos).isoformat(),
        "first_deadline": min(p.limite for p in pedidos).isoformat(),
        "last_deadline": max(p.limite for p in pedidos).isoformat(),
        "vehicle_capacity": tipo.capacidad, "vehicle_purchase_price": tipo.precio_adquisicion,
        "test_drivers": 60, "seeded_trailers": 10,
        "security_margin_hours": 24, "search_budget_seconds": 120,
    }
    print("SCENARIO", json.dumps(datos, ensure_ascii=False), flush=True)
    resultados = []
    for algoritmo in ("directo", "clarke-wright", "flota"):
        sol = planificar(escenario, algoritmo, segundos=120)
        resultado = comprobar(escenario, sol, list(range(1, 61)))
        resultado["trips_with_portugal"] = sum(any(s.pedido.pais == "PT" for s in v.paradas) for v in sol.viajes)
        resultado["trips_with_andorra"] = sum(any(s.pedido.pais == "AD" for s in v.paradas) for v in sol.viajes)
        resultados.append(resultado)
        print("RESULT", json.dumps(resultado, ensure_ascii=False), flush=True)
    Path(salida).write_text(json.dumps({"scenario": datos, "results": resultados}, ensure_ascii=False, indent=2)
                            + "\n", encoding="utf-8")
    flota = resultados[-1]
    return int(any(flota["delivery_errors"].values()) or flota["trips_without_db_driver"])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
