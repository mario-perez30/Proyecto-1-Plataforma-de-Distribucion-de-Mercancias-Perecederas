"""Comprueba o completa las dos altas de la demostración local de RoutePulse."""

import argparse
from contextlib import closing
from datetime import datetime
from pathlib import Path

from pymysql import MySQLError

from optimizador.datos import conectar
from optimizador.pedidos import crear_pedido

ESCENARIO = 1
PAISES = {"AD", "ES", "PT"}
ORIGINALES = set(range(1, 134))
PEDIDOS = {
    "DEMO-IMPORT-001": (1, 1, datetime(2026, 12, 3, 9), 3, [(1, 25), (2, 35)]),
    "DEMO-IMPORT-002": (2, 1350, datetime(2026, 12, 3, 10), 2, [(1, 45)]),
}


def pendientes(cur, *, bloquear=False):
    sql = (
        "SELECT p.IdPedido, d.IdPais FROM Pedidos p JOIN Destinos d USING (IdDestino) "
        "WHERE p.IdEscenario = %s AND p.Estado = 'Pendiente' ORDER BY p.IdPedido"
    )
    cur.execute(sql + (" FOR UPDATE" if bloquear else ""), (ESCENARIO,))
    return {f["IdPedido"]: f["IdPais"] for f in cur.fetchall()}


def informar(filas):
    paises = sorted(set(filas.values()))
    detalle = ", ".join(paises) or "sin destinos"
    print(f"Escenario {ESCENARIO}: {len(filas)} pedidos pendientes, {len(paises)} países ({detalle})")


def referencias(cur):
    cur.execute(
        "SELECT Referencia, IdPedido FROM ReferenciasImportacionPedido "
        "WHERE IdEscenario = %s AND Referencia IN (%s, %s)", (ESCENARIO, *PEDIDOS),
    )
    return {f["Referencia"]: f["IdPedido"] for f in cur.fetchall()}


def completar(conn):
    with conn.cursor() as cur:
        filas = pendientes(cur)
        if not ORIGINALES <= filas.keys() or set(filas.values()) != PAISES or len(filas) > 135:
            informar(filas)
            raise ValueError("El escenario no coincide con los 133 pedidos base de la demo. No se han cambiado los pedidos.")
        cur.execute("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'ReferenciasImportacionPedido'")
        if cur.fetchone() is None:
            if filas.keys() != ORIGINALES:
                raise ValueError("El escenario contiene altas ajenas a la demo. No se han cambiado los pedidos.")
            migracion = Path(__file__).resolve().parents[1] / "database" / "08_importacion_pedidos.sql"
            sql = migracion.read_text(encoding="utf-8")
            cur.execute(sql[sql.index("CREATE TABLE"):])

        filas = pendientes(cur, bloquear=True)
        ids = referencias(cur)
        if filas.keys() != ORIGINALES | set(ids.values()) or set(filas.values()) != PAISES:
            informar(filas)
            raise ValueError("El escenario contiene pedidos ajenos a la demo o pedidos ya tramitados. Revisa el lote antes de sincronizar.")
        for ref, (cliente, destino, fecha, prioridad, lineas) in PEDIDOS.items():
            if ref in ids:
                continue
            pedido = crear_pedido(conn, cliente, destino, ESCENARIO, lineas, fecha=fecha, prioridad=prioridad, commit=False)
            if pedido["FechaListoEnvio"] is None or pedido["FechaLimiteEntrega"] is None:
                raise ValueError("Faltan los cálculos de fabricación o caducidad. Revisa database/04_fechas_caducidad.sql.")
            cur.execute("INSERT INTO ReferenciasImportacionPedido (IdEscenario, Referencia, IdPedido) VALUES (%s, %s, %s)",
                        (ESCENARIO, ref, pedido["IdPedido"]))
        resultado = pendientes(cur)
        if len(resultado) != 135 or set(resultado.values()) != PAISES:
            raise ValueError("El resultado no coincide con los 135 pedidos y 3 países esperados.")
    conn.commit()
    informar(resultado)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aplicar", action="store_true", help="Añade únicamente las altas de demostración que falten")
    args = parser.parse_args()
    try:
        with closing(conectar()) as conn:
            if args.aplicar:
                completar(conn)
            else:
                with conn.cursor() as cur:
                    informar(pendientes(cur))
    except MySQLError as err:
        codigo = err.args[0]
        if codigo == 1045:
            parser.exit(1, "MySQL rechazó las credenciales. Comprueba el usuario y la contraseña de esa conexión.\n")
        parser.exit(1, f"MySQL devolvió el error {codigo}: {err.args[1]}\n")
    except ValueError as err:
        parser.exit(1, f"{err}\n")


if __name__ == "__main__":
    main()
