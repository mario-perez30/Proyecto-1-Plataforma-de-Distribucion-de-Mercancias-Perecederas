"""Búsqueda de la mejor solución con generación de columnas y cota inferior.

El problema se plantea como una partición: entre todos los viajes posibles hay
que elegir los que cubren cada pedido exactamente una vez con

    mínimo  Σ (coste_fijo_viaje + coste real del viaje)

El coste de cada viaje es el mismo que calcula evaluar_viaje. Las pausas y los
descansos solo dependen de las horas de conducción acumuladas, así que el coste
y las horas de llegada tienen fórmula cerrada y se calculan con numpy.

Pasos:
    1. Si los viajes posibles son pocos (camiones pequeños), se generan todos.
       Si son demasiados, se generan solo los que pueden mejorar la solución
       (generación de columnas) hasta que no queda ninguno con coste reducido
       negativo. En los dos casos se resuelve la relajación lineal, cuyo valor
       es una cota inferior: ninguna solución puede costar menos.
    2. Se toman todos los viajes con coste reducido menor que g, se refuerza su
       cota con cortes de subconjuntos y CP-SAT elige la mejor combinación
       entera. Se parte de Clarke-Wright, así que el objetivo nunca es peor.
    3. Se repite con g mayor. Los viajes que quedan fuera no pueden dar una
       solución por debajo de cota + g. Si la mejor solución no supera ni ese
       valor ni la cota de los viajes incluidos, es la óptima.

Qué se demuestra: el óptimo de este modelo (un viaje sale cuando todos sus
pedidos están listos, coste = coste_fijo_viaje por viaje + coste real), con los
km, tiempos y costes de la BD. No incluye la asignación de viajes a camiones,
que se hace después (flota.py).
"""

from __future__ import annotations

import math
import time
from itertools import combinations

import numpy as np
from ortools.linear_solver import pywraplp
from ortools.sat.python import cp_model

from .heuristica import clarke_wright
from .modelo import Escenario
from .viajes import evaluar_viaje

_EPS = 1e-9
_TOL = 1e-4                  # € por viaje: tolerancia del coste reducido
_ESCALA = 10_000             # € -> enteros para CP-SAT
_TOPE_ENUMERAR = 1_500_000   # viajes parciales para generarlos todos
_TOPE_GENERAR = 6_000_000    # viajes parciales en cada generación de columnas
_PASO = 100                  # unidades por escalón de capacidad en la cota de vuelta
_MAX_CANDIDATAS = 60_000     # viajes candidatos que se refuerzan con cortes
_MAX_ELEGIR = 10_000         # viajes candidatos para CP-SAT si no caben todos
_MAX_PEDIDOS_CORTES = 250    # los cortes usan memoria proporcional a pedidos³

Ruta = tuple[int, ...]       # nodos 1..n en orden de entrega
Columna = tuple[Ruta, float]


class LimiteBusqueda(Exception):
    """Hay demasiados viajes posibles o se ha agotado el tiempo."""


class Datos:
    """Escenario en matrices, con el almacén en la posición 0 y los pedidos en 1..n."""

    def __init__(self, esc: Escenario, km: list[list[float]], indices: list[int]):
        p, tipo = esc.params, esc.tipo
        pedidos = [esc.pedidos[i] for i in indices]
        nodos = np.array([0] + [i + 1 for i in indices])
        self.p = p
        self.n = len(pedidos)
        self.capacidad = tipo.capacidad
        self.km = np.array(km, dtype=float)[np.ix_(nodos, nodos)]
        if esc.horas:
            self.horas = np.array(esc.horas, dtype=float)[np.ix_(nodos, nodos)]
        else:
            self.horas = self.km / tipo.velocidad_kmh
        self.unidades = np.array([0] + [x.unidades for x in pedidos])
        self.descarga = np.array([0.0] + [x.descarga_h for x in pedidos])
        origen = min(x.listo for x in pedidos)
        self.salida = np.array([0.0] + [(x.listo - origen).total_seconds() / 3600 + p.carga_h for x in pedidos])
        self.limite = np.array([0.0] + [(x.limite - origen).total_seconds() / 3600 for x in pedidos])
        self.coste_km = tipo.coste_km_sin_conductor
        self.pausas_dia = math.ceil(p.conduccion_max_diaria_h / p.conduccion_continua_max_h - _EPS) - 1

        # Pausas, dietas y pernoctas crecen a saltos con las horas. Para podar se usa una
        # recta por debajo de la escalera (a·H + b): toca como mucho en los puntos de salto.
        por_dia = self.pausas_dia * p.pausa_h * p.coste_conductor_h + p.dieta_dia + p.pernocta
        pendiente = por_dia / p.conduccion_max_diaria_h
        dias = np.arange(3)[:, None] * p.conduccion_max_diaria_h      # la diferencia se repite cada día
        cortes = dias + np.arange(1, self.pausas_dia + 1) * p.conduccion_continua_max_h
        puntos = np.concatenate([dias.ravel()[1:], cortes.ravel()])
        self.base = float(np.min(self._escalera(puntos) - pendiente * puntos)) - 1e-6
        self.arco = self.km * self.coste_km + self.horas * (p.coste_conductor_h + pendiente)

    def _descansos_y_pausas(self, horas):
        """Descansos diarios y pausas tras conducir `horas` (igual que RelojConductor)."""
        dia = self.p.conduccion_max_diaria_h
        descansos = np.maximum(np.ceil(horas / dia - _EPS) - 1, 0)
        resto = horas - descansos * dia
        pausas = np.maximum(np.ceil(resto / self.p.conduccion_continua_max_h - _EPS) - 1, 0)
        return descansos, descansos * self.pausas_dia + pausas

    def _escalera(self, horas):
        descansos, pausas = self._descansos_y_pausas(horas)
        return (pausas * self.p.pausa_h * self.p.coste_conductor_h
                + (descansos + 1) * self.p.dieta_dia + descansos * self.p.pernocta)

    def reloj(self, horas):
        """Horas de reloj que pasan al conducir `horas`, con pausas y descansos."""
        descansos, pausas = self._descansos_y_pausas(horas)
        return horas + pausas * self.p.pausa_h + descansos * self.p.descanso_diario_h

    def coste(self, km, horas, descarga):
        """Coste real de un viaje completo: el mismo que Viaje.coste_total."""
        return (km * self.coste_km + self.p.coste_conductor_h * (horas + self.p.carga_h + descarga)
                + self._escalera(horas))


def _cota_vuelta(d: Datos, duales: np.ndarray) -> tuple[np.ndarray, int]:
    """Menor coste reducido desde cada nodo hasta Mataró según la capacidad restante.

    Es una relajación (puede repetir pedidos y redondea la demanda hacia abajo),
    así que nunca supera el valor real. Los pedidos menores que un escalón
    cuentan como uno; se compensa con un escalón extra por cada pedido pequeño.
    """
    extra = int((d.unidades[1:] < _PASO).sum())
    escalones = d.capacidad // _PASO + extra
    demanda = np.maximum(d.unidades // _PASO, 1)
    arco = (d.arco + d.descarga * d.p.coste_conductor_h - duales)[:, 1:].copy()
    np.fill_diagonal(arco[1:, :], np.inf)
    fin = d.arco[:, 0]
    nodos = np.arange(1, d.n + 1)
    cota = np.empty((escalones + 1, d.n + 1))
    for q in range(escalones + 1):
        cabe = demanda[1:] <= q
        cota[q] = fin
        if cabe.any():
            js = nodos[cabe]
            cota[q] = np.minimum(fin, (arco[:, cabe] + cota[q - demanda[js], js]).min(axis=1))
    return cota, extra


def generar_viajes(d: Datos, duales: np.ndarray, fijo: float, umbral: float, fin: float,
                   tope: int = _TOPE_GENERAR, haz: int | None = None) -> tuple[list[tuple[Ruta, float, float]], bool]:
    """Genera los viajes con coste reducido < umbral: [(ruta, coste, coste reducido)] y si están todos.

    Alarga los viajes pedido a pedido y descarta los que no caben, los que no
    llegan a tiempo, los que no pueden bajar del umbral y los dominados (mismos
    pedidos y mismo último destino, con más km, más horas y menos margen).
    De cada grupo de pedidos devuelve el orden más barato.

    fijo: coste fijo por viaje menos el dual del número de viajes.
    haz:  si se indica, solo conserva los mejores viajes parciales (rápido, pero incompleto).
    """
    cota_vuelta, extra = _cota_vuelta(d, duales)
    coste_h = d.p.coste_conductor_h
    nodos = np.arange(1, d.n + 1)
    rutas = np.zeros((1, 0), np.int32)
    carga, ultimo = np.zeros(1, np.int64), np.zeros(1, np.int64)
    km, horas, descarga = np.zeros(1), np.zeros(1), np.zeros(1)
    valor = np.full(1, fijo + d.base + coste_h * d.p.carga_h)   # coste reducido acumulado (cota)
    salida, tope_salida = np.full(1, -np.inf), np.full(1, np.inf)
    resultado: list[tuple[Ruta, float, float]] = []
    completo = True

    while True:
        partes, total = [], 0
        for ini in range(0, len(rutas), 4000):
            if time.perf_counter() > fin:
                raise LimiteBusqueda
            s = slice(ini, ini + 4000)
            u = ultimo[s]
            carga_n = carga[s][:, None] + d.unidades[None, 1:]
            posible = carga_n <= d.capacidad
            if rutas.shape[1]:
                filas = np.repeat(np.arange(len(u)), rutas.shape[1])
                posible[filas, rutas[s].ravel() - 1] = False
            valor_n = valor[s][:, None] + d.arco[u, 1:] + (d.descarga * coste_h - duales)[None, 1:]
            escalon = np.maximum((d.capacidad - carga_n) // _PASO, 0) + extra
            cota = valor_n + cota_vuelta[escalon, nodos[None, :]]
            posible &= cota < umbral
            f, j = np.nonzero(posible)
            padre, nodo = f + ini, j + 1
            horas_n = horas[padre] + d.horas[ultimo[padre], nodo]
            tope_n = np.minimum(tope_salida[padre], d.limite[nodo] - d.reloj(horas_n) - descarga[padre])
            salida_n = np.maximum(salida[padre], d.salida[nodo])
            m = salida_n <= tope_n + _EPS
            partes.append((padre[m], nodo[m], horas_n[m], tope_n[m], salida_n[m], valor_n[f, j][m], cota[f, j][m]))
            total += int(m.sum())
            if total > tope:
                raise LimiteBusqueda
        if not total:
            return resultado, completo

        padre, nodo, horas_n, tope_n, salida_n, valor_n, cota = (np.concatenate(x) for x in zip(*partes))
        nuevas = np.column_stack([rutas[padre], nodo.astype(np.int32)])
        km_n = km[padre] + d.km[ultimo[padre], nodo]
        descarga_n = descarga[padre] + d.descarga[nodo]
        carga_n = carga[padre] + d.unidades[nodo]

        queda = _no_dominados(nuevas, nodo, km_n, horas_n, tope_n)
        nuevas, nodo, km_n, horas_n, tope_n, salida_n, valor_n, cota, descarga_n, carga_n = (
            x[queda] for x in (nuevas, nodo, km_n, horas_n, tope_n, salida_n, valor_n, cota, descarga_n, carga_n))

        # Cierre de los viajes con la vuelta a Mataró
        coste = d.coste(km_n + d.km[nodo, 0], horas_n + d.horas[nodo, 0], descarga_n)
        reducido = coste + fijo - duales[nuevas].sum(axis=1)
        m = reducido < umbral
        if m.any():
            r, c, rc = nuevas[m], coste[m], reducido[m]
            grupo = np.sort(r, axis=1)
            orden = np.lexsort((c, *grupo.T))
            g = grupo[orden]
            primero = np.ones(len(orden), bool)
            primero[1:] = (g[1:] != g[:-1]).any(axis=1)
            k = orden[primero]
            resultado += zip(map(tuple, r[k].tolist()), c[k].tolist(), rc[k].tolist())
            if len(resultado) > tope:
                raise LimiteBusqueda

        if haz and len(nuevas) > haz:
            completo = False
            k = np.argpartition(cota, haz)[:haz]
            nuevas, nodo, km_n, horas_n, tope_n, salida_n, valor_n, descarga_n, carga_n = (
                x[k] for x in (nuevas, nodo, km_n, horas_n, tope_n, salida_n, valor_n, descarga_n, carga_n))
        rutas, ultimo, km, horas, descarga, carga = nuevas, nodo, km_n, horas_n, descarga_n, carga_n
        valor, salida, tope_salida = valor_n, salida_n, tope_n


def _no_dominados(rutas, nodo, km, horas, tope_salida) -> np.ndarray:
    """Índices de los viajes parciales que no están dominados por otro."""
    grupo = np.sort(rutas, axis=1)
    orden = np.lexsort((horas, km, nodo, *grupo.T))
    g, j = grupo[orden], nodo[orden]
    primero = np.ones(len(orden), bool)
    primero[1:] = (g[1:] != g[:-1]).any(axis=1) | (j[1:] != j[:-1])
    mejor = orden[np.maximum.accumulate(np.where(primero, np.arange(len(orden)), 0))]  # el de menos km
    dominado = ~primero & (horas[mejor] <= horas[orden]) & (tope_salida[mejor] >= tope_salida[orden])
    return orden[~dominado]


def _relajacion(n: int, columnas: list[Columna], fijo: float, viajes_min: int) -> tuple[float, np.ndarray, float]:
    """Relajación lineal: valor, duales de los pedidos (posición 0 sin usar) y dual del nº de viajes."""
    lp = pywraplp.Solver.CreateSolver("GLOP")
    inf = lp.infinity()
    pedidos = [lp.Constraint(1, 1) for _ in range(n)]
    viajes = lp.Constraint(viajes_min, inf)
    objetivo = lp.Objective()
    objetivo.SetMinimization()
    for ruta, coste in columnas:
        x = lp.NumVar(0, inf, "")
        objetivo.SetCoefficient(x, coste + fijo)
        viajes.SetCoefficient(x, 1)
        for j in ruta:
            pedidos[j - 1].SetCoefficient(x, 1)
    if lp.Solve() != pywraplp.Solver.OPTIMAL:
        raise LimiteBusqueda
    return objetivo.Value(), np.array([0.0] + [c.dual_value() for c in pedidos]), viajes.dual_value()


def generar_columnas(d: Datos, columnas: dict[frozenset, Columna], fijo: float, viajes_min: int,
                     fin: float) -> tuple[float, np.ndarray, float]:
    """Resuelve la relajación lineal con todos los viajes posibles sin generarlos todos.

    Añade a `columnas` los viajes que pueden mejorarla hasta que no queda ninguno.
    Empieza con búsquedas rápidas (haz) y termina con una completa: sin ella, el
    valor no sería una cota inferior. Lanza LimiteBusqueda si no le da tiempo.
    """
    haz: int | None = 2000
    while True:
        valor, duales, dual_viajes = _relajacion(d.n, list(columnas.values()), fijo, viajes_min)
        nuevas, completo = generar_viajes(d, duales, fijo - dual_viajes, -_TOL, fin, haz=haz)
        if not nuevas:
            if completo:
                return valor, duales, dual_viajes
            haz = haz * 10 if haz and haz < 200_000 else None
            continue
        for ruta, coste, _ in sorted(nuevas, key=lambda x: x[2])[:600]:
            clave = frozenset(ruta)
            if clave not in columnas or coste < columnas[clave][1]:
                columnas[clave] = (ruta, coste)


def _reforzar(n: int, columnas: list[Columna], fijo: float, viajes_min: int, objetivo: float,
              fin: float) -> tuple[float, list[Columna]]:
    """Sube la cota de estas columnas con cortes y quita las que ya no pueden mejorar `objetivo`.

    Corte de subconjuntos: de cada tres pedidos, como mucho se puede elegir un
    viaje que lleve dos o más (dos viajes así repetirían algún pedido). Lo cumplen
    todas las soluciones enteras, pero no las que combinan "medios viajes".

    Devuelve la cota y las columnas que quedan, de menor a mayor coste reducido.
    """
    lleva = np.zeros((len(columnas), n + 1), bool)
    for k, (ruta, _) in enumerate(columnas):
        lleva[k, list(ruta)] = True
    lp = pywraplp.Solver.CreateSolver("GLOP")
    inf = lp.infinity()
    pedidos = [lp.Constraint(1, 1) for _ in range(n)]
    viajes = lp.Constraint(viajes_min, inf)
    meta = lp.Objective()
    meta.SetMinimization()
    x = []
    for ruta, coste in columnas:
        var = lp.NumVar(0, inf, "")
        x.append(var)
        meta.SetCoefficient(var, coste + fijo)
        viajes.SetCoefficient(var, 1)
        for j in ruta:
            pedidos[j - 1].SetCoefficient(var, 1)

    vivas = np.ones(len(columnas), bool)
    reducido = np.zeros(len(columnas))
    cota = -math.inf
    usados: set[tuple[int, int, int]] = set()
    while lp.Solve() == pywraplp.Solver.OPTIMAL:
        # Primero se lee toda la solución: cambiar el modelo la invalida
        cota = meta.Value()
        valores = np.array([v.solution_value() for v in x])
        reducido = np.array([v.reduced_cost() for v in x])
        sobran = vivas & (cota + reducido > objetivo + 0.01)
        for k in np.nonzero(sobran)[0]:
            x[k].SetUb(0)
        vivas &= ~sobran
        if n > _MAX_PEDIDOS_CORTES or time.perf_counter() > fin:
            break

        # Viajes con dos o más pedidos de cada trío = suma de los pares - 2 x el trío completo
        pares, trios = np.zeros((n + 1, n + 1)), np.zeros((n + 1, n + 1, n + 1))
        for k in np.nonzero(valores > 1e-6)[0]:
            ruta = sorted(columnas[k][0])
            for a, b in combinations(ruta, 2):
                pares[a, b] += valores[k]
                pares[b, a] += valores[k]
            for a, b, c in combinations(ruta, 3):
                trios[a, b, c] += valores[k]
        suma = pares[:, :, None] + pares[:, None, :] + pares[None, :, :] - 2 * trios
        a, b, c = np.nonzero(suma > 1.02)
        m = (a < b) & (b < c)
        a, b, c = a[m], b[m], c[m]
        orden = np.argsort(-suma[a, b, c])[:150]
        nuevos = [t for t in zip(a[orden].tolist(), b[orden].tolist(), c[orden].tolist()) if t not in usados]
        if not nuevos:
            break
        for trio in nuevos:
            usados.add(trio)
            corte = lp.Constraint(-inf, 1)
            for k in np.nonzero(vivas & (lleva[:, list(trio)].sum(axis=1) >= 2))[0]:
                corte.SetCoefficient(x[k], 1)

    orden = np.argsort(reducido, kind="stable")
    return cota - _TOL * (viajes_min + 1), [columnas[k] for k in orden if vivas[k]]


def _elegir(n: int, columnas: list[Columna], fijo: float, viajes_min: int, actual: list[Columna],
            segundos: float) -> tuple[list[Columna], float, bool]:
    """Mejor combinación entera: (columnas elegidas, cota inferior entre estas columnas, si es óptima)."""
    modelo = cp_model.CpModel()
    x = [modelo.NewBoolVar("") for _ in columnas]
    cubren: list[list] = [[] for _ in range(n + 1)]
    for var, (ruta, _) in zip(x, columnas):
        for j in ruta:
            cubren[j].append(var)
    for j in range(1, n + 1):
        modelo.AddExactlyOne(cubren[j])
    modelo.Add(sum(x) >= viajes_min)
    modelo.Minimize(sum(round((coste + fijo) * _ESCALA) * var for var, (_, coste) in zip(x, columnas)))
    en_actual = {frozenset(ruta) for ruta, _ in actual}
    for var, (ruta, _) in zip(x, columnas):
        modelo.AddHint(var, frozenset(ruta) in en_actual)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(segundos, 0.1)
    solver.parameters.num_workers = 8
    estado = solver.Solve(modelo)
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return actual, -math.inf, False
    elegidas = [col for var, col in zip(x, columnas) if solver.Value(var)]
    return elegidas, solver.BestObjectiveBound() / _ESCALA, estado == cp_model.OPTIMAL


def resolver_columnas(esc: Escenario, km: list[list[float]], segundos: int = 30,
                      coste_fijo_viaje: float = 10_000.0,
                      viajes_candidatos: list[list[int]] | None = None) -> tuple[list[list[int]], dict]:
    """Devuelve las secuencias de pedidos (índices de esc.pedidos) y la información de la búsqueda.

    Si se pasa la lista `viajes_candidatos`, añade a ella los viajes más prometedores.

    Información: optimo (si está demostrado), viajes_minimos (cota del nº de
    viajes), cota_coste y margen_pct (coste mínimo demostrado con ese nº de
    viajes y cuánto podría bajar el coste real como mucho; None si no se conocen).
    Con coste_fijo_viaje = 0, cota_coste vale para cualquier número de viajes.
    El tiempo es orientativo: se comprueba entre pasos.
    """
    fin = time.perf_counter() + segundos
    individuales = [evaluar_viaje([i], esc, km) for i in range(len(esc.pedidos))]
    indices = [i for i, v in enumerate(individuales) if v.factible]
    aparte = [[i] for i, v in enumerate(individuales) if not v.factible]   # no llegan ni yendo solos
    info = {"optimo": False, "viajes_minimos": None, "cota_coste": None, "margen_pct": None}
    if not indices:
        return aparte, info

    d = Datos(esc, km, indices)
    fijo = coste_fijo_viaje
    nodo_de = {i: k for k, i in enumerate(indices, start=1)}
    inicial = [(tuple(nodo_de[i] for i in r), evaluar_viaje(r, esc, km).coste_total)
               for r in clarke_wright(esc, km) if all(i in nodo_de for i in r)]
    columnas: dict[frozenset, Columna] = {frozenset(r): (r, c) for r, c in inicial}
    for i, k in nodo_de.items():
        columnas.setdefault(frozenset((k,)), ((k,), individuales[i].coste_total))

    def objetivo(sol: list[Columna]) -> float:
        return sum(c + fijo for _, c in sol)

    mejor = inicial
    viajes_min = math.ceil(int(d.unidades.sum()) / d.capacidad)
    cota: float | None = None
    todas = False
    try:
        # 1. Viajes posibles y cota inferior
        try:
            viajes, _ = generar_viajes(d, np.zeros(d.n + 1), 0.0, np.inf, fin, tope=_TOPE_ENUMERAR)
            columnas = {frozenset(r): (r, c) for r, c, _ in viajes}
            todas = True
        except LimiteBusqueda:
            pass
        if todas:
            lista = list(columnas.values())
            minimo, _, _ = _relajacion(d.n, [(r, 0.0) for r, _ in lista], 1.0, 0)
            viajes_min = max(viajes_min, math.ceil(minimo - 1e-6))
            valor, duales, dual_viajes = _relajacion(d.n, lista, fijo, viajes_min)
        else:
            fin_columnas = time.perf_counter() + 0.85 * (fin - time.perf_counter())
            valor, duales, dual_viajes = generar_columnas(d, columnas, fijo, viajes_min, fin_columnas)
        cota = valor - _TOL * (len(inicial) + 1)
    except LimiteBusqueda:
        pass

    def unir(*listas) -> list[Columna]:
        """Une columnas sin repetir grupo de pedidos; se queda con el orden más barato."""
        res: dict[frozenset, Columna] = {}
        for ruta, coste in (c for lista in listas for c in lista):
            clave = frozenset(ruta)
            if clave not in res or coste < res[clave][1]:
                res[clave] = (ruta, coste)
        return list(res.values())

    def mejorar(candidatas: list[Columna], tiempo: float) -> tuple[float, bool]:
        nonlocal mejor
        elegidas, cota_mip, exacta = _elegir(d.n, candidatas, fijo, viajes_min, mejor, tiempo)
        if objetivo(elegidas) < objetivo(mejor) - 1e-6:
            mejor = elegidas
        return cota_mip, exacta

    def queda() -> float:
        return fin - time.perf_counter()

    if cota is None:      # sin tiempo para la cota: la mejor combinación de los viajes generados
        mejorar(unir(columnas.values(), mejor), max(queda(), 1.0))
    else:
        def reducido(col: Columna) -> float:
            return col[1] + fijo - dual_viajes - float(duales[list(col[0])].sum())

        con_reducido = sorted(((reducido(c), c) for c in columnas.values()), key=lambda x: x[0])
        cota_base = cota
        coste_base = max(cota_base - fijo * viajes_min, 1.0)
        # Búsqueda muy corta: con una solución mejor hay que comprobar menos viajes después
        mejorar(unir([c for _, c in con_reducido[:3000]], mejor), min(3.0, 0.05 * segundos))

        # 2 y 3. Búsqueda entre los viajes de coste reducido < g, con g cada vez mayor
        for fraccion in (0.001, 0.0016, 0.0025, 0.004, 0.0065, 0.01, 0.016, 0.025, math.inf):
            if objetivo(mejor) <= cota + 0.01 or queda() <= 0:
                break
            hueco = objetivo(mejor) - cota_base + 0.01
            g = min(fraccion * coste_base, hueco)
            try:
                if todas:
                    if sum(rc < hueco for rc, _ in con_reducido) <= _MAX_CANDIDATAS // 2:
                        g = hueco            # caben todos: se puede demostrar el óptimo directamente
                    candidatas = [c for rc, c in con_reducido if rc < g]
                else:
                    nuevas, _ = generar_viajes(d, duales, fijo - dual_viajes, g, fin)
                    candidatas = [(r, c) for r, c, _ in nuevas]
            except LimiteBusqueda:
                break
            if len(candidatas) > _MAX_CANDIDATAS:
                break
            # Fuera de las candidatas, ninguna solución baja de cota_base + g
            candidatas = unir(candidatas, mejor)
            cota_cortes, candidatas = _reforzar(d.n, candidatas, fijo, viajes_min, objetivo(mejor),
                                                time.perf_counter() + 0.4 * queda())
            cota = max(cota, min(cota_cortes, cota_base + g))
            completas = len(candidatas) <= _MAX_ELEGIR
            ultima = g >= hueco
            tiempo = queda() if ultima or not completas else 0.4 * queda()
            cota_mip, _ = mejorar(unir(candidatas[:_MAX_ELEGIR], mejor), max(tiempo, 1.0))
            if completas:
                cota = max(cota, min(cota_mip, cota_base + g))
            if ultima:
                break

    if viajes_candidatos is not None:
        ordenadas = list(columnas.values()) if cota is None else [c for _, c in con_reducido]
        viajes_candidatos += [[indices[j - 1] for j in ruta] for ruta, _ in ordenadas[:_MAX_ELEGIR]]
    rutas = [[indices[j - 1] for j in ruta] for ruta, _ in mejor]
    # Coste real: con horarios o tráfico, las esperas y la hora punta lo suben sobre el de
    # la fórmula, que sigue siendo una cota inferior. Sin ellos, los dos coinciden.
    reales = [evaluar_viaje(r, esc, km) for r in rutas]
    viajes_ok = all(v.factible for v in reales)
    info["viajes_minimos"] = viajes_min + len(aparte)
    if cota is not None and viajes_ok:
        coste = sum(v.coste_total for v in reales)
        info["optimo"] = bool(coste + fijo * len(mejor) <= cota + 0.01)
        if len(mejor) == viajes_min or info["optimo"] or fijo == 0:
            cota_coste = coste if info["optimo"] else cota - fijo * viajes_min
            extra = sum(individuales[i].coste_total for (i,) in aparte)
            info["cota_coste"] = round(cota_coste + extra, 2)
            info["margen_pct"] = round(100 * max(coste - cota_coste, 0.0) / (coste + extra), 3)
    return rutas + aparte, info
