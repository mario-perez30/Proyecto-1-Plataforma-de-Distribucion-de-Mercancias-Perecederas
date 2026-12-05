from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from optimizador.importacion_pedidos import leer_plantilla

PLANTILLA = Path(__file__).resolve().parents[1] / "interfaz" / "plantilla_pedidos.xlsx"


def libro_completado():
    libro = load_workbook(PLANTILLA)
    libro["Pedidos"]["B7"] = "PED-001"
    libro["Líneas"]["B7"] = "ped-001"
    return libro


def leer(libro):
    buffer = BytesIO()
    libro.save(buffer)
    return leer_plantilla(buffer.getvalue())


def test_plantilla_descargable_con_fecha_y_referencia():
    pedidos, errores = leer(libro_completado())
    assert errores == []
    assert len(pedidos) == 1
    assert pedidos[0].referencia == "PED-001"
    assert pedidos[0].fecha == datetime(2026, 12, 3, 9)
    assert pedidos[0].lineas == [(7, 1, 25)]


def test_plantilla_sin_rellenar_no_importa_el_ejemplo():
    pedidos, errores = leer_plantilla(PLANTILLA.read_bytes())
    assert not pedidos
    assert {(e.hoja, e.fila, e.campo) for e in errores} == {("Pedidos", 7, "Referencia"), ("Líneas", 7, "Referencia")}


def test_importacion_localiza_incidencias_de_ambas_hojas():
    libro = libro_completado()
    libro["Pedidos"]["C8"] = 1
    libro["Líneas"]["B8"] = "PED-001"
    libro["Líneas"]["C8"] = "=1"
    libro["Líneas"]["D8"] = 501
    libro["Líneas"]["B9"] = "PED-001"
    libro["Líneas"]["C9"] = 1
    libro["Líneas"]["D9"] = 5
    _, errores = leer(libro)
    por_celda = {(e.hoja, e.fila, e.campo): e.mensaje for e in errores}
    assert "obligatorio" in por_celda[("Pedidos", 8, "Referencia")]
    assert "fórmulas" in por_celda[("Líneas", 8, "IdProducto")]
    assert "500" in por_celda[("Líneas", 8, "Cantidad")]
    assert "repetido" in por_celda[("Líneas", 9, "IdProducto")]
