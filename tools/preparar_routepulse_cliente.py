"""Genera la instalación limpia de RoutePulse en otra base, sin pedidos ni catálogos de demostración."""

import argparse
import re
from pathlib import Path

SQL = Path(__file__).resolve().parents[1] / "database"


def generar(base: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", base) or base.casefold() == "bdiadelivery":
        raise ValueError("Elige otro nombre de base de datos, con letras, números y guiones bajos.")
    inicial = (SQL / "01_crear_base_datos.sql").read_text(encoding="utf-8")
    # El primer INSERT marca el comienzo de los datos del simulador.
    esquema, datos = inicial.split("INSERT INTO `Provincias`", 1)
    restauracion = datos[datos.index("SET FOREIGN_KEY_CHECKS = @OLD_FOREIGN_KEY_CHECKS;"):]
    restauracion = restauracion.split("SET SQL_MODE = @OLD_SQL_MODE;", 1)[0] + "SET SQL_MODE = @OLD_SQL_MODE;\n"
    esquema = esquema.replace("DROP DATABASE IF EXISTS `BDIADelivery`;\n", "")
    modulos = (
        "02_mejoras_costes_flota.sql", "04_fechas_caducidad.sql",
        "06_carreteras.sql", "08_importacion_pedidos.sql", "08_trafico_horarios.sql",
    )
    partes = [esquema, restauracion]
    for nombre in modulos:
        partes.append((SQL / nombre).read_text(encoding="utf-8"))
    contenido = "\n".join(partes).replace(
        "('Dataset inicial', 'Entrenamiento', 'Pedidos importados del script original de SQL Server');",
        "('Operación diaria', 'Real', 'Escenario inicial para los pedidos de la empresa');",
    )
    return contenido.replace("`BDIADelivery`", f"`{base}`")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="BDIADelivery_Cliente")
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args()
    try:
        contenido = generar(args.base)
    except ValueError as error:
        parser.error(str(error))
    args.salida.write_text(contenido, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
