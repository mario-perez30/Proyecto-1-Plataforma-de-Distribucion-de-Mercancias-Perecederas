"""Pruebas del tráfico, los horarios de los destinos y los límites semanales del conductor."""

from dataclasses import replace
from datetime import datetime, time, timedelta

import pytest

from optimizador.conductores import asignar_conductores, conduccion_por_semana
from optimizador.modelo import Almacen, Escenario, Parametros, Pedido, TarifaExterna, TipoVehiculo, Viaje
from optimizador.planificador import matriz_escenario, planificar
from optimizador.tiempos import RelojConductor
from optimizador.viajes import desplazar_viaje, evaluar_viaje, inicio_descarga

VIERNES = datetime(2026, 12, 4, 6, 0)          # 04/12/2026 es viernes
CIUDADES = {
    "Zaragoza": (41.6488, -0.8891, 5000),
    "Valencia": (39.4699, -0.3763, 6000),
    "Madrid": (40.4168, -3.7038, 7000),
    "Bilbao": (43.2630, -2.9350, 4500),
    "Sevilla": (37.3891, -5.9845, 8000),
    "Lisboa": (38.7223, -9.1393, 6500),
}
ABRE, CIERRA = time(7, 0), time(20, 0)


def _escenario(horarios: bool = True, trafico: float = 1.0) -> Escenario:
    tipo = TipoVehiculo(id=1, nombre="12 t", capacidad=12000, velocidad_kmh=70, litros_km=0.27, kg_co2_km=0.72,
                        coste_combustible_km=0.37, coste_peaje_km=0.04, coste_mantenimiento_km=0.12,
                        coste_fijo_km=0.15, precio_adquisicion=95000)
    pedidos = [Pedido(id=k + 1, id_destino=k + 1, lat=lat, lon=lon, unidades=u, listo=VIERNES,
                      limite=VIERNES + timedelta(days=6), caducidad=VIERNES + timedelta(days=7),
                      apertura=ABRE if horarios else None, cierre=CIERRA if horarios else None)
               for k, (lat, lon, u) in enumerate(CIUDADES.values())]
    return Escenario(id=1, almacen=Almacen(1, "Mataró", 41.5381, 2.4445), pedidos=pedidos, tipo=tipo,
                     params=Parametros(trafico_factor=trafico, jornadas_max_semana=6),
                     tarifa=TarifaExterna(120, 1.85, 0))


def _dentro_de_horario(v: Viaje) -> bool:
    return all(p.pedido.apertura <= p.llegada.time() and p.salida.time() <= p.pedido.cierre
               and p.llegada.date() == p.salida.date() for p in v.paradas)


# --- Horarios de los destinos -------------------------------------------------------------------

def test_inicio_descarga_respeta_el_horario():
    p = Pedido(1, 1, 0, 0, 1, VIERNES, VIERNES, VIERNES, descarga_h=0.5, apertura=ABRE, cierre=CIERRA)
    dia = VIERNES.date()
    assert inicio_descarga(datetime.combine(dia, time(5, 0)), p) == datetime.combine(dia, ABRE)
    assert inicio_descarga(datetime.combine(dia, time(12, 0)), p) == datetime.combine(dia, time(12, 0))
    # A las 19:40 no da tiempo a descargar 30 min antes de las 20:00: al día siguiente
    assert inicio_descarga(datetime.combine(dia, time(19, 40)), p) == datetime.combine(dia + timedelta(days=1), ABRE)
    sin_horario = replace(p, apertura=None, cierre=None)
    assert inicio_descarga(datetime.combine(dia, time(3, 0)), sin_horario) == datetime.combine(dia, time(3, 0))


def test_todas_las_descargas_dentro_de_horario():
    esc = _escenario()
    km = matriz_escenario(esc)
    for ruta in ([0], [2, 4], [3, 0, 1], [5, 4, 2]):
        v = evaluar_viaje(ruta, esc, km)
        assert _dentro_de_horario(v)
        assert not v.rigido and v.resimular is not None


def test_espera_larga_es_descanso_y_corta_se_paga():
    p = Parametros()
    reloj = RelojConductor(VIERNES, p)
    reloj.conducir(3)
    antes = reloj.horas_trabajo
    reloj.esperar(reloj.t + timedelta(hours=2))            # espera corta: trabajo y cuenta como pausa
    assert reloj.horas_trabajo == pytest.approx(antes + 2)
    assert reloj.conduccion_continua == 0 and reloj.conduccion_dia == pytest.approx(3)
    reloj.esperar(reloj.t + timedelta(hours=12))           # espera de 12 h: descanso diario, no se paga
    assert reloj.horas_trabajo == pytest.approx(antes + 2)
    assert reloj.descansos_diarios == 1 and reloj.conduccion_dia == 0
    assert [e["tipo"] for e in reloj.eventos[-2:]] == ["espera", "descanso"]


def test_horarios_nunca_abaratan_ni_adelantan():
    """El modelo sin horarios es una relajación: sus horas y su coste son cotas inferiores."""
    con, sin = _escenario(True), _escenario(False)
    km = matriz_escenario(con)
    for ruta in ([0], [1, 2], [3, 0, 1], [5, 4], [2, 4, 1]):
        a, b = evaluar_viaje(ruta, con, km), evaluar_viaje(ruta, sin, km)
        assert a.coste_total >= b.coste_total - 1e-6
        assert a.regreso >= b.regreso
        assert all(x.llegada >= y.llegada for x, y in zip(a.paradas, b.paradas))
        assert a.duracion_minima_h == pytest.approx(b.duracion_minima_h)
        assert (a.regreso - a.salida).total_seconds() / 3600 + con.params.carga_h >= a.duracion_minima_h - 1e-9


def test_desplazar_con_horarios_vuelve_a_calcular():
    esc = _escenario()
    km = matriz_escenario(esc)
    v = evaluar_viaje([0, 1], esc, km)
    for horas in (1, 5, 13):
        w = desplazar_viaje(v, v.salida + timedelta(hours=horas))
        assert w.salida == v.salida + timedelta(hours=horas)
        assert _dentro_de_horario(w)


def test_holgura_exacta_con_horarios():
    esc = _escenario()
    km = matriz_escenario(esc)
    ped = [replace(p, limite=VIERNES + timedelta(days=2)) for p in esc.pedidos]
    esc = replace(esc, pedidos=ped)
    v = evaluar_viaje([0, 1], esc, km)
    assert v.factible
    h = v.holgura_h
    assert h >= 0
    tarde = v.resimular(v.salida + timedelta(hours=h))
    assert all(p.llegada <= p.pedido.limite for p in tarde.paradas)


# --- Tráfico --------------------------------------------------------------------------------------

def test_trafico_solo_en_hora_punta_y_laborables():
    p = Parametros(trafico_factor=1.5, trafico_km_urbanos=15)

    def duracion(inicio: datetime) -> float:
        reloj = RelojConductor(inicio, p)
        reloj.conducir(1.0, 60.0)                         # 60 km, 15 urbanos a cada lado
        return (reloj.t - inicio).total_seconds() / 3600

    assert duracion(datetime(2026, 12, 4, 12, 0)) == pytest.approx(1.0)        # viernes a mediodía
    assert duracion(datetime(2026, 12, 4, 7, 0)) == pytest.approx(1.25)        # 30 de los 60 min, x1,5
    assert duracion(datetime(2026, 12, 5, 7, 0)) == pytest.approx(1.0)         # sábado
    # Sale a las 9:50: los primeros km urbanos cruzan el final de la hora punta
    assert 1.0 < duracion(datetime(2026, 12, 4, 9, 50)) < 1.125


def test_trafico_mantiene_los_eventos_continuos():
    esc = _escenario(trafico=1.5)
    km = matriz_escenario(esc)
    v = evaluar_viaje([0, 1, 2], esc, km)
    for a, b in zip(v.eventos, v.eventos[1:]):
        assert a["fin"] == b["inicio"]
    por_tramo: dict[int, float] = {}
    for e in v.eventos:
        if e["tipo"] == "conduccion":
            assert e["f1"] >= e["f0"]
            por_tramo[e["tramo"]] = e["f1"]
    assert all(f == pytest.approx(1.0) for f in por_tramo.values())
    sin = evaluar_viaje([0, 1, 2], _escenario(), km)
    assert v.horas_conduccion >= sin.horas_conduccion


# --- Planificación completa ---------------------------------------------------------------------

@pytest.mark.parametrize("algoritmo", ["directo", "clarke-wright", "ortools", "columnas", "flota"])
def test_planificar_con_horarios_y_trafico(algoritmo):
    esc = _escenario(trafico=1.5)
    sol = planificar(esc, algoritmo, segundos=3)
    assert sol.pedidos_fuera_plazo == 0
    assert all(_dentro_de_horario(v) for v in sol.viajes)
    # Ningún camión empieza un viaje antes de volver del anterior y cargar
    for indices in sol.camiones:
        for a, b in zip(indices, indices[1:]):
            assert sol.viajes[b].salida >= sol.viajes[a].regreso + timedelta(hours=esc.params.carga_h) - \
                timedelta(seconds=1)
    assert sol.parametros_algoritmo["conductores_necesarios"] >= 1


# --- Límites semanales del conductor -----------------------------------------------------------

def _viaje_falso(inicio: datetime, horas: float) -> Viaje:
    """Viaje de un día con `horas` de conducción seguidas, para probar la asignación."""
    fin = inicio + timedelta(hours=horas)
    return Viaje(paradas=[], salida=inicio, regreso=fin, km_total=0, horas_conduccion=horas, horas_trabajo=horas,
                 pernoctas=0, unidades=0, litros=0, kg_co2=0, coste_combustible=0, coste_peajes=0,
                 coste_mantenimiento=0, coste_fijo=0, coste_conductor=0, coste_dietas=0, factible=True,
                 eventos=[{"tipo": "conduccion", "inicio": inicio, "fin": fin, "tramo": 0, "f0": 0, "f1": 1}])


def test_conduccion_por_semana_parte_en_el_lunes():
    v = _viaje_falso(datetime(2026, 12, 6, 20, 0), 8)      # domingo 20:00 a lunes 04:00
    horas = conduccion_por_semana(v)
    assert horas == {datetime(2026, 11, 30).date(): pytest.approx(4), datetime(2026, 12, 7).date(): pytest.approx(4)}


def test_asignacion_respeta_56_h_90_h_y_descansos():
    p = Parametros(carga_h=0.0, jornadas_max_semana=6)
    # Un viaje de 9 h cada día durante tres semanas, empezando el lunes 30/11 a las 6:00
    viajes = [_viaje_falso(datetime(2026, 11, 30, 6, 0) + timedelta(days=d), 9) for d in range(21)]
    asignacion, usados = asignar_conductores(viajes, p)
    assert usados >= 2                                      # uno solo haría 63 h la primera semana
    por_conductor: dict[int, list[Viaje]] = {}
    for k, c in asignacion.items():
        por_conductor.setdefault(c, []).append(viajes[k])
    for lista in por_conductor.values():
        lista.sort(key=lambda v: v.salida)
        semanas: dict = {}
        for v in lista:
            for s, h in conduccion_por_semana(v).items():
                semanas[s] = semanas.get(s, 0) + h
        assert max(semanas.values()) <= 56 + 1e-9
        for s, h in semanas.items():
            assert h + semanas.get(s + timedelta(days=7), 0) <= 90 + 1e-9
        racha = 1
        for a, b in zip(lista, lista[1:]):
            descanso = (b.salida - a.regreso).total_seconds() / 3600
            assert descanso >= 11 - 1e-9
            racha = 1 if descanso >= 45 - 1e-9 else racha + 1
            assert racha <= 6


def test_asignacion_con_plantilla_corta_deja_viajes_sin_conductor():
    p = Parametros(carga_h=0.0, jornadas_max_semana=6)
    viajes = [_viaje_falso(datetime(2026, 11, 30, 6, 0) + timedelta(days=d), 9) for d in range(7)]
    asignacion, usados = asignar_conductores(viajes, p, ids=[7])
    assert usados == 1
    assert sum(c is None for c in asignacion.values()) == 1     # el 7.º día pasaría de 6 jornadas y de 56 h
