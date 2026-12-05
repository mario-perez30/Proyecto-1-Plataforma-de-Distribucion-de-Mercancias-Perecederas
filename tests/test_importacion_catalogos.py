from io import BytesIO

from openpyxl import load_workbook

from optimizador.importacion_catalogos import leer_catalogos, plantilla_catalogos
from tools.preparar_routepulse_cliente import generar


def leer(libro):
    salida = BytesIO()
    libro.save(salida)
    return leer_catalogos(salida.getvalue())


def test_catalogos_permiten_importar_una_hoja_y_preservan_los_codigos():
    libro = load_workbook(plantilla_catalogos())
    for col, valor in enumerate(("00301", "Praça da República", "Lisboa", "pt", "38,7223", -9.1393), start=2):
        libro["Destinos"].cell(7, col, valor)

    datos, errores = leer(libro)

    assert not errores
    assert not datos["Clientes"] and not datos["Productos"]
    assert datos["Destinos"][301][1][:4] == [301, "Praça da República", "Lisboa", "PT"]


def test_catalogos_identifican_filas_invalidas_y_no_importan_los_ejemplos():
    datos, errores = leer_catalogos(plantilla_catalogos().getvalue())
    assert errores and not any(datos.values())

    libro = load_workbook(plantilla_catalogos())
    libro["Clientes"]["B7"] = libro["Clientes"]["B8"] = 101
    libro["Clientes"]["C7"] = "Cliente nuevo"
    libro["Clientes"]["C8"] = "Mismo código"
    for col, valor in enumerate((301, "Calle 1", "Mataró", "ES", 91, "=2+3"), start=2):
        libro["Destinos"].cell(7, col, valor)

    _, errores = leer(libro)

    assert {(e.hoja, e.fila, e.campo) for e in errores} == {
        ("Clientes", 8, "IdCliente"), ("Destinos", 7, "Latitud"), ("Destinos", 7, "Longitud"),
    }


def test_instalacion_cliente_excluye_los_datos_de_la_demo():
    sql = generar("RoutePulse_Cliente_Test")
    assert "CREATE DATABASE `RoutePulse_Cliente_Test`" in sql
    assert "DROP DATABASE" not in sql and "`BDIADelivery`" not in sql
    assert "'Operación diaria', 'Real'" in sql and "'Dataset inicial', 'Entrenamiento'" not in sql
    for tabla in ("Clientes", "Destinos", "Productos", "Pedidos", "Vehiculos", "Conductores", "TramosCarretera"):
        assert f"INSERT INTO `{tabla}`" not in sql
