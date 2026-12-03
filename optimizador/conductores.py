"""Asignación de conductores a los viajes con los límites del Reglamento (CE) 561/2006.

Un conductor puede hacer un viaje si:
    * ha descansado al menos el descanso diario (11 h) desde su viaje anterior;
    * con el viaje no pasa de jornadas_max_semana jornadas (6) desde su último
      descanso semanal (45 h seguidas sin trabajar);
    * no pasa de 56 h de conducción en ninguna semana (de lunes a domingo) ni de
      90 h en dos semanas seguidas.

Cada descanso diario dentro de un viaje separa dos jornadas. Las horas de
conducción de cada semana salen de los eventos del viaje (tiempos.py).

Voraz por hora de inicio del viaje: entre los conductores que pueden hacerlo,
elige el que terminó más tarde, para dejar descansar a los demás. Sin lista de
conductores, crea uno nuevo cuando ninguno puede: así se calcula cuántos hacen
falta para el plan.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .modelo import Parametros, Viaje

_EPS = 1e-9


def _lunes(t: datetime) -> date:
    return (t - timedelta(days=t.weekday())).date()


def conduccion_por_semana(v: Viaje) -> dict[date, float]:
    """Horas de conducción del viaje en cada semana, identificada por su lunes."""
    horas: dict[date, float] = defaultdict(float)
    for e in v.eventos:
        if e["tipo"] != "conduccion":
            continue
        inicio, fin = e["inicio"], e["fin"]
        while inicio < fin:
            siguiente = datetime.combine(_lunes(inicio) + timedelta(days=7), datetime.min.time())
            corte = min(fin, siguiente)
            horas[_lunes(inicio)] += (corte - inicio).total_seconds() / 3600
            inicio = corte
    return dict(horas)


@dataclass
class _Conductor:
    id: int | None
    fin: datetime | None = None                 # fin del último viaje
    jornadas: int = 0                           # jornadas desde el último descanso semanal
    semanas: dict[date, float] = field(default_factory=lambda: defaultdict(float))


def _puede(c: _Conductor, inicio: datetime, jornadas_viaje: int, horas: dict[date, float],
           p: Parametros) -> int | None:
    """Jornadas acumuladas si el conductor puede hacer el viaje; None si no puede."""
    if c.fin is None:
        jornadas = 0
    else:
        descanso = (inicio - c.fin).total_seconds() / 3600
        if descanso >= p.descanso_semanal_h - _EPS:
            jornadas = 0
        elif descanso >= p.descanso_diario_h - _EPS:
            jornadas = c.jornadas
        else:
            return None
    if p.jornadas_max_semana and jornadas + jornadas_viaje > p.jornadas_max_semana:
        return None
    semana = timedelta(days=7)
    for s, h in horas.items():
        if c.semanas[s] + h > p.conduccion_max_semanal_h + _EPS:
            return None
        for a, b in ((s - semana, s), (s, s + semana)):
            dos = c.semanas[a] + horas.get(a, 0.0) + c.semanas[b] + horas.get(b, 0.0)
            if dos > p.conduccion_max_bisemanal_h + _EPS:
                return None
    return jornadas


def asignar_conductores(viajes: list[Viaje], params: Parametros,
                        ids: list[int] | None = None) -> tuple[dict[int, int | None], int]:
    """Devuelve ({índice de viaje: IdConductor o None}, conductores usados).

    Sin `ids`, los conductores se numeran 1, 2, 3… y nunca falta ninguno.
    """
    conductores = [_Conductor(i) for i in ids] if ids is not None else []
    asignacion: dict[int, int | None] = {}
    carga = timedelta(hours=params.carga_h)
    for k in sorted(range(len(viajes)), key=lambda i: viajes[i].salida):
        v = viajes[k]
        inicio = v.salida - carga
        horas = conduccion_por_semana(v)
        jornadas_viaje = v.pernoctas + 1
        mejor, jornadas = None, 0
        for c in conductores:
            j = _puede(c, inicio, jornadas_viaje, horas, params)
            if j is not None and (mejor is None or (c.fin or datetime.min) > (mejor.fin or datetime.min)):
                mejor, jornadas = c, j
        if mejor is None and ids is None:
            mejor = _Conductor(len(conductores) + 1)
            conductores.append(mejor)
        if mejor is None:
            asignacion[k] = None
            continue
        asignacion[k] = mejor.id
        mejor.fin = v.regreso
        mejor.jornadas = jornadas + jornadas_viaje
        for s, h in horas.items():
            mejor.semanas[s] += h
    usados = len({c for c in asignacion.values() if c is not None})
    return asignacion, usados
