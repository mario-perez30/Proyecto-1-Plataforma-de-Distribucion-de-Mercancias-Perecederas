"""Pruebas unitarias del optimizador con un escenario sintético (sin base de datos)."""

import math
import random
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import combinations, permutations, product

import pytest

from optimizador.distancias import haversine_km
from optimizador.flota import asignar_flota
from optimizador.heuristica import clarke_wright
from optimizador.modelo import Almacen, Escenario, Parametros, Pedido, Solucion, TarifaExterna, TipoVehiculo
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


def test_objetivo_conjunto_prueba_un_reparto_mas_barato_con_la_misma_flota(escenario, monkeypatch):
    from optimizador import flota_minima

    esc = replace(escenario, pedidos=escenario.pedidos[:2])
    km = matriz_escenario(esc)
    iniciales = [evaluar_viaje([i], esc, km) for i in range(2)]
    conjunto = evaluar_viaje([0, 1], esc, km)
    assert conjunto.factible and conjunto.coste_total < sum(v.coste_total for v in iniciales)
    monkeypatch.setattr(flota_minima, "resolver_columnas", lambda *a, **k: ([[0], [1]], {"cota_coste": None}))
    monkeypatch.setattr(flota_minima, "cota_camiones", lambda *a: 1)
    monkeypatch.setattr(flota_minima, "adelantar", lambda viajes, plan, *a: (plan, None))

    def mas_barato(esc, km, candidatos, viajes, camiones, fin, *, coste_max_centimos):
        assert camiones == 1
        assert coste_max_centimos == sum(round(v.coste_total * 100) for v in iniciales) - 1
        return [conjunto], ([conjunto], [[0]])

    monkeypatch.setattr(flota_minima, "_con_otros_viajes", mas_barato)
    normal = planificar(esc, segundos=6)
    resultado = planificar(esc, segundos=6, refinar_coste=True)
    assert resultado.num_camiones == normal.num_camiones == 1
    assert resultado.coste_total < normal.coste_total
    assert resultado.parametros_algoritmo["refinar_coste"]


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


@pytest.mark.parametrize("incompleto", [None, [[38.7223, -9.1393, 0, 0]]])
def test_reproduccion_web_conserva_trazado_y_descansos_sin_inventar_tramos(escenario, incompleto):
    from optimizador.simulacion import datos_animacion

    viaje = evaluar_viaje([5], escenario, matriz_escenario(escenario))
    trazado = [[41.5381, 2.4445, 0, 0], [40.7, 0.1, 100, 65], [38.7223, -9.1393, 900, 85]]
    ruta = {"NumCamion": 1, "NumViaje": 1, "Conductor": "Conductor de prueba", "Matricula": "TEST",
            "Paradas": [{"IdPedido": viaje.ids_pedidos[0], "Ciudad": "Lisboa", "IdPais": "PT"}]}
    datos = datos_animacion(escenario, viaje, ruta, {}, [trazado, incompleto], solo_carretera=True)
    assert datos["tramos"][0]["p"] == [p[:2] for p in trazado]
    assert datos["tramos"][0]["v"] == [65, 85]
    assert datos["tramos"][1] is None
    assert not datos["carretera_completa"]
    assert {"pausa", "descanso"} <= {e["tipo"] for e in datos["eventos"]}
    assert datos["conductor"] == "Conductor de prueba"


def test_desplazar_viaje_mueve_tambien_los_eventos(escenario):
    from optimizador.viajes import desplazar_viaje
    v = evaluar_viaje([0], escenario, matriz_escenario(escenario))
    v2 = desplazar_viaje(v, v.salida + timedelta(hours=3))
    assert v2.eventos[0]["inicio"] - v.eventos[0]["inicio"] == timedelta(hours=3)
    assert v2.regreso - v.regreso == timedelta(hours=3)


def test_objetivo_flota_y_llegadas_prioriza_camiones_y_acepta_entregar_antes(escenario, monkeypatch):
    from optimizador import flota_minima
    from optimizador.viajes import desplazar_viaje

    escenario.pedidos = escenario.pedidos[:1]
    km = matriz_escenario(escenario)
    temprano = evaluar_viaje([0], escenario, km)
    tardio = desplazar_viaje(temprano, temprano.salida + timedelta(hours=1))
    temprano_mas_caro = replace(temprano, coste_peajes=temprano.coste_peajes + 50)

    monkeypatch.setattr(flota_minima, "resolver_columnas", lambda *a, **k: ([[0]], {"cota_coste": None}))
    monkeypatch.setattr(flota_minima, "cota_camiones", lambda *a, **k: 1)
    monkeypatch.setattr(flota_minima, "asignar_flota", lambda *a: ([tardio], [[0]]))
    monkeypatch.setattr(flota_minima, "adelantar", lambda viajes, plan, *a: (plan, None))

    def alternativa(*args, priorizar_llegadas):
        assert priorizar_llegadas and args[4] == 1
        return [temprano_mas_caro], ([temprano_mas_caro], [[0]])

    monkeypatch.setattr(flota_minima, "_con_otros_viajes", alternativa)
    solucion = planificar(escenario, segundos=5, refinar_llegadas=True)
    assert solucion.num_camiones == 1
    assert solucion.entrega_media_h == pytest.approx((temprano.paradas[0].llegada - LISTO).total_seconds() / 3600)
    assert solucion.coste_total > tardio.coste_total
    assert solucion.parametros_algoritmo["refinar_llegadas"] is True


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


def _escenario_flota(base: Escenario, semilla: int, carreteras: bool) -> Escenario:
    """Cinco pedidos con plazos justos para que haga falta más de un camión.

    Con carreteras=True, los tiempos son al azar: a veces es más rápido dar un rodeo.
    """
    rnd = random.Random(100 + semilla)
    pedidos = []
    for k in range(5):
        listo = LISTO + timedelta(hours=rnd.choice([0, 0, 0, 24]))
        limite = listo + timedelta(hours=rnd.choice([20, 30, 45, 60]))
        pedidos.append(Pedido(id=k + 1, id_destino=k + 1, lat=rnd.uniform(40, 42.5), lon=rnd.uniform(-2, 1.5),
                              unidades=rnd.choice([3000, 5000, 7000]), listo=listo, limite=limite,
                              caducidad=limite + timedelta(days=1), descarga_h=rnd.choice([0.5, 1.0])))
    esc = replace(base, pedidos=pedidos)
    if carreteras:
        esc.carretera = {(a, b): (rnd.uniform(50, 700), rnd.uniform(1, 11))
                         for a in range(6) for b in range(6) if a != b}
    return esc


def _flota_fuerza_bruta(esc: Escenario, km) -> tuple[int, float]:
    """Mínimo exacto (camiones, coste mínimo con cualquier número de camiones).

    Para cada grupo de pedidos comprueba si un solo camión puede hacerlo, con todos
    los órdenes y todas las formas de dividirlos en viajes.
    """
    n = len(esc.pedidos)
    carga = timedelta(hours=esc.params.carga_h)
    viaje: dict[tuple, object] = {}
    for k in range(1, n + 1):
        for ruta in permutations(range(n), k):
            v = evaluar_viaje(list(ruta), esc, km)
            if v.factible:
                viaje[ruta] = v

    def cabe_en_un_camion(orden: tuple, cortes: int) -> bool:
        tramos, actual = [], [orden[0]]
        for k, i in enumerate(orden[1:]):
            if cortes >> k & 1:
                tramos.append(tuple(actual))
                actual = []
            actual.append(i)
        libre = None
        for ruta in [*tramos, tuple(actual)]:
            v = viaje.get(ruta)
            if v is None:
                return False
            salida = v.salida if libre is None else max(v.salida, libre + carga)
            if (salida - v.salida).total_seconds() / 3600 > v.holgura_h + 1e-9:
                return False
            libre = salida + (v.regreso - v.salida)
        return True

    posible = set()
    for k in range(1, n + 1):
        for grupo in combinations(range(n), k):
            if any(cabe_en_un_camion(o, c) for o in permutations(grupo) for c in range(1 << (k - 1))):
                posible.add(sum(1 << i for i in grupo))
    camiones = [0] + [99] * ((1 << n) - 1)
    for m in range(1, 1 << n):
        sub = m
        while sub:
            if sub in posible:
                camiones[m] = min(camiones[m], camiones[m ^ sub] + 1)
            sub = (sub - 1) & m
    return camiones[-1], _optimo_fuerza_bruta(esc, km, 0.0)


def _comprobar_calendario(viajes, camiones, esc) -> None:
    """Cada pedido una vez, a tiempo y sin que un camión haga dos cosas a la vez."""
    assert sorted(i for v in viajes for i in v.ids_pedidos) == sorted(p.id for p in esc.pedidos)
    assert sorted(k for c in camiones for k in c) == list(range(len(viajes)))
    carga = timedelta(hours=esc.params.carga_h)
    for v in viajes:
        assert v.unidades <= esc.tipo.capacidad
        assert all(p.llegada <= p.pedido.limite and v.salida >= p.pedido.listo + carga for p in v.paradas)
    for indices in camiones:
        for a, b in zip(indices, indices[1:]):
            assert viajes[b].salida >= viajes[a].regreso + carga


@pytest.mark.parametrize("grupos", [True, False])
@pytest.mark.parametrize("carreteras", [True, False])
@pytest.mark.parametrize("semilla", range(5))
def test_flota_frente_a_fuerza_bruta(escenario, monkeypatch, semilla, carreteras, grupos):
    from optimizador import flota_minima
    if not grupos:       # obliga a usar la cota sencilla
        monkeypatch.setattr(flota_minima, "_TOPE_GRUPOS", 0)
    esc = _escenario_flota(escenario, semilla, carreteras)
    km = matriz_escenario(esc)
    servibles = [p for i, p in enumerate(esc.pedidos) if evaluar_viaje([i], esc, km).factible]
    esc = replace(esc, pedidos=servibles)
    assert len(servibles) >= 3, "el escenario de prueba debe tener suficientes pedidos"
    km = matriz_escenario(esc)
    minimo, coste_minimo = _flota_fuerza_bruta(esc, km)

    cota = flota_minima.cota_camiones(esc, km, 20)
    assert cota is not None and cota <= minimo, "la cota nunca puede superar el mínimo real"

    viajes, camiones, info = flota_minima.resolver_flota(esc, km, segundos=8)
    _comprobar_calendario(viajes, camiones, esc)
    assert len(camiones) >= minimo
    coste = sum(v.coste_total for v in viajes)
    assert info["cota_coste"] <= coste_minimo + 0.02 and coste >= coste_minimo - 0.02
    if info["flota_optima"]:
        assert len(camiones) == minimo
    if info["margen_pct"] == 0:
        assert coste == pytest.approx(coste_minimo, abs=0.05)


def _viajes_sueltos(base: Escenario, semilla: int) -> list:
    """Seis viajes de un pedido, con horas de salida y plazos distintos."""
    esc = _escenario_aleatorio(base, semilla, n=6)
    km = matriz_escenario(esc)
    return [v for v in (evaluar_viaje([i], esc, km) for i in range(6)) if v.factible]


@pytest.mark.parametrize("usar_recocido", [True, False])
@pytest.mark.parametrize("semilla", range(4))
def test_repartir_encuentra_el_minimo_de_camiones(escenario, monkeypatch, semilla, usar_recocido):
    from optimizador import flota_minima
    if not usar_recocido:
        monkeypatch.setattr(flota_minima, "_recocido", lambda *a: None)
    viajes = _viajes_sueltos(escenario, semilla)
    params, n = escenario.params, len(viajes)
    assert n >= 4

    def posible(m: int) -> bool:
        """Prueba todos los órdenes; cada viaje va al primer camión libre que pueda hacerlo a tiempo."""
        for reparto in product(range(m), repeat=n):
            grupos = [[i for i in range(n) if reparto[i] == c] for c in range(m)]
            if all(any(flota_minima._programar([viajes[i] for i in o], [list(range(len(o)))], params)
                       for o in permutations(g)) for g in grupos if g):
                return True
        return False

    minimo = next(m for m in range(1, n + 1) if posible(m))
    plan, _ = flota_minima.repartir(viajes, params, minimo, 10)
    assert plan is not None and len(plan[1]) <= minimo
    assert all(v.factible for v in plan[0])
    for indices in plan[1]:
        for a, b in zip(indices, indices[1:]):
            assert plan[0][b].salida >= plan[0][a].regreso + timedelta(hours=params.carga_h)
    if minimo > 1:
        assert flota_minima.repartir(viajes, params, minimo - 1, 2)[0] is None


def test_flota_con_un_pedido_que_no_llega_a_tiempo(escenario):
    esc = escenario
    esc.pedidos[5] = replace(esc.pedidos[5], limite=LISTO + timedelta(hours=5))
    sol = planificar(esc, "flota", segundos=5)
    assert sorted(i for v in sol.viajes for i in v.ids_pedidos) == [1, 2, 3, 4, 5, 6]
    assert sol.pedidos_fuera_plazo == 1
    assert not sol.demostrado, "no puede afirmar que es óptima si un pedido llega tarde"


def test_flota_sin_tiempo_devuelve_un_plan_valido(escenario):
    from optimizador.flota_minima import resolver_flota
    viajes, camiones, info = resolver_flota(escenario, matriz_escenario(escenario), segundos=0)
    _comprobar_calendario(viajes, camiones, escenario)
    assert info["camiones_minimos"] is None and not info["flota_optima"] and info["margen_pct"] is None


def _espera_fuerza_bruta(viajes, params, m: int) -> float | None:
    """Mínima Σ pedidos × espera (horas) probando todos los repartos y órdenes; None si no cabe."""
    carga = timedelta(hours=params.carga_h)
    mejor_de: dict[tuple, float | None] = {}

    def camion(grupo: tuple) -> float | None:
        if grupo not in mejor_de:
            mejor = None
            for orden in permutations(grupo):
                libre, total = None, 0.0
                for i in orden:
                    v = viajes[i]
                    salida = v.salida if libre is None else max(v.salida, libre + carga)
                    espera = (salida - v.salida).total_seconds() / 3600
                    if espera > v.holgura_h + 1e-9:
                        break
                    total += len(v.paradas) * espera
                    libre = salida + (v.regreso - v.salida)
                else:
                    mejor = total if mejor is None else min(mejor, total)
            mejor_de[grupo] = mejor
        return mejor_de[grupo]

    mejor = None
    for reparto in product(range(m), repeat=len(viajes)):
        partes = [camion(tuple(i for i in range(len(viajes)) if reparto[i] == c)) for c in range(m)]
        if None not in partes:
            mejor = sum(partes) if mejor is None else min(mejor, sum(partes))
    return mejor


@pytest.mark.parametrize("semilla", range(4))
def test_adelantar_frente_a_fuerza_bruta(escenario, semilla):
    from optimizador import flota_minima
    viajes = _viajes_sueltos(escenario, semilla)
    params = escenario.params
    pedidos = sum(len(v.paradas) for v in viajes)
    for m in (2, 3):
        plan, _ = flota_minima.repartir(viajes, params, m, 5)
        if plan is None:
            continue
        nuevo, cota = flota_minima.adelantar(viajes, plan, params, m, 10)
        assert len(nuevo[1]) <= m and all(v.factible for v in nuevo[0])
        for indices in nuevo[1]:
            for a, b in zip(indices, indices[1:]):
                assert nuevo[0][b].salida >= nuevo[0][a].regreso + timedelta(hours=params.carga_h)
        antes, despues = flota_minima._espera(viajes, plan), flota_minima._espera(viajes, nuevo)
        assert despues <= antes + 1e-9, "nunca puede empeorar el plan de partida"
        optimo = _espera_fuerza_bruta(viajes, params, m) / pedidos
        assert cota <= optimo + 1e-9, "la cota nunca puede superar el óptimo"
        assert despues >= optimo - 1e-9
        assert despues <= optimo + 2 / 60, "debe llegar al óptimo (salvo el redondeo a minutos)"


def test_camiones_de_mas_adelantan_las_entregas_sin_cambiar_el_coste(escenario):
    base = planificar(escenario, "flota", segundos=6)
    extra = planificar(escenario, "flota", segundos=6, camiones_extra=1)
    assert extra.num_camiones <= base.num_camiones + 1
    assert extra.parametros_algoritmo["camiones_extra"] == extra.num_camiones - base.num_camiones
    assert extra.coste_total == pytest.approx(base.coste_total)
    assert extra.parametros_algoritmo["espera_media_h"] <= base.parametros_algoritmo["espera_media_h"] + 1e-9
    assert extra.entrega_media_h <= base.entrega_media_h + 1e-9
    assert extra.pedidos_fuera_plazo == 0 and extra.vida_util_minima_h > 0
    if extra.parametros_algoritmo["camiones_extra"]:
        assert f"más ({extra.num_camiones} en total)" in extra.garantia


def test_garantia_solo_afirma_lo_demostrado():
    def texto(**info) -> str:
        sol = Solucion("flota", [], [[], []], 0.0, info)
        return f"{sol.demostrado} {sol.garantia}"
    demostrada = texto(camiones_minimos=2, flota_optima=True, margen_pct=0.0)
    assert demostrada.startswith("True 2 camiones es el mínimo demostrado") and "Ningún plan" in demostrada
    intervalo = texto(camiones_minimos=1, flota_optima=False, margen_pct=0.001)
    assert intervalo.startswith("False") and "entre 1 y 2" in intervalo
    assert "0,01 %" in intervalo, "un margen pequeño no puede mostrarse como 0"
    sin_cota = texto(camiones_minimos=None, flota_optima=False, margen_pct=None)
    assert "sin mínimo demostrado" in sin_cota and "sin margen demostrado" in sin_cota
    assert Solucion("ortools", [], [], 0.0, {}).garantia == ""
    con_extra = texto(camiones_minimos=2, flota_optima=True, margen_pct=0.0, camiones_extra=1,
                      espera_media_h=4.04, espera_minima_h=3.99)
    assert "1 camiones es el mínimo" in con_extra and "Se usa 1 más (2 en total)" in con_extra
    assert "4,0 h" in con_extra and "no menos de 3,9 h" in con_extra, "la cota se redondea hacia abajo"


@pytest.mark.parametrize("algoritmo", ["directo", "clarke-wright", "ortools", "columnas", "flota"])
def test_planificar_sin_pedidos_fuera_de_plazo(escenario, algoritmo):
    sol = planificar(escenario, algoritmo, segundos=2)
    assert sol.pedidos_fuera_plazo == 0
    assert sum(len(v.paradas) for v in sol.viajes) == len(escenario.pedidos)
    assert sol.num_camiones <= len(sol.viajes)
    assert sol.coste_externalizado > 0
