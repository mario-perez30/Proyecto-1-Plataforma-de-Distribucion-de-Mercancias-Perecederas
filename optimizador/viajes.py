"""Evaluación de un viaje: horarios, cumplimiento de plazos, km, costes y CO2.

La misma lógica de costes que la vista vw_EstimacionEnvioDirecto de la BD:
coste por km (combustible, peajes, mantenimiento, amortización), horas del
conductor, dietas y pernoctas.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .modelo import Escenario, Parada, Pedido, Viaje
from .tiempos import RelojConductor, reloj_minimo


def inicio_descarga(llegada: datetime, ped: Pedido, usar_horarios: bool = True) -> datetime:
    """Primera hora desde `llegada` a la que se puede descargar entera dentro del horario del destino."""
    if not usar_horarios or ped.apertura is None or ped.cierre is None:
        return llegada
    dia = llegada.date()
    for _ in range(3):
        apertura = datetime.combine(dia, ped.apertura)
        cierre = datetime.combine(dia, ped.cierre)
        inicio = max(llegada, apertura)
        if inicio + timedelta(hours=ped.descarga_h) <= cierre:
            return inicio
        dia += timedelta(days=1)
    return llegada                    # la descarga no cabe en el horario: no se espera


def evaluar_viaje(secuencia: list[int], esc: Escenario, km: list[list[float]],
                  salida: datetime | None = None) -> Viaje:
    """Simula un viaje que sale de Mataró, entrega los pedidos en el orden dado y vuelve.

    secuencia: índices de esc.pedidos (0..n-1) en orden de entrega.
    km:        matriz de km con el almacén en la posición 0 y el pedido i en la i+1.
    salida:    hora de salida tras la carga; por defecto, el momento en que todos
               los pedidos están listos más el tiempo de carga.
    """
    pedidos: list[Pedido] = [esc.pedidos[i] for i in secuencia]
    tipo, p = esc.tipo, esc.params
    if salida is None:
        salida = max(x.listo for x in pedidos) + timedelta(hours=p.carga_h)

    reloj = RelojConductor(salida - timedelta(hours=p.carga_h), p)
    reloj.trabajar(p.carga_h, "carga")

    paradas: list[Parada] = []
    km_total = 0.0
    nodo_ant = 0
    factible, motivo = True, ""
    unidades = sum(x.unidades for x in pedidos)
    if unidades > tipo.capacidad:
        factible, motivo = False, f"capacidad superada ({unidades} > {tipo.capacidad})"

    def horas(a: int, b: int) -> float:
        """Horas de conducción: por carretera real si hay datos; si no, a velocidad media constante."""
        return esc.horas[a][b] if esc.horas else km[a][b] / tipo.velocidad_kmh

    horas_libres = 0.0               # horas de conducción sin tráfico (para la duración mínima)
    for tramo, (i, ped) in enumerate(zip(secuencia, pedidos)):
        d = km[nodo_ant][i + 1]
        reloj.tramo = tramo
        reloj.conducir(horas(nodo_ant, i + 1), d)
        horas_libres += horas(nodo_ant, i + 1)
        reloj.esperar(inicio_descarga(reloj.t, ped, p.usar_horarios))
        llegada = reloj.t
        reloj.trabajar(ped.descarga_h, "descarga")
        paradas.append(Parada(pedido=ped, km_desde_anterior=d, llegada=llegada, salida=reloj.t))
        km_total += d
        nodo_ant = i + 1
        if llegada > ped.limite and factible:
            factible, motivo = False, f"pedido {ped.id} llega después de su límite"

    d = km[nodo_ant][0]
    reloj.tramo = len(pedidos)
    reloj.conducir(horas(nodo_ant, 0), d)
    horas_libres += horas(nodo_ant, 0)
    km_total += d

    pernoctas = reloj.descansos_diarios
    con_horario = p.usar_horarios and any(x.apertura is not None for x in pedidos)
    rigido = p.trafico_factor <= 1 and not con_horario
    return Viaje(
        paradas=paradas,
        salida=salida,
        regreso=reloj.t,
        km_total=km_total,
        horas_conduccion=reloj.horas_conduccion,
        horas_trabajo=reloj.horas_trabajo,
        pernoctas=pernoctas,
        unidades=unidades,
        litros=km_total * tipo.litros_km,
        kg_co2=km_total * tipo.kg_co2_km,
        coste_combustible=km_total * tipo.coste_combustible_km,
        coste_peajes=km_total * tipo.coste_peaje_km,
        coste_mantenimiento=km_total * tipo.coste_mantenimiento_km,
        coste_fijo=km_total * tipo.coste_fijo_km,
        coste_conductor=reloj.horas_trabajo * p.coste_conductor_h,
        coste_dietas=(pernoctas + 1) * p.dieta_dia + pernoctas * p.pernocta,
        factible=factible,
        motivo=motivo,
        eventos=reloj.eventos,
        duracion_minima_h=p.carga_h + reloj_minimo(horas_libres, p) + sum(x.descarga_h for x in pedidos),
        rigido=rigido,
        resimular=None if rigido else (lambda nueva: evaluar_viaje(secuencia, esc, km, nueva)),
    )


def desplazar_viaje(v: Viaje, nueva_salida: datetime) -> Viaje:
    """Mismo viaje saliendo a otra hora.

    Si es rígido, todas sus horas se desplazan por igual. Con horarios o tráfico
    se vuelve a calcular, porque las esperas y la hora punta cambian.
    """
    if not v.rigido and v.resimular is not None:
        return v.resimular(nueva_salida)
    delta = nueva_salida - v.salida
    paradas = [Parada(x.pedido, x.km_desde_anterior, x.llegada + delta, x.salida + delta) for x in v.paradas]
    fuera = [x.pedido.id for x in paradas if x.llegada > x.pedido.limite]
    eventos = [{**e, "inicio": e["inicio"] + delta, "fin": e["fin"] + delta} for e in v.eventos]
    return Viaje(**{**v.__dict__, "paradas": paradas, "salida": v.salida + delta, "regreso": v.regreso + delta,
                    "eventos": eventos,
                    "factible": v.factible and not fuera,
                    "motivo": v.motivo or (f"pedido {fuera[0]} llega después de su límite" if fuera else "")})


def coste_externalizado(esc: Escenario, km: list[list[float]]) -> float:
    """Coste de enviar cada pedido con el operador externo (fijo + km de ida + unidades)."""
    if esc.tarifa is None:
        return 0.0
    t = esc.tarifa
    return sum(t.fijo_envio + km[0][i + 1] * t.coste_km + ped.unidades * t.coste_unidad
               for i, ped in enumerate(esc.pedidos))
