"""Plantilla y altas transaccionales de los catálogos de RoutePulse."""

from contextlib import closing
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pymysql import IntegrityError

from .importacion_pedidos import ERRORES_ARCHIVO, FILA_CABECERA, Incidencia, _entero, abrir_plantilla, filas_plantilla

PAISES = {"ES": "España", "PT": "Portugal", "AD": "Andorra"}
REGIMENES = {"AMBIENTE": 1, "REFRIGERADO": 2, "CONGELADO": 3}
CABECERAS = {
    "Clientes": ("IdCliente", "Nombre"),
    "Destinos": ("IdDestino", "Dirección", "Ciudad", "País", "Latitud", "Longitud"),
    "Productos": ("IdProducto", "Nombre", "PrecioVenta", "DíasFabricación", "DíasCaducidad", "Temperatura"),
}
EJEMPLOS = {
    "Clientes": (101, "Cliente ejemplo"),
    "Destinos": (301, "Carrer de la Riera 1", "Mataró", "ES", 41.5394, 2.4449),
    "Productos": (501, "Producto ejemplo", 2.50, 1, 15, "REFRIGERADO"),
}
MAX_FILAS = 5000


def plantilla_catalogos() -> BytesIO:
    libro = Workbook()
    guia = libro.active
    guia.title = "Instrucciones"
    guia.column_dimensions["A"].width = 110
    for texto in (
        "Catálogos de RoutePulse",
        "Completa las hojas que necesites. Puedes dejar las demás vacías.",
        "Usa códigos enteros positivos. Escribe esos mismos códigos en la plantilla de pedidos.",
        "Los códigos existentes no se sobrescriben. Usa la pestaña Datos para buscarlos.",
        "Países: ES, PT y AD. Coordenadas en grados decimales. Precio unitario en euros.",
        "Temperatura: AMBIENTE, REFRIGERADO o CONGELADO.",
    ):
        guia.append([texto])
    for nombre, campos in CABECERAS.items():
        hoja = libro.create_sheet(nombre)
        hoja["B2"] = nombre
        hoja["B3"] = "Ejemplo (no se importa): " + " / ".join(map(str, EJEMPLOS[nombre]))
        hoja["B4"] = "Empieza a escribir en la fila 7. Conserva los encabezados."
        for columna, campo in enumerate(campos, start=2):
            celda = hoja.cell(FILA_CABECERA, columna, campo)
            celda.fill = PatternFill("solid", fgColor="22354D")
            celda.font = Font(color="FFFFFF", bold=True)
            hoja.column_dimensions[get_column_letter(columna)].width = 24
        hoja.freeze_panes = "B7"
    salida = BytesIO()
    libro.save(salida)
    salida.seek(0)
    return salida


def texto(valor, limite):
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= limite:
        raise ValueError(f"Escribe un texto de hasta {limite} caracteres.")
    return valor.strip()


def decimal(valor, limite, decimales, minimo=0):
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation as error:
        raise ValueError("Escribe un número decimal.") from error
    if not numero.is_finite() or not minimo <= numero <= limite:
        raise ValueError(f"Escribe un valor entre {minimo} y {limite}.")
    return numero.quantize(Decimal(1).scaleb(-decimales))


def opcion(valor, opciones):
    codigo = str(valor).strip().upper()
    if codigo not in opciones:
        raise ValueError("Usa uno de estos valores: " + ", ".join(opciones))
    return codigo


CONVERSORES = {
    "Clientes": (_entero, lambda v: texto(v, 150)),
    "Destinos": (_entero, lambda v: texto(v, 200), lambda v: texto(v, 100), lambda v: opcion(v, PAISES),
                 lambda v: decimal(v, 90, 7, -90), lambda v: decimal(v, 180, 7, -180)),
    "Productos": (_entero, lambda v: texto(v, 150), lambda v: decimal(v, Decimal("99999999.99"), 2),
                  lambda v: _entero(v, 0, 3650), lambda v: _entero(v, 1, 3650), lambda v: opcion(v, REGIMENES)),
}


def leer_catalogos(contenido):
    filas = {hoja: {} for hoja in CABECERAS}
    errores = []
    try:
        with closing(abrir_plantilla(contenido)) as libro:
            for hoja, campos in CABECERAS.items():
                if hoja not in libro:
                    raise ValueError(f"Falta la hoja {hoja}. Usa la plantilla de catálogos.")
                for fila, datos in filas_plantilla(libro[hoja], campos, CONVERSORES[hoja], MAX_FILAS, errores):
                    codigo = datos[0]
                    if codigo in filas[hoja]:
                        errores.append(Incidencia(hoja, fila, campos[0], f"El código {codigo} aparece más de una vez."))
                    else:
                        filas[hoja][codigo] = (fila, datos)
    except ERRORES_ARCHIVO:
        errores.append(Incidencia("Archivo", 0, "", "Abre el archivo en Excel y guárdalo de nuevo como .xlsx."))
    except ValueError as error:
        errores.append(Incidencia("Archivo", 0, "", str(error)))
    if not errores and not any(filas.values()):
        errores.append(Incidencia("Archivo", 0, "", "Añade al menos una fila a un catálogo."))
    return filas, errores


def guardar_catalogos(conn, filas, confirmar):
    """Comprueba los códigos; confirma el archivo completo o revierte todas las altas."""
    errores = []
    try:
        with conn.cursor() as cur:
            for hoja, items in filas.items():
                if not items:
                    continue
                campo = CABECERAS[hoja][0]
                marcas = ", ".join(["%s"] * len(items))
                cur.execute(f"SELECT {campo} FROM {hoja} WHERE {campo} IN ({marcas})", tuple(items))
                for existente in cur.fetchall():
                    codigo = existente[campo]
                    errores.append(Incidencia(hoja, items[codigo][0], campo, f"El código {codigo} ya existe."))
            if errores or not confirmar:
                return errores
            cur.executemany("INSERT INTO Clientes (IdCliente, Nombre) VALUES (%s, %s)",
                            [datos for _, datos in sorted(filas["Clientes"].values())])
            destinos = [(codigo, direccion, ciudad, PAISES[pais], pais, lat, lon, lon, lat)
                        for _, (codigo, direccion, ciudad, pais, lat, lon) in filas["Destinos"].values()]
            cur.executemany("INSERT INTO Destinos (IdDestino, Direccion, Ciudad, Pais, IdPais, Latitud, Longitud, Coordenadas) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, POINT(%s, %s))", destinos)
            productos = filas["Productos"].values()
            categorias = {}
            for regimen in sorted({datos[-1] for _, datos in productos}):
                cur.execute("INSERT INTO Categorias (Nombre, IdRegimen) VALUES (%s, %s) "
                            "ON DUPLICATE KEY UPDATE IdCategoria = LAST_INSERT_ID(IdCategoria)",
                            (regimen.title(), REGIMENES[regimen]))
                categorias[regimen] = cur.lastrowid
            cur.executemany("INSERT INTO Productos (IdProducto, Nombre, PrecioVenta, TiempoFabricacionMedioDias, "
                            "CaducidadDias, IdCategoria) VALUES (%s, %s, %s, %s, %s, %s)",
                            [(*datos[:-1], categorias[datos[-1]]) for _, datos in productos])
        conn.commit()
    except IntegrityError as error:
        conn.rollback()
        if error.args[0] != 1062:
            raise
        errores.append(Incidencia("Archivo", 0, "", "Algún código se ha registrado a la vez. Vuelve a validar el archivo."))
    return errores
