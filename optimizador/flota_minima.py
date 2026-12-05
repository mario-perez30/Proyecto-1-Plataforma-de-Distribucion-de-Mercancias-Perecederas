"""Flota mínima: elige los viajes y los reparte entre el menor número de camiones.

Objetivo, por orden: 1) menos camiones y 2) menor coste real. No usa la
penalización por viaje, porque hacer menos viajes no reduce siempre los camiones.

Cada viaje es un bloque de tiempo (carga + viaje) que puede empezar entre la
hora en que sus pedidos están listos y la última hora que cumple los plazos.

Pasos:
    1. columnas.py busca los viajes de menor coste, con su cota inferior.
    2. Se calcula una cota inferior de camiones válida para cualquier viaje.
    3. Se reparten los viajes entre un camión menos cada vez, con recocido
       simulado y, si no lo consigue, con CP-SAT.
    4. Si no lo consigue, cambia los viajes: elige los más baratos que dejan
       suficiente margen de tiempo y vuelve a intentar el reparto.
    5. Con los viajes y camiones elegidos (mismo coste), CP-SAT reparte las
       salidas para que los pedidos lleguen lo antes posible. Se pueden pedir
       camiones de más para entregar antes.

Cota inferior de camiones (cota_camiones). Si todos los pedidos están listos a
la vez, los viajes de un camión anteriores al último tienen que terminar antes
de la última hora de inicio del último. Sumando todos los camiones:

    Σ duración de los que no son últimos <= Σ última hora de inicio de los últimos

Si no se pueden generar todos los viajes, se usa una versión más sencilla:
tiempo mínimo de todos los viajes / hora máxima de regreso de un camión.

La cota solo exige los pedidos de la oleada mayor (los que están listos a la
misma hora). Para que quitar los demás nunca alargue un viaje, usa como tiempo
entre dos puntos el del camino más corto, que nunca supera el real.

La cota de coste es la de cualquier plan, use los camiones que use. El coste
encontrado no tiene por qué ser el mínimo con ese número de camiones.
"""

from __future__ import annotations

import math
import random
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
from ortools.linear_solver import pywraplp
from ortools.sat.python import cp_model

from .columnas import Datos, LimiteBusqueda, generar_columnas, resolver_columnas
from .flota import asignar_flota
from .modelo import Escenario, Parametros, Viaje
from .viajes import desplazar_viaje, evaluar_viaje

_EPS = 1e-9
_TOPE_GRUPOS = 3_000_000      # viajes parciales para generar todos los grupos de pedidos
_MAX_INTENTOS = 100           # combinaciones de viajes que se intentan repartir con cada número de camiones
_CON_SOLUCION = (cp_model.OPTIMAL, cp_model.FEASIBLE)

Bloque = tuple[int, int, int]                 # primer inicio, último inicio y duración, en minutos
Plan = tuple[list[Viaje], list[list[int]]]    # viajes con su salida y viajes de cada camión


def _tiempo_entrega(viaje: Viaje) -> float:
    """Segundos acumulados desde que cada pedido está listo hasta su entrega."""
    return sum((p.llegada - p.pedido.listo).total_seconds() for p in viaje.paradas)


def _objetivo_llegadas(plan: Plan) -> tuple[int, float, float]:
    return len(plan[1]), sum(map(_tiempo_entrega, plan[0])), sum(v.coste_total for v in plan[0])


def _bloque(v: Viaje, origen: datetime, carga_h: float, exacta: bool = True) -> Bloque:
    """Bloque de tiempo de un viaje, redondeado de forma prudente a minutos.

    La duración es la de salir lo antes posible. Con horarios o tráfico depende de
    la hora de salida: el reparto la vuelve a calcular (ver repartir) y _programar
    comprueba siempre los horarios exactos. Con exacta=False, la última hora de
    inicio es aproximada (más rápida, para elegir entre muchos viajes candidatos).
    """
    inicio = (v.salida - origen).total_seconds() / 60 - carga_h * 60
    primero = math.ceil(inicio - 1e-6)
    holgura = v.holgura_h if exacta or v.rigido else \
        min((p.pedido.limite - p.llegada).total_seconds() / 3600 for p in v.paradas)
    ultimo = math.floor(inicio + holgura * 60 + 1e-6)
    duracion = math.ceil((v.regreso - v.salida).total_seconds() / 60 + carga_h * 60 - 1e-6)
    return primero, max(primero, ultimo), duracion


def _programar(viajes: list[Viaje], camiones: list[list[int]], params: Parametros) -> Plan | None:
    """Pone a cada viaje su salida, lo antes posible y en el orden dado. None si alguno se retrasa demasiado."""
    resultado = list(viajes)
    carga = timedelta(hours=params.carga_h)
    for indices in camiones:
        libre: datetime | None = None
        for k in indices:
            v = viajes[k]
            salida = v.salida if libre is None else max(v.salida, libre + carga)
            if (salida - v.salida).total_seconds() / 3600 > max(v.holgura_h, 0.0) + 1e-6:
                return None
            if salida != v.salida:
                resultado[k] = desplazar_viaje(v, salida)
            libre = resultado[k].regreso
    if any(a.factible and not b.factible for a, b in zip(viajes, resultado)):
        return None
    return resultado, camiones


def _recocido(bloques: list[Bloque], num_camiones: int, segundos: float,
              vuelta: Callable[[int, int], int] | None = None) -> list[list[int]] | None:
    """Reparto por recocido simulado: los viajes de cada camión, en orden, o None si no lo encuentra.

    Mueve o intercambia viajes entre dos camiones para eliminar los retrasos.
    A veces acepta cambios peores, cada vez menos, para no quedarse atascado, y
    vuelve a empezar a aceptar más cuando acaba un ciclo.

    vuelta(i, t): minuto en que el viaje i vuelve si empieza en el minuto t. Por
    defecto t + duración; con horarios o tráfico depende de t.
    """
    rnd = random.Random(2026)
    regreso = [ultimo + duracion for _, ultimo, duracion in bloques]
    if vuelta is None:
        def vuelta(i: int, t: int) -> int:
            return t + bloques[i][2]

    def retraso(indices: list[int]) -> int:
        """Minutos de retraso sobre la última hora de inicio, en orden de última hora de regreso."""
        t = total = 0
        for i in sorted(indices, key=regreso.__getitem__):
            primero, ultimo, _ = bloques[i]
            t = max(t, primero)
            total += max(0, t - ultimo)
            t = vuelta(i, t)
        return total

    camiones: list[list[int]] = [[] for _ in range(num_camiones)]
    ocupado = [0] * num_camiones
    for i in sorted(range(len(bloques)), key=lambda i: -bloques[i][2]):
        c = min(range(num_camiones), key=ocupado.__getitem__)
        camiones[c].append(i)
        ocupado[c] += bloques[i][2]
    retrasos = [retraso(c) for c in camiones]
    total = sum(retrasos)

    inicio = time.perf_counter()
    ciclo = max(4.0, segundos / 3)
    temperatura = 400.0                       # minutos; baja hasta 3 en cada ciclo
    pasos = 0
    while total > 0 and num_camiones > 1:
        if pasos % 500 == 0:
            pasado = time.perf_counter() - inicio
            if pasado > segundos:
                return None
            temperatura = 400.0 * (3 / 400) ** ((pasado % ciclo) / ciclo)
        pasos += 1
        a, b = rnd.randrange(num_camiones), rnd.randrange(num_camiones)
        if a == b or not camiones[a] or (retrasos[a] == retrasos[b] == 0 and rnd.random() < 0.5):
            continue
        en_a, en_b = camiones[a][:], camiones[b][:]
        viaje = en_a.pop(rnd.randrange(len(en_a)))
        if en_b and rnd.random() < 0.8:       # intercambio; si no, solo se mueve el viaje
            j = rnd.randrange(len(en_b))
            en_a.append(en_b[j])
            en_b[j] = viaje
        else:
            en_b.append(viaje)
        nuevo_a, nuevo_b = retraso(en_a), retraso(en_b)
        cambio = nuevo_a + nuevo_b - retrasos[a] - retrasos[b]
        if cambio <= 0 or rnd.random() < math.exp(-cambio / temperatura):
            camiones[a], camiones[b] = en_a, en_b
            retrasos[a], retrasos[b] = nuevo_a, nuevo_b
            total += cambio
    if total > 0:
        return None
    return [sorted(c, key=regreso.__getitem__) for c in camiones if c]


def repartir(viajes: list[Viaje], params: Parametros, num_camiones: int, segundos: float) -> tuple[Plan | None, bool]:
    """Reparte los viajes entre num_camiones: (plan o None, si se ha demostrado que es imposible).

    Primero prueba el recocido simulado, que suele encontrar el reparto en pocos
    segundos. Si no lo consigue, usa CP-SAT, que también puede demostrar que es
    imposible con estos viajes.

    Si todos los viajes pueden empezar a la vez, en cada camión basta ordenarlos
    por su última hora de regreso (regla de Jackson). Si no, se fija la hora de
    inicio de cada uno y se evita que coincidan. Como las horas se redondean a
    minutos, "imposible" vale con esa precisión; no se usa para la cota.
    """
    if num_camiones < 1 or not viajes:
        return None, False
    origen = min(v.salida for v in viajes)
    bloques = [_bloque(v, origen, params.carga_h) for v in viajes]
    limite = time.perf_counter() + segundos
    carga = timedelta(hours=params.carga_h)
    memoria: dict[tuple[int, int], int] = {}

    def vuelta(i: int, t: int) -> int:
        """Minuto de vuelta del viaje i si empieza (carga incluida) en el minuto t; redondeado hacia arriba."""
        v = viajes[i]
        if v.rigido:
            return t + bloques[i][2]
        if (i, t) not in memoria:
            regreso = v.regreso_si_sale(origen + timedelta(minutes=t) + carga)
            memoria[(i, t)] = math.ceil((regreso - origen).total_seconds() / 60 - 1e-6)
        return memoria[(i, t)]

    camiones = _recocido(bloques, num_camiones, 0.5 * segundos, vuelta)
    plan = _programar(viajes, camiones, params) if camiones else None
    if plan:
        return plan, False

    n = len(bloques)
    regreso = [ultimo + duracion for _, ultimo, duracion in bloques]
    orden = sorted(range(n), key=lambda i: regreso[i])
    primeros = sorted({b[0] for b in bloques})

    modelo = cp_model.CpModel()
    lleva = [[modelo.NewBoolVar("") for _ in range(num_camiones)] for _ in range(n)]
    for i in range(n):
        modelo.AddExactlyOne(lleva[i])
    for c in range(num_camiones):
        for primero in primeros:
            # Los viajes que no pueden empezar antes de `primero` caben antes de cada última hora de regreso
            anteriores = []
            for i in orden:
                if bloques[i][0] >= primero:
                    anteriores.append(bloques[i][2] * lleva[i][c])
                    modelo.Add(primero + sum(anteriores) <= regreso[i]).OnlyEnforceIf(lleva[i][c])
    inicio = None
    if len(primeros) > 1:
        inicio = [modelo.NewIntVar(primero, ultimo, "") for primero, ultimo, _ in bloques]
        for c in range(num_camiones):
            modelo.AddNoOverlap([modelo.NewOptionalFixedSizeIntervalVar(inicio[i], bloques[i][2], lleva[i][c], "")
                                 for i in range(n)])
    # Los camiones son iguales: los viajes más largos se fijan en los primeros para no repetir soluciones
    largos = sorted(range(n), key=lambda i: -bloques[i][2])
    for a in range(min(num_camiones, n)):
        for c in range(a + 1, num_camiones):
            modelo.Add(lleva[largos[a]][c] == 0)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(limite - time.perf_counter(), 0.1)
    solver.parameters.num_workers = 8
    estado = solver.Solve(modelo)
    if estado not in _CON_SOLUCION:
        return None, estado == cp_model.INFEASIBLE
    clave = regreso if inicio is None else [solver.Value(x) for x in inicio]
    camiones = [sorted((i for i in range(n) if solver.Value(lleva[i][c])), key=lambda i: clave[i])
                for c in range(num_camiones)]
    return _programar(viajes, [c for c in camiones if c], params), False


def _elegir_viajes(columnas: dict[tuple[int, ...], Viaje], bloques: dict[tuple[int, ...], Bloque],
                   pedidos: list[int], ola: int, num_camiones: int, segundos: float, actual: set[frozenset],
                   margen: int | None = None,
                   descartadas: tuple[list[tuple[int, ...]], ...] = (),
                   coste_max_centimos: int | None = None, priorizar_llegadas: bool = False,
                   ) -> tuple[tuple[list[tuple[int, ...]], int] | None, float]:
    """Elige viajes que cubren todos los pedidos y dejan margen de tiempo.

    Devuelve ((rutas, margen en minutos) o None si no encuentra ninguna, techo).
    Con margen = None, maximiza el margen, y el techo es el mayor margen posible
    según CP-SAT (-inf si no hay ninguna combinación; inf si no se sabe). Si se
    da un margen, busca el menor coste con ese margen, y el techo no se calcula
    (inf). No devuelve las combinaciones `descartadas`, que no se han podido
    repartir.

    El margen es lo que sobra en la desigualdad de la cota (ver arriba), contando
    solo los viajes que pueden empezar en la oleada mayor (`ola`).
    """
    modelo = cp_model.CpModel()
    usa = {r: modelo.NewBoolVar("") for r in columnas}
    cubren: dict[int, list] = {i: [] for i in pedidos}
    for r, x in usa.items():
        modelo.AddHint(x, frozenset(r) in actual)
        for i in r:
            cubren[i].append(x)
    for i in pedidos:
        if not cubren[i]:
            return None, -math.inf
        modelo.AddExactlyOne(cubren[i])
    ultimo = {r: modelo.NewBoolVar("") for r in columnas if bloques[r][0] == ola}
    if not ultimo:
        return None, -math.inf
    for r, y in ultimo.items():
        modelo.AddImplication(y, usa[r])
    modelo.Add(sum(ultimo.values()) <= num_camiones)
    for rutas in descartadas:
        modelo.Add(sum(usa[r] for r in rutas) <= len(rutas) - 1)
    coste = sum(round(v.coste_total * 100) * usa[r] for r, v in columnas.items())
    if coste_max_centimos is not None:
        modelo.Add(coste <= coste_max_centimos)
    sobra = sum((bloques[r][1] - ola + bloques[r][2]) * y - bloques[r][2] * usa[r] for r, y in ultimo.items())
    if margen is None:
        modelo.Maximize(sobra)
    else:
        modelo.Add(sobra >= margen)
        if priorizar_llegadas:
            modelo.Minimize(sum(round(_tiempo_entrega(v)) * usa[r] for r, v in columnas.items()))
        else:
            modelo.Minimize(coste)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(segundos, 0.1)
    solver.parameters.num_workers = 8
    estado = solver.Solve(modelo)
    if estado == cp_model.INFEASIBLE:
        return None, -math.inf
    techo = solver.BestObjectiveBound() if margen is None and estado != cp_model.UNKNOWN else math.inf
    if estado not in _CON_SOLUCION:
        return None, techo
    rutas = [r for r, x in usa.items() if solver.Value(x)]
    total = sum((bloques[r][1] - ola + bloques[r][2]) * solver.Value(y) for r, y in ultimo.items())
    return (rutas, total - sum(bloques[r][2] for r in rutas if r in ultimo)), techo


def _grupos(d: Datos, fin: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Todos los grupos de pedidos que caben y llegan a tiempo en algún orden.

    Devuelve los nodos de cada grupo (rellenos con 0), su menor duración y su
    última hora de inicio. Los dos valores pueden ser de órdenes distintos: así
    la cota sigue siendo válida.
    """
    nodo = np.arange(1, d.n + 1)
    rutas = nodo[:, None]
    horas, descarga, carga = d.horas[0, nodo], d.descarga[nodo], d.unidades[nodo]
    salida, tope = d.salida[nodo], d.limite[nodo] - d.reloj(d.horas[0, nodo])
    m = (salida <= tope + _EPS) & (carga <= d.capacidad)
    rutas, nodo, horas, descarga, carga, salida, tope = (
        x[m] for x in (rutas, nodo, horas, descarga, carga, salida, tope))
    partes = []
    while len(rutas):
        duracion = d.reloj(horas + d.horas[nodo, 0]) + descarga + d.p.carga_h
        grupo = np.sort(rutas, axis=1)
        orden = np.lexsort(tuple(grupo.T))
        g = grupo[orden]
        primero = np.ones(len(orden), bool)
        primero[1:] = (g[1:] != g[:-1]).any(axis=1)
        ini = np.nonzero(primero)[0]
        partes.append((g[ini], np.minimum.reduceat(duracion[orden], ini),
                       np.maximum.reduceat(tope[orden], ini) - d.p.carga_h))

        nuevos, total = [], 0
        for k in range(0, len(rutas), 4000):
            if time.perf_counter() > fin:
                raise LimiteBusqueda
            s = slice(k, k + 4000)
            posible = carga[s][:, None] + d.unidades[None, 1:] <= d.capacidad
            filas = np.repeat(np.arange(len(posible)), rutas.shape[1])
            posible[filas, rutas[s].ravel() - 1] = False
            padre, j = np.nonzero(posible)
            padre, j = padre + k, j + 1
            horas_n = horas[padre] + d.horas[nodo[padre], j]
            tope_n = np.minimum(tope[padre], d.limite[j] - d.reloj(horas_n) - descarga[padre])
            salida_n = np.maximum(salida[padre], d.salida[j])
            m = salida_n <= tope_n + _EPS
            nuevos.append((padre[m], j[m], horas_n[m], salida_n[m], tope_n[m]))
            total += int(m.sum())
            if total > _TOPE_GRUPOS:
                raise LimiteBusqueda
        padre, nodo, horas, salida, tope = (np.concatenate(x) for x in zip(*nuevos))
        rutas = np.column_stack([rutas[padre], nodo])
        descarga, carga = descarga[padre] + d.descarga[nodo], carga[padre] + d.unidades[nodo]

    ancho = partes[-1][0].shape[1]
    nodos = np.vstack([np.pad(g, ((0, 0), (0, ancho - g.shape[1]))) for g, _, _ in partes])
    return nodos, np.concatenate([p for _, p, _ in partes]), np.concatenate([u for _, _, u in partes])


def _cota_con_grupos(d: Datos, fin: float) -> int:
    """Mínimo de camiones según la desigualdad de la cabecera (relajación lineal)."""
    nodos, duracion, ultimo_inicio = _grupos(d, fin)
    lp = pywraplp.Solver.CreateSolver("GLOP")
    inf = lp.infinity()
    pedidos = [lp.Constraint(1, 1) for _ in range(d.n)]
    tiempo = lp.Constraint(-inf, 0)
    camiones = lp.Objective()
    camiones.SetMinimization()
    for grupo, dur, ult in zip(nodos.tolist(), duracion.tolist(), ultimo_inicio.tolist()):
        normal, final = lp.NumVar(0, inf, ""), lp.NumVar(0, inf, "")
        for j in grupo:
            if j:
                pedidos[j - 1].SetCoefficient(normal, 1)
                pedidos[j - 1].SetCoefficient(final, 1)
        tiempo.SetCoefficient(normal, dur)
        tiempo.SetCoefficient(final, -ult)
        camiones.SetCoefficient(final, 1)
    lp.SetTimeLimit(max(1, int((fin - time.perf_counter()) * 1000)))
    if lp.Solve() != pywraplp.Solver.OPTIMAL:
        raise LimiteBusqueda
    return max(1, math.ceil(camiones.Value() - 1e-3))


def _cota_con_duraciones(d: Datos, fin: float) -> int:
    """Tiempo mínimo de todos los viajes / hora máxima de regreso de un camión."""
    p = d.p
    vuelta = d.horas[1:, 0]
    regreso = (d.limite[1:] + d.descarga[1:] + vuelta
               + np.ceil(vuelta / p.conduccion_max_diaria_h) * p.descanso_diario_h
               + np.ceil(vuelta / p.conduccion_continua_max_h) * p.pausa_h)
    columnas = {}
    for j in range(1, d.n + 1):
        dur = d.coste(0.0, d.horas[0, j] + d.horas[j, 0], d.descarga[j])
        columnas[frozenset((j,))] = ((j,), float(dur))
    total, _, _ = generar_columnas(d, columnas, 0.0, 0, fin)
    # Margen para la tolerancia de la generación de columnas (hay como mucho un viaje por pedido)
    return max(1, math.ceil((total - 1e-3 * d.n) / float(regreso.max()) - 1e-6))


def cota_camiones(esc: Escenario, km: list[list[float]], segundos: float) -> int | None:
    """Cota inferior de camiones, o None si no da tiempo. Ningún plan a tiempo puede usar menos.

    No tiene en cuenta los pedidos que no pueden llegar a tiempo ni yendo solos.
    """
    fin = time.perf_counter() + segundos
    servibles = [i for i in range(len(esc.pedidos)) if evaluar_viaje([i], esc, km).factible]
    if not servibles:
        return None
    ola = Counter(esc.pedidos[i].listo for i in servibles).most_common(1)[0][0]
    indices = [i for i in servibles if esc.pedidos[i].listo == ola]

    # Tiempos del camino más corto entre todos los puntos (Floyd-Warshall)
    horas = np.array(esc.horas if esc.horas else km, dtype=float)
    if not esc.horas:
        horas = horas / esc.tipo.velocidad_kmh
    np.fill_diagonal(horas, 0.0)
    for k in range(len(horas)):
        horas = np.minimum(horas, horas[:, k, None] + horas[None, k, :])
    nodos = [0] + [i + 1 for i in indices]
    horas = horas[np.ix_(nodos, nodos)]

    # Con estos costes, el "coste" de un viaje es su duración en horas, con la carga
    tipo = replace(esc.tipo, coste_combustible_km=0.0, coste_peaje_km=0.0, coste_mantenimiento_km=0.0,
                   coste_fijo_km=0.0)
    params = replace(esc.params, coste_conductor_h=1.0, dieta_dia=0.0, pernocta=esc.params.descanso_diario_h)
    relajado = replace(esc, pedidos=[esc.pedidos[i] for i in indices], tipo=tipo, params=params,
                       carretera=None, horas=horas.tolist())
    d = Datos(relajado, relajado.horas, list(range(len(indices))))
    for calcular in (_cota_con_grupos, _cota_con_duraciones):
        try:
            return calcular(d, fin)
        except LimiteBusqueda:
            continue
    return None


def _con_otros_viajes(esc: Escenario, km: list[list[float]], candidatos: list[list[int]], viajes: list[Viaje],
                      num_camiones: int, fin: float, *, coste_max_centimos: int | None = None,
                      priorizar_llegadas: bool = False) -> tuple[list[Viaje], Plan] | None:
    """Intenta usar num_camiones cambiando los viajes: (viajes sin desplazar, plan) o None."""

    def queda() -> float:
        return fin - time.perf_counter()

    posicion = {p.id: i for i, p in enumerate(esc.pedidos)}
    origen = min(v.salida for v in viajes)
    fijos = [v for v in viajes if not v.factible]
    actuales = [tuple(posicion[i] for i in v.ids_pedidos) for v in viajes if v.factible]
    pedidos = [i for r in actuales for i in r]
    columnas = {}
    for r in dict.fromkeys(actuales + [tuple(c) for c in candidatos]):
        v = evaluar_viaje(list(r), esc, km)
        if v.factible:
            columnas[r] = v
    bloques = {r: _bloque(v, origen, esc.params.carga_h, exacta=False) for r, v in columnas.items()}
    ola = Counter(bloques[(i,)][0] if (i,) in bloques else
                  _bloque(evaluar_viaje([i], esc, km), origen, esc.params.carga_h, exacta=False)[0]
                  for i in pedidos).most_common(1)[0][0]
    actual = {frozenset(r) for r in actuales}

    descartadas: list[list[tuple[int, ...]]] = [actuales]      # ya se ha intentado repartir

    def elegir(segundos: float, margen: int | None = None):
        return _elegir_viajes(columnas, bloques, pedidos, ola, num_camiones, segundos, actual, margen,
                              tuple(descartadas), coste_max_centimos, priorizar_llegadas)

    # Primero, el mayor margen posible. Solo se abandona si está demostrado que es negativo:
    # un margen negativo encontrado en poco tiempo no significa que no haya otro mejor.
    tiempo = min(15.0, 0.15 * queda())
    while True:
        maximo, techo = elegir(tiempo)
        if techo < 0:
            return None
        if maximo is not None and maximo[1] >= 0:
            break
        if queda() <= 1:
            return None
        tiempo = min(2 * tiempo, 0.5 * queda())
    # Mucho margen facilita el reparto; poco margen permite viajes más baratos. Cada
    # combinación que no se puede repartir se descarta y se prueba otra.
    fracciones = [0.9, 0.5, 0.0]
    while queda() > 0.5 and len(descartadas) <= _MAX_INTENTOS:
        eleccion, _ = elegir(min(20.0, 0.25 * queda()), int(fracciones[0] * maximo[1]))
        if eleccion is None and maximo[0] not in descartadas:
            eleccion = maximo            # no ha dado tiempo a encontrar otra: se prueba la de mayor margen
        if eleccion is None:             # ya no hay (o no da tiempo a encontrar) más combinaciones con ese margen
            fracciones.pop(0)
            if not fracciones:
                return None
            continue
        nuevos = [columnas[r] for r in eleccion[0]] + fijos
        plan, _ = repartir(nuevos, esc.params, num_camiones, min(30.0, 0.4 * queda()))
        if plan:
            return nuevos, plan
        descartadas.append(eleccion[0])
    return None


def _espera(viajes: list[Viaje], plan: Plan) -> float:
    """Espera media de los pedidos, en horas: desde que su viaje podría salir hasta que sale."""
    total = sum(len(v.paradas) * (p.salida - v.salida).total_seconds() / 3600 for v, p in zip(viajes, plan[0]))
    return total / max(1, sum(len(v.paradas) for v in viajes))


def _cota_espera(viajes: list[Viaje], carga_h: float, num_camiones: int) -> float:
    """Cota inferior de la espera media (horas) con num_camiones, sin tener en cuenta los plazos.

    Cota de Eastman, Even e Itai (1964) con los viajes que pueden salir a la vez
    (los de la oleada mayor). Quitar viajes nunca reduce la espera de los demás.
    Usa las duraciones mínimas exactas: con las redondeadas de CP-SAT no sería
    válida. Con horarios o tráfico, la duración depende de la hora de salida; la
    mínima (sin tráfico ni esperas) nunca la supera, así que la cota sigue valiendo.
    """
    pedidos = [len(v.paradas) for v in viajes]
    ola = Counter(v.salida for v in viajes).most_common(1)[0][0]
    grupo = [(v.duracion_minima_h if v.duracion_minima_h > 0 else
              (v.regreso - v.salida).total_seconds() / 3600 + carga_h, w)
             for v, w in zip(viajes, pedidos) if v.salida == ola]
    t = una_maquina = 0
    for duracion, w in sorted(grupo, key=lambda x: x[0] / x[1]):      # orden de Smith: óptimo en un camión
        t += duracion
        una_maquina += w * t
    suma = sum(w * duracion for duracion, w in grupo)
    finales = una_maquina / num_camiones + (num_camiones - 1) / (2 * num_camiones) * suma
    return max(0.0, finales - suma) / sum(pedidos)


def adelantar(viajes: list[Viaje], plan: Plan, params: Parametros, num_camiones: int,
              segundos: float) -> tuple[Plan, float | None]:
    """Reparte los mismos viajes entre num_camiones para que los pedidos esperen lo menos posible.

    Minimiza Σ pedidos del viaje × (salida - primera salida posible). El coste no
    cambia, porque solo depende de los viajes. Parte del plan dado, así que el
    resultado nunca es peor. Devuelve el plan y una cota inferior de la espera
    media en horas (None si no se calcula). Los minutos se redondean de forma
    prudente y después se vuelven a calcular los horarios exactos.
    """
    if not viajes or num_camiones < len(plan[1]):
        return plan, None
    origen = min(v.salida for v in viajes)
    bloques = [_bloque(v, origen, params.carga_h) for v in viajes]
    pedidos = [len(v.paradas) for v in viajes]
    cota = _cota_espera(viajes, params.carga_h, num_camiones)

    modelo = cp_model.CpModel()
    lleva = [[modelo.NewBoolVar("") for _ in range(num_camiones)] for _ in viajes]
    inicio = [modelo.NewIntVar(primero, ultimo, "") for primero, ultimo, _ in bloques]
    for i in range(len(viajes)):
        modelo.AddExactlyOne(lleva[i])
    for c in range(num_camiones):
        modelo.AddNoOverlap([modelo.NewOptionalFixedSizeIntervalVar(inicio[i], bloques[i][2], lleva[i][c], "")
                             for i in range(len(viajes))])
    for c, indices in enumerate(plan[1]):        # solución de partida: el plan actual
        for k in indices:
            for otro in range(num_camiones):
                modelo.AddHint(lleva[k][otro], otro == c)
            salida = (plan[0][k].salida - origen).total_seconds() / 60 - params.carga_h * 60
            modelo.AddHint(inicio[k], min(max(round(salida), bloques[k][0]), bloques[k][1]))
    modelo.Minimize(sum(w * (s - b[0]) for w, s, b in zip(pedidos, inicio, bloques)))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(segundos, 0.1)
    solver.parameters.num_workers = 8
    estado = solver.Solve(modelo)
    if estado not in _CON_SOLUCION:
        return plan, cota
    # La cota de CP-SAT no se usa: es de un problema con horas redondeadas, algo más difícil que el real
    camiones = [sorted((i for i in range(len(viajes)) if solver.Value(lleva[i][c])),
                       key=lambda i: solver.Value(inicio[i])) for c in range(num_camiones)]
    nuevo = _programar(viajes, [c for c in camiones if c], params)
    if nuevo is None or _espera(viajes, nuevo) > _espera(viajes, plan) + 1e-9:
        return plan, cota
    return nuevo, cota


def resolver_flota(esc: Escenario, km: list[list[float]], segundos: float = 120,
                   camiones_extra: int = 0, *, refinar_coste: bool = False,
                   refinar_llegadas: bool = False) -> tuple[list[Viaje], list[list[int]], dict]:
    """Devuelve los viajes con su salida, los viajes de cada camión y la información de la búsqueda.

    Información: camiones_minimos (cota inferior o None), flota_optima (si el
    número de camiones está demostrado), cota_coste (ningún plan cuesta menos,
    use los camiones que use), margen_pct (cuánto podría bajar el coste como
    mucho; None si no se conoce), camiones_extra, espera_media_h (horas que
    esperan de media los pedidos desde que su viaje podría salir),
    espera_sin_adelantar_h (la misma espera antes del último paso, con la flota
    mínima) y espera_minima_h (cota de esa espera con estos viajes y camiones, o None).
    El tiempo es orientativo.

    Con camiones_extra > 0, después de buscar la flota mínima se usan esos
    camiones de más para que los pedidos lleguen antes.
    Con refinar_coste se reserva tiempo para buscar viajes más baratos dentro de la flota encontrada.
    Con refinar_llegadas se prueban viajes que acorten el tiempo hasta la entrega con esa flota.
    """
    fin = time.perf_counter() + segundos
    # Para adelantar las entregas al final. Es poco tiempo: lo primero son los camiones, y
    # CP-SAT parte del reparto ya encontrado
    reserva = min(10.0, 0.1 * segundos)
    reserva_refinar = 0.2 * segundos if refinar_coste or refinar_llegadas else 0.0

    def queda() -> float:
        return fin - reserva - reserva_refinar - time.perf_counter()

    candidatos: list[list[int]] = []
    rutas, info_coste = resolver_columnas(esc, km, segundos=0.4 * segundos, coste_fijo_viaje=0.0,
                                          viajes_candidatos=candidatos)
    viajes = []
    for r in rutas:
        # columnas.py elige con los tiempos sin esperas ni tráfico: si así un viaje ya no llega
        # a tiempo, se divide en viajes de un pedido
        v = evaluar_viaje(r, esc, km)
        viajes += [v] if v.factible or len(r) == 1 else [evaluar_viaje([i], esc, km) for i in r]
    plan: Plan = asignar_flota(viajes, esc.params)
    cota = cota_camiones(esc, km, 0.6 * queda()) if viajes else None

    while len(plan[1]) > (cota or 1) and queda() > 1:
        objetivo = len(plan[1]) - 1
        nuevo, _ = repartir(viajes, esc.params, objetivo, min(15.0, 0.25 * queda()))
        if nuevo is None:
            cambio = _con_otros_viajes(esc, km, candidatos, viajes, objetivo, fin - reserva - reserva_refinar)
            if cambio is None:
                break
            viajes, nuevo = cambio
        plan = nuevo

    cota_coste = info_coste["cota_coste"]
    coste_actual = sum(v.coste_total for v in plan[0])
    if (refinar_coste and plan[1] and all(v.factible for v in plan[0])
            and (cota_coste is None or coste_actual - cota_coste > 0.02) and fin - reserva - time.perf_counter() > 0.5):
        techo_coste = sum(round(v.coste_total * 100) for v in plan[0]) - 1
        alternativa = _con_otros_viajes(esc, km, candidatos, viajes, len(plan[1]), fin - reserva,
                                       coste_max_centimos=techo_coste)
        if alternativa is not None:
            otros_viajes, otro_plan = alternativa
            actual = (len(plan[1]), round(coste_actual, 2))
            nuevo = (len(otro_plan[1]), round(sum(v.coste_total for v in otro_plan[0]), 2))
            if nuevo < actual:
                viajes, plan = otros_viajes, otro_plan

    if refinar_llegadas and plan[1] and all(v.factible for v in plan[0]) and fin - reserva - time.perf_counter() > 0.5:
        alternativa = _con_otros_viajes(esc, km, candidatos, viajes, len(plan[1]), fin - reserva, priorizar_llegadas=True)
        if alternativa is not None:
            otros_viajes, otro_plan = alternativa
            if _objetivo_llegadas(otro_plan) < _objetivo_llegadas(plan):
                viajes, plan = otros_viajes, otro_plan

    # Último paso: con los mismos viajes (mismo coste), que los pedidos lleguen lo antes posible
    flota = len(plan[1])
    espera_inicial = _espera(viajes, plan)
    plan, espera_minima = adelantar(viajes, plan, esc.params, flota + max(0, camiones_extra),
                                    max(0.5, fin - time.perf_counter()))

    coste = sum(v.coste_total for v in plan[0])
    margen: float | None = None
    if cota_coste is not None:       # 0 solo si coincide al céntimo; si no, se redondea hacia arriba
        diferencia = coste - cota_coste
        margen = 0.0 if diferencia <= 0.02 else math.ceil(1e5 * diferencia / coste) / 1000
    info = {
        "camiones_minimos": cota,
        "flota_optima": cota is not None and flota <= cota and all(v.factible for v in plan[0]),
        "cota_coste": cota_coste,
        "margen_pct": margen,
        "camiones_extra": len(plan[1]) - flota,
        "espera_media_h": round(_espera(viajes, plan), 2),
        "espera_sin_adelantar_h": round(espera_inicial, 2),     # antes del último paso

        # Hacia abajo: es una cota inferior
        "espera_minima_h": None if espera_minima is None else math.floor(100 * espera_minima) / 100,
    }
    return plan[0], plan[1], info
