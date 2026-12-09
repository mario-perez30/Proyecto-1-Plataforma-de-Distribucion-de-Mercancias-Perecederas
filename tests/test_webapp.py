"""Validación de la API de RoutePulse: los datos mal formados deben dar 400, nunca 500.

Estas comprobaciones fallan antes de abrir la conexión, así que no necesitan MySQL.
"""

import pytest

from webapp import app


@pytest.fixture
def cliente():
    return app.test_client()


@pytest.mark.parametrize("url", ["/api/calculate", "/api/orders", "/api/scenarios", "/api/plans"])
@pytest.mark.parametrize("cuerpo", ["[1, 2]", "null", "3", '"texto"'])
def test_cuerpo_que_no_es_objeto_da_400(cliente, url, cuerpo):
    respuesta = cliente.post(url, data=cuerpo, content_type="application/json")
    assert respuesta.status_code == 400
    assert respuesta.get_json()["error"]


@pytest.mark.parametrize("lineas", ["x", [1], [{}], [{"product": 1}], [{"product": 1, "quantity": 0}]])
def test_pedido_con_lineas_mal_formadas_da_400(cliente, lineas):
    respuesta = cliente.post("/api/orders", json={"lines": lineas, "client": 1, "destination": 1, "scenario": 1})
    assert respuesta.status_code == 400


@pytest.mark.parametrize("fecha", [None, "", 5, "no es una fecha"])
def test_pedido_con_fecha_no_valida_da_400_en_espanol(cliente, fecha):
    datos = {"lines": [{"product": 1, "quantity": 1}], "client": 1, "destination": 1, "scenario": 1}
    if fecha is not None:
        datos["date"] = fecha
    respuesta = cliente.post("/api/orders", json=datos)
    assert respuesta.status_code == 400
    assert respuesta.get_json()["error"] == "Indica una fecha de pedido válida."
