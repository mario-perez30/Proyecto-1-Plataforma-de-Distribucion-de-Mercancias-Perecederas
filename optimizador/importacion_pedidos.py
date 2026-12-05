"""Revisión y alta en bloque de pedidos desde la plantilla de Excel."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pymysql import IntegrityError, MySQLError

from .pedidos import CANTIDAD_MAX, CANTIDAD_MIN, MAX_LINEAS, crear_pedido

FILA_CABECERA = 6
MAX_PEDIDOS = 1000
MAX_LINEAS_ARCHIVO = 60000
MAX_MB = 8
CABECERAS = {
    "Pedidos": ("Referencia", "IdCliente", "IdDestino", "FechaPedido", "Prioridad"),
    "Líneas": ("Referencia", "IdProducto", "Cantidad"),
}
PATRON_REFERENCIA = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


@dataclass(frozen=True)
class Incidencia:
    hoja: str
    fila: int
    campo: str
    mensaje: str


@dataclass
class PedidoImportado:
    fila: int
    referencia: str
    cliente: int
    destino: int
    fecha: datetime
    prioridad: int
    lineas: list[tuple[int, int, int]] = field(default_factory=list)

    @property
    def unidades(self) -> int:
        return sum(cantidad for _, _, cantidad in self.lineas)


def _referencia(valor) -> str:
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        valor = str(_entero(valor))
    if not isinstance(valor, str) or not PATRON_REFERENCIA.fullmatch(valor.strip()):
        raise ValueError("Escribe una referencia de hasta 64 letras, cifras, puntos, guiones o guiones bajos.")
    referencia = valor.strip().upper()
    if referencia == "EJEMPLO-001":
        raise ValueError("Sustituye la referencia de ejemplo en las dos hojas.")
    return referencia


def _entero(valor, minimo: int = 1, maximo: int = 2147483647) -> int:
    if isinstance(valor, str) and re.fullmatch(r"[0-9]{1,10}", valor.strip()):
        valor = int(valor)
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not minimo <= valor <= maximo or int(valor) != valor:
        raise ValueError(f"Escribe un número entero entre {minimo} y {maximo}.")
    return int(valor)


def _fecha(valor) -> datetime:
    if isinstance(valor, str):
        for formato in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"):
            try:
                valor = datetime.strptime(valor.strip(), formato)
                break
            except ValueError:
                continue
    if not isinstance(valor, datetime) or valor.tzinfo is not None or not 1000 <= valor.year <= 9998:
        raise ValueError("Introduce una fecha y hora de Excel o escribe DD/MM/AAAA HH:MM.")
    return valor


def filas_plantilla(hoja, campos, conversores, limite: int, errores: list[Incidencia]):
    encabezado = next(hoja.iter_rows(min_row=FILA_CABECERA, max_row=FILA_CABECERA, min_col=2,
                                    max_col=len(campos) + 1, values_only=True), ())
    if encabezado != campos:
        errores.append(Incidencia(hoja.title, FILA_CABECERA, "", "Conserva las columnas de la plantilla y su orden."))
        return
    if hoja.max_row is not None and hoja.max_row > FILA_CABECERA + limite:
        errores.append(Incidencia(hoja.title, FILA_CABECERA, "", f"La plantilla admite hasta {limite:,} filas de datos."))
        return
    for fila, celdas in enumerate(hoja.iter_rows(min_row=FILA_CABECERA + 1, min_col=2, max_col=len(campos) + 1),
                                 start=FILA_CABECERA + 1):
        if fila > FILA_CABECERA + limite:
            errores.append(Incidencia(hoja.title, fila, "", f"La plantilla admite hasta {limite:,} filas de datos."))
            return
        if all(c.value is None or c.value == "" for c in celdas):
            continue
        datos = []
        for campo, celda, convertir in zip(campos, celdas, conversores):
            try:
                if celda.data_type == "f":
                    raise ValueError("Escribe un valor en esta celda, sin fórmulas.")
                if celda.value is None or isinstance(celda.value, str) and not celda.value.strip():
                    raise ValueError("Completa este campo obligatorio.")
                datos.append(convertir(celda.value))
            except ValueError as error:
                errores.append(Incidencia(hoja.title, fila, campo, str(error)))
        if len(datos) == len(campos):
            yield fila, datos


def abrir_plantilla(contenido: bytes):
    with ZipFile(BytesIO(contenido)) as archivo:
        if len(contenido) > MAX_MB * 1024**2 or sum(p.file_size for p in archivo.infolist()) > 64 * 1024**2:
            raise ValueError(f"El archivo es demasiado grande. Divide el lote en archivos de hasta {MAX_MB} MB.")
    return load_workbook(BytesIO(contenido), read_only=True, keep_links=False)


ERRORES_ARCHIVO = (BadZipFile, DefusedXmlException, InvalidFileException, KeyError, OSError, ParseError)


def leer_plantilla(contenido: bytes) -> tuple[list[PedidoImportado], list[Incidencia]]:
    """Conserva los números de fila del Excel para indicar dónde corregir los datos."""
    errores: list[Incidencia] = []
    pedidos: dict[str, PedidoImportado] = {}
    try:
        libro = abrir_plantilla(contenido)
        try:
            faltan = CABECERAS.keys() - set(libro.sheetnames)
            if faltan:
                raise ValueError("Faltan estas hojas de la plantilla: " + ", ".join(sorted(faltan)))
            for fila, datos in filas_plantilla(
                libro["Pedidos"], CABECERAS["Pedidos"], (_referencia, _entero, _entero, _fecha, lambda n: _entero(n, 1, 5)),
                MAX_PEDIDOS, errores,
            ):
                referencia = datos[0]
                if referencia in pedidos:
                    errores.append(Incidencia("Pedidos", fila, "Referencia", f"{referencia} ya aparece en la fila {pedidos[referencia].fila}."))
                else:
                    pedidos[referencia] = PedidoImportado(fila, *datos)

            productos: dict[str, set[int]] = defaultdict(set)
            for fila, (referencia, producto, cantidad) in filas_plantilla(
                libro["Líneas"], CABECERAS["Líneas"], (_referencia, _entero, lambda n: _entero(n, CANTIDAD_MIN, CANTIDAD_MAX)),
                MAX_LINEAS_ARCHIVO, errores,
            ):
                if referencia not in pedidos:
                    errores.append(Incidencia("Líneas", fila, "Referencia", f"Revisa el pedido {referencia} en la hoja Pedidos."))
                elif producto in productos[referencia]:
                    errores.append(Incidencia("Líneas", fila, "IdProducto", "Producto repetido para este pedido. Suma las unidades en una línea."))
                else:
                    productos[referencia].add(producto)
                    pedidos[referencia].lineas.append((fila, producto, cantidad))
        finally:
            libro.close()
    except ERRORES_ARCHIVO:
        errores.append(Incidencia("Archivo", 0, "", "Abre el archivo en Excel y guárdalo de nuevo como .xlsx."))
    except ValueError as error:
        errores.append(Incidencia("Archivo", 0, "", str(error)))

    if not pedidos and not errores:
        errores.append(Incidencia("Pedidos", FILA_CABECERA + 1, "", "Añade al menos un pedido."))
    for pedido in pedidos.values():
        if not 1 <= len(pedido.lineas) <= MAX_LINEAS:
            errores.append(Incidencia("Pedidos", pedido.fila, "Referencia",
                                      f"Revisa la hoja Líneas. El pedido necesita entre 1 y {MAX_LINEAS} líneas válidas."))
    return list(pedidos.values()), errores


def validar_catalogo(conn, id_escenario: int, pedidos: list[PedidoImportado], capacidad: int) -> list[Incidencia]:
    """Comprueba los códigos, las referencias ya importadas y la capacidad del vehículo mayor."""
    if not pedidos:
        return []
    incidencias: list[Incidencia] = []
    with conn.cursor() as cur:
        validos = {}
        for tabla, columna, ids in (
            ("Clientes", "IdCliente", {p.cliente for p in pedidos}),
            ("Destinos", "IdDestino", {p.destino for p in pedidos}),
            ("Productos", "IdProducto", {producto for p in pedidos for _, producto, _ in p.lineas}),
        ):
            validos[columna] = set()
            if ids:
                marcas = ", ".join(["%s"] * len(ids))
                cur.execute(f"SELECT {columna} FROM {tabla} WHERE {columna} IN ({marcas})", tuple(ids))
                validos[columna] = {r[columna] for r in cur.fetchall()}
        referencias = tuple(p.referencia for p in pedidos)
        marcas = ", ".join(["%s"] * len(referencias))
        cur.execute(f"SELECT Referencia FROM ReferenciasImportacionPedido WHERE IdEscenario = %s AND Referencia IN ({marcas})",
                    (id_escenario, *referencias))
        registradas = {r["Referencia"] for r in cur.fetchall()}

    for pedido in pedidos:
        if pedido.referencia in registradas:
            incidencias.append(Incidencia("Pedidos", pedido.fila, "Referencia", "Esta referencia ya se importó en el escenario."))
        for columna, codigo in (("IdCliente", pedido.cliente), ("IdDestino", pedido.destino)):
            if codigo not in validos[columna]:
                incidencias.append(Incidencia("Pedidos", pedido.fila, columna, f"El código {codigo} no existe. Consulta el catálogo."))
        if pedido.unidades > capacidad:
            incidencias.append(Incidencia("Pedidos", pedido.fila, "Referencia",
                                          f"El pedido suma {pedido.unidades} unidades y la capacidad máxima por vehículo es {capacidad}."))
        for fila, producto, _ in pedido.lineas:
            if producto not in validos["IdProducto"]:
                incidencias.append(Incidencia("Líneas", fila, "IdProducto", f"El producto {producto} no existe. Consulta el catálogo."))
    return incidencias


def importar_pedidos(conn, id_escenario: int, pedidos: list[PedidoImportado]) -> dict[str, int]:
    """Confirma el lote en una transacción. La clave única protege contra reintentos y carreras."""
    resultados = {}
    try:
        for pedido in sorted(pedidos, key=lambda p: p.referencia):
            creado = crear_pedido(conn, pedido.cliente, pedido.destino, id_escenario,
                                  [(producto, cantidad) for _, producto, cantidad in pedido.lineas],
                                  fecha=pedido.fecha, prioridad=pedido.prioridad, commit=False)
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ReferenciasImportacionPedido (IdEscenario, Referencia, IdPedido) VALUES (%s, %s, %s)",
                            (id_escenario, pedido.referencia, creado["IdPedido"]))
            resultados[pedido.referencia] = creado["IdPedido"]
        conn.commit()
    except (ValueError, MySQLError) as error:
        conn.rollback()
        if isinstance(error, IntegrityError) and error.args[0] == 1062:
            raise ValueError(f"La referencia {pedido.referencia} ya está registrada. Revisa el archivo y vuelve a validarlo.") from error
        raise
    return resultados
