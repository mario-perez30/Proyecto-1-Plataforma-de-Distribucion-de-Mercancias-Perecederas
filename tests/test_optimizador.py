"""Pruebas unitarias del optimizador con un escenario sintético (sin base de datos)."""

import math
import random
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import combinations, permutations

import pytest

from optimizador.distancias import haversine_km
from optimizador.flota import asignar_flota
from optimizador.heuristica import clarke_wright
from optimizador.modelo import Almacen, Escenario, Parametros, Pedido, TarifaExterna, TipoVehiculo
from optimizador.planificador import matriz_escenario, planificar
from optimizador.tiempos import RelojConductor
from optimizador.viajes import evaluar_viaje

LISTO = datetime(2026, 12, 4, 6, 0)
CIUDADES = {  # (lat, lon, unidades)
    "Zaragoza": (41.6488, -0.8891, 5000),
    "Valencia": (39.4699, -0.3763, 6000),
    "Madrid": (40.4168, -3.7038, 7000),
    "Bilbao": (43.2630, -2.9350, 4500),
    "Sevilla": (37.3891, -5.9845, 8000),
    "Lisboa": (38.7223, -9.1393, 6500),
}


@pytest.fixture
def escenario() -> Escenario:
    tipo = TipoVehiculo(id=1, nombre="12 t", capacidad=12000, velocidad_kmh=70, litros_km=0.27, kg_co2_km=0.72,
                        coste_combustible_km=0.37, coste_peaje_km=0.04, coste_mantenimiento_km=0.12,
                        coste_fijo_km=0.15, precio_adquisicion=95000)
    pedidos = [Pedido(id=k + 1, id_destino=k + 1, lat=lat, lon=lon, unidades=u, listo=LISTO,
                      limite=LISTO + timedelta(days=6), caducidad=LISTO + timedelta(days=7))
               for k, (lat, lon, u) in enumerate(CIUDADES.values())]
    return Escenario(id=1, almacen=Almacen(1, "Mataró", 41.5381, 2.4445), pedidos=pedidos, tipo=tipo,
                     params=Parametros(), tarifa=TarifaExterna(120, 1.85, 0))


def test_haversine_madrid_barcelona():
    assert haversine_km(40.4168, -3.7038, 41.3874, 2.1686) == pytest.approx(505, abs=5)


def test_reloj_aplica_pausa_y_descanso_diario():
    reloj = RelojConductor(LISTO, Parametros())
    reloj.conducir(10)
    # 4,5 h + pausa 0,75 h + 4,5 h + descanso 11 h + 1 h
    assert reloj.t - LISTO == timedelta(hours=21.75)
    assert reloj.descansos_diarios == 1
    assert reloj.horas_conduccion == pytest.approx(10)


def test_viaje_individual_ida_y_vuelta(escenario):
    km = matriz_escenario(escenario)
    v = evaluar_viaje([0], escenario, km)
    assert v.factible
    assert v.km_total == pytest.approx(2 * km[0][1])
    assert v.coste_total > 0 and v.kg_co2 > 0


def test_viaje_que_supera_capacidad_no_es_factible(escenario):
    km = matriz_escenario(escenario)
    assert not evaluar_viaje([2, 4], escenario, km).factible   # 7000 + 8000 > 12000


def test_plazo_incumplido_no_es_factible(escenario):
    esc = escenario
    esc.pedidos[5] = Pedido(**{**esc.pedidos[5].__dict__, "limite": LISTO + timedelta(hours=5)})
    assert not evaluar_viaje([5], esc, matriz_escenario(esc)).factible


def _comprobar_rutas(rutas, esc):
    visitados = sorted(i for r in rutas for i in r)
    assert visitados == list(range(len(esc.pedidos))), "cada pedido en un solo viaje"
    for r in rutas:
        assert sum(esc.pedidos[i].unidades for i in r) <= esc.tipo.capacidad


def test_clarke_wright_cubre_todo_y_respeta_capacidad(escenario):
    rutas = clarke_wright(escenario, matriz_escenario(escenario))
    _comprobar_rutas(rutas, escenario)
    assert len(rutas) < len(escenario.pedidos), "debe consolidar algún viaje"


def test_ortools_cubre_todo_y_respeta_capacidad(escenario):
    from optimizador.ortools_vrp import resolver_ortools
    rutas = resolver_ortools(escenario, matriz_escenario(escenario), segundos=2)
    _comprobar_rutas(rutas, escenario)


def test_flota_reutiliza_camion_cuando_hay_tiempo(escenario):
    km = matriz_escenario(escenario)
    viajes = [evaluar_viaje([0], escenario, km), evaluar_viaje([1], escenario, km)]
    viajes, camiones = asignar_flota(viajes, escenario.params)
    assert len(camiones) == 1, "Zaragoza y Valencia caben en un camión en 6 días"
    assert viajes[camiones[0][1]].salida >= viajes[camiones[0][0]].regreso


def test_eventos_cubren_todo_el_viaje_sin_huecos(escenario):
    v = evaluar_viaje([5], escenario, matriz_escenario(escenario))      # Lisboa: viaje largo
    tipos = [e["tipo"] for e in v.eventos]
    assert tipos[0] == "carga" and "descarga" in tipos
    assert "pausa" in tipos and "descanso" in tipos, "un viaje de más de 9 h necesita pausas y descanso"
    for a, b in zip(v.eventos, v.eventos[1:]):
        assert a["fin"] == b["inicio"], "los eventos deben ser contiguos"
    assert v.eventos[-1]["fin"] == v.regreso
    horas = sum((e["fin"] - e["inicio"]).total_seconds() for e in v.eventos if e["tipo"] == "conduccion") / 3600
    assert horas == pytest.approx(v.horas_conduccion)


def test_desplazar_viaje_mueve_tambien_los_eventos(escenario):
    from optimizador.viajes import desplazar_viaje
    v = evaluar_viaje([0], escenario, matriz_escenario(escenario))
    v2 = desplazar_viaje(v, v.salida + timedelta(hours=3))
    assert v2.eventos[0]["inicio"] - v.eventos[0]["inicio"] == timedelta(hours=3)
    assert v2.regreso - v.regreso == timedelta(hours=3)


def test_conductor_descansa_entre_viajes(escenario):
    from optimizador.persistencia import asignar_conductores
    sol = planificar(escenario, "directo")
    asignacion = asignar_conductores(sol, [1, 2, 3, 4, 5, 6, 7, 8], escenario.params.descanso_diario_h)
    por_conductor: dict = {}
    for k, c in asignacion.items():
        por_conductor.setdefault(c, []).append(sol.viajes[k])
    for viajes in por_conductor.values():
        viajes.sort(key=lambda v: v.salida)
        for a, b in zip(viajes, viajes[1:]):
            assert (b.salida - a.regreso).total_seconds() / 3600 >= escenario.params.descanso_diario_h


def test_carretera_real_usa_sus_km_y_tiempos(escenario):
    from dataclasses import replace
    puntos = [0] + [p.id_destino for p in escenario.pedidos]
    carretera = {(a, b): (100.0 + a + b, 2.0) for a in puntos for b in puntos if a != b}
    esc = replace(escenario, carretera=carretera)
    km = matriz_escenario(esc)
    assert km[0][1] == pytest.approx(101.0) and esc.horas[0][1] == pytest.approx(2.0)
    v = evaluar_viaje([0], esc, km)
    assert v.horas_conduccion == pytest.approx(4.0), "2 h de ida + 2 h de vuelta, sin usar la velocidad media"


def test_velocidad_camion_limitada_y_tramo_animado():
    from optimizador.carreteras import velocidad_camion
    from optimizador.simulacion import _tramo_animado
    assert velocidad_camion(130) == 90 and velocidad_camion(50) == pytest.approx(44)
    trazado = [[41.0, 2.0, 0.0, 0.0], [41.1, 2.0, 9.0, 90.0], [41.2, 2.0, 10.0, 30.0]]
    t = _tramo_animado(trazado, [41.0, 2.0], [41.2, 2.0], horas=0.2)
    assert t["tf"][0] == 0 and t["tf"][-1] == pytest.approx(1)
    assert t["tf"][1] == pytest.approx(0.75), "9 km a 90 km/h = 0,1 h de 0,1333 h"
    assert t["v"][0] > t["v"][1], "la autovía es más rápida que el tramo urbano"


def _escenario_aleatorio(base: Escenario, semilla: int, n: int = 7) -> Escenario:
    """Pedidos al azar, con unidades, plazos, descargas y fechas distintas (algunos, muy pequeños)."""
    rnd = random.Random(semilla)
    pedidos = []
    for k in range(n):
        listo = LISTO + timedelta(days=rnd.choice([0, 0, 2]))
        limite = listo + timedelta(hours=rnd.choice([45, 70, 144]))
        pedidos.append(Pedido(id=k + 1, id_destino=k + 1, lat=rnd.uniform(37, 43), lon=rnd.uniform(-6, 1),
                              unidades=rnd.choice([40, 1500, 3000, 4500, 6000]), listo=listo, limite=limite,
                              caducidad=limite + timedelta(days=1), descarga_h=rnd.choice([0.25, 0.5, 1.0])))
    return replace(base, pedidos=pedidos)


def _optimo_fuerza_bruta(esc: Escenario, km, fijo: float) -> float:
    """Mínimo exacto probando todos los grupos de pedidos, en todos los órdenes."""
    n = len(esc.pedidos)
    viaje = {}
    for k in range(1, n + 1):
        for grupo in combinations(range(n), k):
            if sum(esc.pedidos[i].unidades for i in grupo) > esc.tipo.capacidad:
                continue
            viajes = [evaluar_viaje(list(o), esc, km) for o in permutations(grupo)]
            costes = [v.coste_total for v in viajes if v.factible]
            if costes:
                viaje[sum(1 << i for i in grupo)] = min(costes) + fijo
    mejor = [0.0] + [math.inf] * ((1 << n) - 1)
    for m in range(1, 1 << n):
        primero = m & -m
        sub = m
        while sub:
            if sub & primero and sub in viaje:
                mejor[m] = min(mejor[m], viaje[sub] + mejor[m ^ sub])
            sub = (sub - 1) & m
    return mejor[-1]


@pytest.mark.parametrize("enumerar", [True, False])
@pytest.mark.parametrize("semilla", range(4))
@pytest.mark.parametrize("fijo", [0.0, 10_000.0])
def test_columnas_da_el_optimo_de_fuerza_bruta(escenario, monkeypatch, enumerar, semilla, fijo):
    from optimizador import columnas
    if not enumerar:       # obliga a usar la generación de columnas
        monkeypatch.setattr(columnas, "_TOPE_ENUMERAR", 0)
    esc = _escenario_aleatorio(escenario, semilla)
    km = matriz_escenario(esc)
    optimo = _optimo_fuerza_bruta(esc, km, fijo)
    assert optimo < math.inf, "el escenario de prueba debe tener solución"
    rutas, info = columnas.resolver_columnas(esc, km, segundos=20, coste_fijo_viaje=fijo)
    _comprobar_rutas(rutas, esc)
    viajes = [evaluar_viaje(r, esc, km) for r in rutas]
    assert all(v.factible for v in viajes)
    coste = sum(v.coste_total for v in viajes)
    assert coste + fijo * len(rutas) == pytest.approx(optimo, abs=0.02)
    assert info["optimo"] and info["margen_pct"] == 0
    assert info["viajes_minimos"] <= len(rutas)
    assert info["cota_coste"] == pytest.approx(coste, abs=0.02)


def test_columnas_usa_los_mismos_costes_y_horarios_que_el_simulador(escenario):
    from optimizador.columnas import Datos
    rnd = random.Random(1)
    # La segunda normativa comprueba la fórmula cuando 9 h no es múltiplo del límite de conducción seguida
    for params in (Parametros(), Parametros(conduccion_max_diaria_h=10, conduccion_continua_max_h=4)):
        esc = replace(escenario, params=params)
        km = matriz_escenario(esc)
        d = Datos(esc, km, list(range(len(esc.pedidos))))
        for _ in range(60):
            ruta = rnd.sample(range(len(esc.pedidos)), rnd.randint(1, 6))
            v = evaluar_viaje(ruta, esc, km)
            nodos = [0, *(i + 1 for i in ruta), 0]
            horas = [float(d.horas[a, b]) for a, b in zip(nodos, nodos[1:])]
            descarga = float(d.descarga[nodos].sum())
            assert float(d.coste(v.km_total, sum(horas), descarga)) == pytest.approx(v.coste_total)
            arcos = sum(float(d.arco[a, b]) for a, b in zip(nodos, nodos[1:]))
            cota = arcos + d.base + params.coste_conductor_h * (params.carga_h + descarga)
            assert cota <= v.coste_total + 1e-6, "la cota nunca puede superar el coste real"
            llegada = float(d.reloj(sum(horas[:-1]))) + float(d.descarga[nodos[:-2]].sum())
            assert (v.paradas[-1].llegada - v.salida).total_seconds() / 3600 == pytest.approx(llegada, abs=1e-6)


def test_columnas_mantiene_el_pedido_que_no_llega_a_tiempo(escenario):
    from optimizador.columnas import resolver_columnas
    esc = escenario
    esc.pedidos[5] = replace(esc.pedidos[5], limite=LISTO + timedelta(hours=5))
    rutas, _ = resolver_columnas(esc, matriz_escenario(esc), segundos=5)
    _comprobar_rutas(rutas, esc)
    assert [5] in rutas
    assert planificar(esc, "columnas", segundos=5).pedidos_fuera_plazo == 1


def test_columnas_sin_tiempo_devuelve_una_solucion_valida(escenario):
    from optimizador.columnas import resolver_columnas
    rutas, info = resolver_columnas(escenario, matriz_escenario(escenario), segundos=0)
    _comprobar_rutas(rutas, escenario)
    assert not info["optimo"] and info["cota_coste"] is None, "sin cota no se puede afirmar nada"


@pytest.mark.parametrize("algoritmo", ["directo", "clarke-wright", "ortools", "columnas"])
def test_planificar_sin_pedidos_fuera_de_plazo(escenario, algoritmo):
    sol = planificar(escenario, algoritmo, segundos=2)
    assert sol.pedidos_fuera_plazo == 0
    assert sum(len(v.paradas) for v in sol.viajes) == len(escenario.pedidos)
    assert sol.num_camiones <= len(sol.viajes)
    assert sol.coste_externalizado > 0
