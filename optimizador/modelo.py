"""Clases de datos del optimizador.

Son estructuras simples (dataclasses) sin lógica de base de datos, para que el
algoritmo se pueda probar con datos sintéticos.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta


@dataclass(frozen=True)
class Pedido:
    """Pedido a entregar en un destino.

    listo:   momento en que el pedido está fabricado y el almacén abre (puede cargarse).
    limite:  momento máximo de entrega (caducidad menos el margen de seguridad).
    """

    id: int
    id_destino: int
    lat: float
    lon: float
    unidades: int
    listo: datetime
    limite: datetime
    caducidad: datetime
    descarga_h: float = 0.5
    pais: str = "ES"
    # Horario de recepción del destino; None = abierto siempre. La descarga tiene que
    # empezar y terminar dentro del horario (todos los días).
    apertura: time | None = None
    cierre: time | None = None


@dataclass(frozen=True)
class TipoVehiculo:
    """Tipo de camión de la flota (homogénea) y sus costes por km."""

    id: int
    nombre: str
    capacidad: int
    velocidad_kmh: float
    litros_km: float
    kg_co2_km: float
    coste_combustible_km: float
    coste_peaje_km: float
    coste_mantenimiento_km: float
    coste_fijo_km: float
    precio_adquisicion: float = 0.0

    @property
    def coste_km_sin_conductor(self) -> float:
        """Coste variable y fijo imputado por km, sin contar al conductor."""
        return self.coste_combustible_km + self.coste_peaje_km + self.coste_mantenimiento_km + self.coste_fijo_km


@dataclass(frozen=True)
class Parametros:
    """Parámetros de negocio y de normativa (tabla ParametrosSistema)."""

    factor_carretera: float = 1.25
    coste_conductor_h: float = 22.0
    dieta_dia: float = 55.0
    pernocta: float = 45.0
    conduccion_max_diaria_h: float = 9.0
    conduccion_continua_max_h: float = 4.5
    pausa_h: float = 0.75
    descanso_diario_h: float = 11.0
    carga_h: float = 1.0
    # Tráfico: en hora punta de los días laborables, los km urbanos (los primeros y los
    # últimos de cada tramo) tardan trafico_factor veces más. 1 = sin tráfico.
    trafico_factor: float = 1.0
    trafico_km_urbanos: float = 15.0
    horas_punta: tuple[tuple[float, float], ...] = ((7.0, 10.0), (17.0, 20.0))
    # Horario de recepción de los destinos (False = se ignora)
    usar_horarios: bool = True
    # Límites semanales del conductor (Reglamento CE 561/2006)
    conduccion_max_semanal_h: float = 56.0
    conduccion_max_bisemanal_h: float = 90.0
    descanso_semanal_h: float = 45.0
    # Jornadas seguidas antes del descanso semanal dentro de un viaje (0 = no se aplica en el
    # viaje). La BD usa 6; los viajes reales no llegan a tantas jornadas.
    jornadas_max_semana: int = 0


@dataclass(frozen=True)
class Almacen:
    id: int
    nombre: str
    lat: float
    lon: float


@dataclass(frozen=True)
class TarifaExterna:
    """Tarifa del operador logístico externo: fijo + km de ida + unidades."""

    fijo_envio: float
    coste_km: float
    coste_unidad: float


@dataclass
class Escenario:
    """Todo lo necesario para planificar: pedidos, almacén, camión y parámetros."""

    id: int
    almacen: Almacen
    pedidos: list[Pedido]
    tipo: TipoVehiculo
    params: Parametros = field(default_factory=Parametros)
    tarifa: TarifaExterna | None = None
    # Carreteras reales: {(punto_a, punto_b): (km, horas de camión)} con 0 = almacén y si no, IdDestino.
    carretera: dict | None = None
    # Horas de conducción entre nodos (0 = almacén, i + 1 = pedido i); la rellena matriz_escenario.
    horas: list | None = None


@dataclass
class Parada:
    pedido: Pedido
    km_desde_anterior: float
    llegada: datetime
    salida: datetime


@dataclass
class Viaje:
    """Un viaje de un camión: sale de Mataró, entrega sus pedidos y vuelve."""

    paradas: list[Parada]
    salida: datetime
    regreso: datetime
    km_total: float
    horas_conduccion: float
    horas_trabajo: float
    pernoctas: int
    unidades: int
    litros: float
    kg_co2: float
    coste_combustible: float
    coste_peajes: float
    coste_mantenimiento: float
    coste_fijo: float
    coste_conductor: float
    coste_dietas: float
    factible: bool
    motivo: str = ""
    eventos: list[dict] = field(default_factory=list)   # línea de tiempo del conductor (ver tiempos.py)
    # Duración mínima posible (carga + viaje), sin tráfico ni esperas, salga cuando salga
    duracion_minima_h: float = 0.0
    # Rígido: sin horarios ni tráfico, así que salir más tarde desplaza todas las horas por igual
    rigido: bool = True
    # Vuelve a calcular el viaje con otra hora de salida (la pone evaluar_viaje)
    resimular: Callable[[datetime], Viaje] | None = field(default=None, repr=False, compare=False)
    _holgura: float | None = field(default=None, repr=False, compare=False)

    @property
    def coste_total(self) -> float:
        return (self.coste_combustible + self.coste_peajes + self.coste_mantenimiento
                + self.coste_fijo + self.coste_conductor + self.coste_dietas)

    @property
    def ids_pedidos(self) -> list[int]:
        return [p.pedido.id for p in self.paradas]

    @property
    def holgura_h(self) -> float:
        """Horas que se puede retrasar la salida sin que ninguna entrega pase su límite.

        En un viaje rígido es lo que le sobra a la entrega más justa. Con horarios o
        tráfico, retrasar la salida no retrasa todas las horas por igual (una espera
        puede absorberlo o se puede llegar con el destino cerrado), así que se busca
        por bisección, simulando el viaje, con precisión de medio minuto.
        """
        simple = min((p.pedido.limite - p.llegada).total_seconds() / 3600 for p in self.paradas)
        if self.rigido or self.resimular is None or simple < 0:
            return simple
        if self._holgura is None:
            def a_tiempo(horas: float) -> bool:
                v = self.resimular(self.salida + timedelta(hours=horas))
                return all(p.llegada <= p.pedido.limite for p in v.paradas)

            bajo = 0.0                     # a tiempo: es la salida actual
            alto = max((p.pedido.limite - self.salida).total_seconds() / 3600 for p in self.paradas)
            if a_tiempo(alto):
                bajo = alto
            while alto - bajo > 1 / 120:
                medio = (bajo + alto) / 2
                bajo, alto = (medio, alto) if a_tiempo(medio) else (bajo, medio)
            self._holgura = bajo
        return self._holgura

    def regreso_si_sale(self, salida: datetime) -> datetime:
        """Hora de vuelta a Mataró si el viaje sale a otra hora."""
        if self.rigido or self.resimular is None:
            return self.regreso + (salida - self.salida)
        return self.resimular(salida).regreso


def _coma(valor: float, decimales: int) -> str:
    """Número con coma decimal, como se escribe en español."""
    return f"{valor:.{decimales}f}".replace(".", ",")


@dataclass
class Solucion:
    """Resultado de una planificación."""

    algoritmo: str
    viajes: list[Viaje]
    camiones: list[list[int]]          # índices de self.viajes asignados a cada camión, en orden
    tiempo_calculo_s: float
    parametros_algoritmo: dict = field(default_factory=dict)
    coste_externalizado: float = 0.0   # mismo reparto con el operador externo

    @property
    def num_camiones(self) -> int:
        return len(self.camiones)

    @property
    def km_total(self) -> float:
        return sum(v.km_total for v in self.viajes)

    @property
    def coste_total(self) -> float:
        return sum(v.coste_total for v in self.viajes)

    @property
    def kg_co2(self) -> float:
        return sum(v.kg_co2 for v in self.viajes)

    @property
    def demostrado(self) -> bool:
        """Si está demostrado el objetivo principal: los camiones con "flota"; los viajes con "columnas"."""
        info = self.parametros_algoritmo
        return bool(info.get("flota_optima", info.get("optimo", False)))

    @property
    def garantia(self) -> str:
        """Qué se ha demostrado (solo con los algoritmos "flota" y "columnas"; si no, vacío).

        Con "flota": el mínimo de camiones (sin contar los camiones de más), cuánto
        podría bajar el coste como mucho, comparado con cualquier plan, use los
        camiones que use, y la espera media de los pedidos con su cota.
        Con "columnas": el óptimo de su objetivo (penalización por viaje + coste real),
        sin incluir el número de camiones, que se calcula después.
        """
        info = self.parametros_algoritmo
        if "flota_optima" in info:
            extra = info.get("camiones_extra", 0)
            flota = self.num_camiones - extra          # sin los camiones de más
            minimo = info["camiones_minimos"]
            if info["flota_optima"]:
                partes = [f"{flota} camiones es el mínimo demostrado."]
            elif minimo is None:
                partes = [f"{flota} camiones es lo mejor encontrado, sin mínimo demostrado."]
            elif minimo < flota:
                partes = [f"{flota} camiones es lo mejor encontrado; el mínimo está entre {minimo} y {flota}."]
            else:      # el mínimo no cuenta los pedidos que no pueden llegar a tiempo
                partes = [f"{flota} camiones, con algún pedido fuera de plazo."]
            if extra:
                verbo = "Se usa" if extra == 1 else "Se usan"
                partes.append(f"{verbo} {extra} más ({self.num_camiones} en total) para entregar antes.")
            if info["margen_pct"] is None:
                partes.append("Coste sin margen demostrado: prueba con más segundos.")
            elif info["margen_pct"] == 0:
                partes.append("Ningún plan cuesta menos, use los camiones que use.")
            else:
                partes.append(f"El coste podría bajar como mucho un {_coma(math.ceil(100 * info['margen_pct'] - 1e-9) / 100, 2)} %.")
            espera, minima = info.get("espera_media_h"), info.get("espera_minima_h")
            if espera is not None:
                frase = f"Los pedidos esperan de media {_coma(espera, 1)} h a que salga su viaje"
                if minima is not None:     # hacia abajo, porque es una cota inferior
                    frase += f"; con estos viajes y camiones, no menos de {_coma(math.floor(10 * minima) / 10, 1)} h"
                partes.append(frase + ".")
            return " ".join(partes)
        if "optimo" not in info:
            return ""
        if info["optimo"]:
            return (f"Óptimo demostrado con {len(self.viajes)} viajes para el objetivo del cálculo "
                    "(penalización por viaje + coste real).")
        if info["margen_pct"] is None:
            return "Mejor solución encontrada, sin margen demostrado. Prueba con más segundos."
        margen = f"{info['margen_pct']:.2f}".replace(".", ",")
        return (f"{len(self.viajes)} viajes es el mínimo demostrado. "
                f"Con ese número de viajes, el coste podría bajar como mucho un {margen} %.")

    @property
    def entrega_media_h(self) -> float:
        """Horas medias desde que cada pedido está listo en el almacén hasta que se entrega."""
        horas = [(p.llegada - p.pedido.listo).total_seconds() / 3600 for v in self.viajes for p in v.paradas]
        return sum(horas) / len(horas) if horas else 0.0

    @property
    def vida_util_minima_h(self) -> float:
        """Menor tiempo que le queda a un pedido hasta caducar cuando se entrega, en horas."""
        horas = [(p.pedido.caducidad - p.llegada).total_seconds() / 3600 for v in self.viajes for p in v.paradas]
        return min(horas) if horas else 0.0

    @property
    def pedidos_fuera_plazo(self) -> int:
        return sum(1 for v in self.viajes for p in v.paradas if p.llegada > p.pedido.limite)
