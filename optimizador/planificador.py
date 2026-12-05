"""Orquestador: de un escenario a una solución completa (viajes + flota)."""

from __future__ import annotations

import time

from .conductores import asignar_conductores
from .distancias import matriz_km
from .flota import asignar_flota
from .heuristica import clarke_wright
from .modelo import Escenario, Solucion
from .viajes import coste_externalizado, evaluar_viaje

ALGORITMOS = ("directo", "clarke-wright", "ortools", "columnas", "flota")


def matriz_escenario(esc: Escenario) -> list[list[float]]:
    """Matriz de km con el almacén en la posición 0 y el pedido i en la i + 1.

    Con carreteras reales (esc.carretera) usa los km y tiempos de OSRM y rellena
    esc.horas; si no, línea recta x factor de carretera y velocidad media constante.
    """
    if esc.carretera:
        claves = [0] + [p.id_destino for p in esc.pedidos]
        n = len(claves)
        km = [[0.0] * n for _ in range(n)]
        horas = [[0.0] * n for _ in range(n)]
        for i, a in enumerate(claves):
            for j, b in enumerate(claves):
                if a != b:
                    km[i][j], horas[i][j] = esc.carretera[(a, b)]
        esc.horas = horas
        return km
    esc.horas = None
    puntos = [(esc.almacen.lat, esc.almacen.lon)] + [(p.lat, p.lon) for p in esc.pedidos]
    return matriz_km(puntos, esc.params.factor_carretera)


def planificar(esc: Escenario, algoritmo: str = "flota", segundos: int = 60,
               coste_fijo_viaje: float = 10_000.0, camiones_extra: int = 0, *, refinar_coste: bool = False,
               refinar_llegadas: bool = False) -> Solucion:
    """Calcula las rutas con el algoritmo elegido y asigna los viajes a camiones.

    algoritmo: "directo" (un camión por pedido, línea base), "clarke-wright", "ortools",
               "columnas" (los mejores viajes con penalización por viaje: ver columnas.py)
               o "flota" (menos camiones, después menor coste y después entregas lo antes
               posible: ver flota_minima.py).
    camiones_extra: solo con "flota", camiones de más sobre la flota mínima para entregar antes.
    refinar_coste: solo con "flota", busca un coste menor con la flota encontrada.
    refinar_llegadas: solo con "flota", busca entregas más tempranas con la flota encontrada.
    """
    if algoritmo not in ALGORITMOS:
        raise ValueError(f"Algoritmo desconocido: {algoritmo}. Opciones: {', '.join(ALGORITMOS)}")
    t0 = time.perf_counter()
    km = matriz_escenario(esc)
    info: dict = {}

    if algoritmo == "directo":
        secuencias = [[i] for i in range(len(esc.pedidos))]
    elif algoritmo == "clarke-wright":
        secuencias = clarke_wright(esc, km)
    elif algoritmo == "ortools":
        from .ortools_vrp import resolver_ortools  # import diferido: OR-Tools es pesado
        secuencias = resolver_ortools(esc, km, segundos=segundos, coste_fijo_viaje=coste_fijo_viaje)
    elif algoritmo == "columnas":
        from .columnas import resolver_columnas
        secuencias, info = resolver_columnas(esc, km, segundos=segundos, coste_fijo_viaje=coste_fijo_viaje)
    else:
        from .flota_minima import resolver_flota   # elige los viajes y ya los reparte entre los camiones
        coste_fijo_viaje = 0.0                     # este método no usa la penalización por viaje
        viajes, camiones, info = resolver_flota(esc, km, segundos=segundos, camiones_extra=camiones_extra,
                                                refinar_coste=refinar_coste, refinar_llegadas=refinar_llegadas)
        if refinar_coste:
            info["refinar_coste"] = True
        if refinar_llegadas:
            info["refinar_llegadas"] = True

    if algoritmo != "flota":
        # Horarios exactos; si un viaje no cumple plazos, se divide en viajes de un pedido
        viajes = []
        for s in secuencias:
            v = evaluar_viaje(s, esc, km)
            if v.factible or len(s) == 1:
                viajes.append(v)
            else:
                viajes += [evaluar_viaje([i], esc, km) for i in s]
        viajes, camiones = asignar_flota(viajes, esc.params)

    # Conductores que hacen falta con los descansos y los límites semanales (sin tope de plantilla)
    info["conductores_necesarios"] = asignar_conductores(viajes, esc.params)[1]

    return Solucion(
        algoritmo=algoritmo,
        viajes=viajes,
        camiones=camiones,
        tiempo_calculo_s=time.perf_counter() - t0,
        parametros_algoritmo={"segundos": segundos, "coste_fijo_viaje": coste_fijo_viaje,
                              "id_tipo_vehiculo": esc.tipo.id, **info},
        coste_externalizado=coste_externalizado(esc, km),
    )
