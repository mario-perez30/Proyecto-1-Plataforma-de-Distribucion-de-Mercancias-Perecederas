"""Compara tres algoritmos con 500 pedidos sintéticos a partir de BDIADelivery.

Ejecutar desde la raíz con python -m tools.probar_carga_500_pedidos.
"""

import argparse
import hashlib
import json
import random
from collections import Counter
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from optimizador.datos import _a_hora, cargar_escenario, conectar
from optimizador.persistencia import asignar_conductores
from optimizador.planificador import planificar

SEED = 50040
ORDERS = 500


def generar(esc, pedidos_originales, catalogo, cantidades, apertura, inicio, margen):
    rng = random.Random(SEED)
    primero = min(p["FechaPedido"] for p in pedidos_originales)
    ultimo = max(p["FechaPedido"] for p in pedidos_originales)
    if primero.date() == ultimo.date():
        # La carga original puede concentrar los pedidos en una sola fecha.
        primero = ultimo - timedelta(days=13, hours=6)
    amplitud = int((ultimo - primero).total_seconds())
    tamaños = []
    for _ in range(ORDERS // 2):
        n = rng.randint(80, 120)
        tamaños.extend((n, 200 - n))
    rng.shuffle(tamaños)
    pedidos = []
    metadatos = []
    checksum = hashlib.sha256()
    for i, count in enumerate(tamaños):
        fuente = rng.choice(esc.pedidos)
        recibido = primero + timedelta(seconds=amplitud * i // (ORDERS - 1))
        productos = rng.sample(catalogo, count)
        lineas = [(prod["IdProducto"], rng.choice(cantidades)) for prod in productos]
        unidades = sum(qty for _, qty in lineas)
        caducidad_dias = min(prod["CaducidadDias"] for prod in productos)
        fabricacion_dias = max(prod["TiempoFabricacionMedioDias"] for prod in productos)
        listo = recibido.date() + timedelta(days=inicio + fabricacion_dias)
        caducidad = datetime.combine(listo, datetime.min.time()) + timedelta(days=caducidad_dias)
        limite = caducidad - timedelta(hours=margen)
        pedido = replace(fuente, id=i + 1, unidades=unidades, listo=datetime.combine(listo, apertura),
                         caducidad=caducidad, limite=limite)
        pedidos.append(pedido)
        metadata = {"order": pedido.id, "destination": pedido.id_destino, "ordered_at": recibido.isoformat(),
                    "ready_at": pedido.listo.isoformat(), "expiry": caducidad.isoformat(),
                    "deadline": limite.isoformat(), "line_count": count, "units": unidades,
                    "max_line_units": max(qty for _, qty in lineas)}
        metadatos.append(metadata)
        checksum.update(json.dumps([metadata, lineas], separators=(",", ":")).encode())
    assert len(pedidos) == ORDERS
    assert sum(tamaños) == ORDERS * 100
    if not all(1 <= row["max_line_units"] <= 500 for row in metadatos):
        raise ValueError("La muestra generó una línea con una cantidad fuera del rango de 1 a 500.")
    if not all(p.listo > ultimo for p in pedidos):
        raise ValueError("Algún pedido estaría listo antes del momento de referencia de los 500 pedidos pendientes.")
    return pedidos, metadatos, checksum.hexdigest()


def comprobar(esc, sol, conductores):
    ids = Counter(p.id for p in esc.pedidos)
    paradas = Counter(s.pedido.id for v in sol.viajes for s in v.paradas)
    viajes_asignados = Counter(i for camion in sol.camiones for i in camion)
    carga = timedelta(hours=esc.params.carga_h)
    asignados = asignar_conductores(sol, conductores, esc.params.descanso_diario_h)
    errores = {
        "missing": sum((ids - paradas).values()), "duplicates": sum((paradas - ids).values()),
        "overloaded_trips": sum(v.unidades > esc.tipo.capacidad for v in sol.viajes),
        "early_loading": sum(v.salida - carga < s.pedido.listo for v in sol.viajes for s in v.paradas),
        "late": sum(s.llegada > s.pedido.limite for v in sol.viajes for s in v.paradas),
        "unassigned_or_duplicated_trip": int(viajes_asignados != Counter(range(len(sol.viajes)))),
        "vehicle_overlap": sum(sol.viajes[a].regreso > sol.viajes[b].salida - carga
                               for camion in sol.camiones for a, b in zip(camion, camion[1:])),
        "infeasible_trips": sum(not v.factible for v in sol.viajes),
    }
    return {
        "algorithm": sol.algoritmo, "vehicles": sol.num_camiones, "trips": len(sol.viajes),
        "km": round(sol.km_total, 2), "delivery_cost": round(sol.coste_total, 2),
        "purchasing_cost": round(sol.num_camiones * esc.tipo.precio_adquisicion, 2),
        "outsourcing_cost": round(sol.coste_externalizado, 2), "execution_seconds": round(sol.tiempo_calculo_s, 3),
        "min_slack_minutes": round(min(v.holgura_h for v in sol.viajes) * 60, 2),
        "delivery_errors": errores, "drivers_used": len({i for i in asignados.values() if i is not None}),
        "trips_without_db_driver": sum(i is None for i in asignados.values()),
        "parameters": sol.parametros_algoritmo,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segundos", type=int, default=120, help="Presupuesto de búsqueda para flota (120 por defecto).")
    parser.add_argument("--salida", type=Path, help="Ruta opcional para guardar el informe JSON.")
    args = parser.parse_args(argv)
    if args.segundos < 1:
        parser.error("--segundos debe ser mayor que cero")

    with closing(conectar()) as conn, conn.cursor() as cur:
        cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        esc_base = cargar_escenario(conn, 1, 3)
        if not esc_base.pedidos or esc_base.tipo.capacidad != 33000:
            parser.error("Se requieren pedidos pendientes en el escenario 1 y el tráiler de 33.000 unidades.")
        cur.execute("SELECT IdPedido, FechaPedido FROM Pedidos WHERE IdEscenario=1 AND Estado='Pendiente' ORDER BY IdPedido")
        base = cur.fetchall()
        cur.execute("SELECT IdProducto, TiempoFabricacionMedioDias, CaducidadDias FROM Productos ORDER BY IdProducto")
        catalogo = cur.fetchall()
        cur.execute("SELECT l.Cantidad FROM LineasPedido l JOIN Pedidos p USING(IdPedido) "
                    "WHERE p.IdEscenario=1 AND p.Estado='Pendiente' ORDER BY l.IdPedido,l.NumeroLinea")
        cantidades = [r["Cantidad"] for r in cur.fetchall()]
        if len(catalogo) < 120 or not cantidades:
            parser.error("Se necesitan al menos 120 productos en el catálogo y líneas de pedidos de referencia.")
        cur.execute("SELECT HoraApertura FROM Almacenes WHERE EsPrincipal=1")
        apertura = _a_hora(cur.fetchone()["HoraApertura"])
        cur.execute("SELECT Clave, Valor FROM ParametrosSistema WHERE Clave IN "
                    "('DiasInicioFabricacion','MargenSeguridadCaducidadH','CaducidadModoEnunciado')")
        reglas = {r["Clave"]: int(r["Valor"]) for r in cur.fetchall()}
        if reglas["CaducidadModoEnunciado"] != 0:
            parser.error("La prueba requiere producción sincronizada (CaducidadModoEnunciado = 0).")
        cur.execute("SELECT IdConductor FROM Conductores WHERE Activo=1 ORDER BY IdConductor")
        conductores = [r["IdConductor"] for r in cur.fetchall()]
        cur.execute("SELECT COUNT(*) AS n FROM Vehiculos WHERE IdTipoVehiculo=3 AND Estado <> 'Baja'")
        vehiculos_actuales = cur.fetchone()["n"]
        conn.rollback()

    pedidos, metadatos, huella = generar(esc_base, base, catalogo, cantidades, apertura,
                                        reglas["DiasInicioFabricacion"], reglas["MargenSeguridadCaducidadH"])
    esc = replace(esc_base, pedidos=pedidos)
    datos = {
        "seed": SEED, "orders": ORDERS, "sha256": huella, "lines": sum(r["line_count"] for r in metadatos),
        "line_unit_max": max(r["max_line_units"] for r in metadatos),
        "units_total": sum(p.unidades for p in pedidos), "max_order_units": max(p.unidades for p in pedidos),
        "over_capacity_orders": sum(p.unidades > esc.tipo.capacidad for p in pedidos),
        "distinct_destinations": len({p.id_destino for p in pedidos}), "countries": dict(Counter(p.pais for p in pedidos)),
        "first_order": metadatos[0]["ordered_at"], "simultaneous_pending_at": metadatos[-1]["ordered_at"],
        "first_ready": min(p.listo for p in pedidos).isoformat(), "last_ready": max(p.listo for p in pedidos).isoformat(),
        "first_deadline": min(p.limite for p in pedidos).isoformat(), "last_deadline": max(p.limite for p in pedidos).isoformat(),
        "ready_dates": len({p.listo for p in pedidos}), "deadlines": len({p.limite for p in pedidos}),
        "vehicle_capacity": esc.tipo.capacidad, "vehicle_price": esc.tipo.precio_adquisicion,
        "db_vehicles": vehiculos_actuales, "db_drivers": len(conductores), "road_matrix": bool(esc.carretera),
        "rules": reglas, "search_budget_seconds": args.segundos,
    }
    print("SCENARIO", json.dumps(datos, ensure_ascii=False), flush=True)
    resultados = []
    for algoritmo in ("directo", "clarke-wright", "flota"):
        sol = planificar(esc, algoritmo, segundos=args.segundos)
        resultado = comprobar(esc, sol, conductores)
        resultados.append(resultado)
        print("RESULT", json.dumps(resultado, ensure_ascii=False), flush=True)
    if args.salida:
        informe = json.dumps({"scenario": datos, "results": resultados}, ensure_ascii=False, indent=2)
        args.salida.write_text(informe + "\n", encoding="utf-8")
    return int(any(any(resultado["delivery_errors"].values()) for resultado in resultados))


if __name__ == "__main__":
    raise SystemExit(main())
