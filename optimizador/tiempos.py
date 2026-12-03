"""Reloj del conductor según el Reglamento (CE) 561/2006 (simplificado).

Reglas aplicadas:
    * Tras 4,5 h de conducción continua, pausa de 45 min.
    * Máximo 9 h de conducción al día; después, descanso diario de 11 h.
    * Tras 6 jornadas, descanso semanal de 45 h en vez del diario. Los límites de
      56 h por semana y 90 h en dos semanas dependen de los viajes anteriores del
      conductor: se aplican al asignar conductores (conductores.py).
    * Si el destino está cerrado, el conductor espera. Una espera de 11 h o más
      cuenta como descanso diario; una de 45 min o más, como pausa. El resto de
      la espera se paga como trabajo.

Tráfico: los días laborables, en hora punta (de 7 a 10 y de 17 a 20 h por
defecto), los km urbanos de cada tramo (los primeros y los últimos) tardan
trafico_factor veces más. Las horas de cada tramo son las de un camión sin tráfico.

Simplificaciones: no se modelan las ampliaciones a 10 h, los descansos
reducidos ni los semanales reducidos; las descargas no cuentan como pausa.

El reloj registra cada evento (conducción, pausa, descanso, carga, descarga)
con su hora de inicio y fin y la posición en el tramo, para poder reproducir
el viaje en la simulación en tiempo real.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from .modelo import Parametros

_EPS = 1e-9


def reloj_minimo(horas: float, p: Parametros) -> float:
    """Horas de reloj que pasan como mínimo al conducir `horas`, con las pausas y descansos diarios.

    Es lo que tarda el reloj sin tráfico ni esperas (lo mismo que Datos.reloj en
    columnas.py). Con tráfico, esperas o descansos semanales solo puede tardar más.
    """
    dia = p.conduccion_max_diaria_h
    descansos = max(math.ceil(horas / dia - _EPS) - 1, 0)
    resto = horas - descansos * dia
    pausas_dia = math.ceil(dia / p.conduccion_continua_max_h - _EPS) - 1
    pausas = descansos * pausas_dia + max(math.ceil(resto / p.conduccion_continua_max_h - _EPS) - 1, 0)
    return horas + pausas * p.pausa_h + descansos * p.descanso_diario_h


class RelojConductor:
    """Lleva la hora actual y las horas conducidas de un conductor durante un viaje."""

    def __init__(self, inicio: datetime, params: Parametros):
        self.t = inicio
        self.p = params
        self.conduccion_dia = 0.0       # horas conducidas desde el último descanso diario
        self.conduccion_continua = 0.0  # horas conducidas desde la última pausa
        self.horas_conduccion = 0.0
        self.horas_pausa = 0.0
        self.horas_otras = 0.0          # carga y descargas
        self.descansos_diarios = 0      # descansos diarios o semanales (cada uno, una pernocta)
        self.jornadas = 1               # jornadas desde el último descanso semanal
        self.tramo = 0                  # tramo del viaje que se está recorriendo (0 = Mataró -> 1ª parada)
        self.eventos: list[dict] = []

    def _evento(self, tipo: str, inicio: datetime, fin: datetime, f0: float, f1: float) -> None:
        self.eventos.append({"tipo": tipo, "inicio": inicio, "fin": fin, "tramo": self.tramo, "f0": f0, "f1": f1})

    def _descansar(self, frac: float) -> None:
        """Descanso diario o, tras jornadas_max_semana jornadas, semanal."""
        semanal = 0 < self.p.jornadas_max_semana <= self.jornadas
        horas = self.p.descanso_semanal_h if semanal else self.p.descanso_diario_h
        fin = self.t + timedelta(hours=horas)
        self._evento("descanso", self.t, fin, frac, frac)
        self.t = fin
        self.conduccion_dia = 0.0
        self.conduccion_continua = 0.0
        self.descansos_diarios += 1
        self.jornadas = 1 if semanal else self.jornadas + 1

    def _hora(self, t: datetime) -> float:
        return t.hour + t.minute / 60 + (t.second + t.microsecond / 1e6) / 3600

    def es_punta(self, t: datetime) -> bool:
        """Si a la hora t hay tráfico de hora punta (días laborables)."""
        if self.p.trafico_factor <= 1 or t.weekday() >= 5:
            return False
        h = self._hora(t)
        return any(a <= h < b for a, b in self.p.horas_punta)

    def _hasta_cambio(self, t: datetime) -> float:
        """Horas hasta el siguiente inicio o fin de hora punta (o la medianoche)."""
        h = self._hora(t)
        return min([b - h for tramo in self.p.horas_punta for b in tramo if b - h > _EPS] + [24 - h])

    def conducir(self, horas: float, km: float = 0.0) -> None:
        """Avanza el reloj conduciendo un tramo de `horas` sin tráfico y `km`, con pausas y descansos.

        Las fracciones f0/f1 de los eventos indican qué parte del tramo actual
        se ha recorrido (0 = inicio del tramo, 1 = final). Con tráfico, los km
        urbanos en hora punta avanzan más despacio y se conduce más tiempo.
        """
        p = self.p
        urbano = min(p.trafico_km_urbanos / km, 0.5) if p.trafico_factor > 1 and km > 0 else 0.0
        bordes = sorted({horas * urbano, horas * (1 - urbano), horas}) if urbano else [horas]
        hecho = 0.0                       # horas del tramo ya recorridas, medidas sin tráfico
        while horas - hecho > _EPS:
            frac = hecho / horas
            if self.conduccion_dia >= p.conduccion_max_diaria_h - _EPS:
                self._descansar(frac)
            if self.conduccion_continua >= p.conduccion_continua_max_h - _EPS:
                fin = self.t + timedelta(hours=p.pausa_h)
                self._evento("pausa", self.t, fin, frac, frac)
                self.t = fin
                self.horas_pausa += p.pausa_h
                self.conduccion_continua = 0.0
            en_ciudad = urbano and (hecho < horas * urbano - _EPS or hecho >= horas * (1 - urbano) - _EPS)
            factor = p.trafico_factor if en_ciudad and self.es_punta(self.t) else 1.0
            borde = next(b for b in bordes if b > hecho + _EPS)
            real = min((borde - hecho) * factor,
                       p.conduccion_max_diaria_h - self.conduccion_dia,
                       p.conduccion_continua_max_h - self.conduccion_continua)
            if urbano:
                real = min(real, self._hasta_cambio(self.t))
            avance = real / factor
            fin = self.t + timedelta(hours=real)
            self._evento("conduccion", self.t, fin, hecho / horas, min(1.0, (hecho + avance) / horas))
            self.t = fin
            self.conduccion_dia += real
            self.conduccion_continua += real
            self.horas_conduccion += real
            hecho += avance

    def esperar(self, hasta: datetime) -> None:
        """Espera en el punto actual (destino cerrado) hasta `hasta`.

        Una espera de un descanso diario o más cuenta como descanso; si no, se
        paga como trabajo, y si dura una pausa o más, cuenta como pausa.
        """
        horas = (hasta - self.t).total_seconds() / 3600
        if horas <= _EPS:
            return
        if horas >= self.p.descanso_diario_h - _EPS:
            self._evento("descanso", self.t, hasta, 1.0, 1.0)
            self.conduccion_dia = 0.0
            self.conduccion_continua = 0.0
            self.descansos_diarios += 1
            self.jornadas = 1 if horas >= self.p.descanso_semanal_h - _EPS else self.jornadas + 1
        else:
            self._evento("espera", self.t, hasta, 1.0, 1.0)
            self.horas_otras += horas
            if horas >= self.p.pausa_h - _EPS:
                self.conduccion_continua = 0.0
        self.t = hasta

    def trabajar(self, horas: float, tipo: str = "descarga") -> None:
        """Trabajo sin conducir (carga o descarga) en el punto actual."""
        fin = self.t + timedelta(hours=horas)
        self._evento(tipo, self.t, fin, 1.0 if tipo == "descarga" else 0.0, 1.0 if tipo == "descarga" else 0.0)
        self.t = fin
        self.horas_otras += horas

    @property
    def horas_trabajo(self) -> float:
        """Horas pagadas al conductor: conducción, pausas, carga y descargas."""
        return self.horas_conduccion + self.horas_pausa + self.horas_otras
