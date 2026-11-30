"""Genera database/03_corregir_coordenadas.sql: coordenadas de los 1.500 destinos, todos en España.

Uso: python tools/generar_coordenadas.py database/original/coordenadas_destinos.csv \\
         database/03_corregir_coordenadas.sql analysis/mapa_destinos_corregido.png

Las coordenadas del CSV salen de BDIADelivery_MySQL.sql (IdDestino, IdProvincia,
Latitud y Longitud). Ciudad es la capital de la provincia del destino.
"""
import collections
import csv
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

CABECERA = """-- =====================================================================
-- BDIADelivery - COORDENADAS DE LOS DESTINOS (SOLO ESPAÑA)
-- Ejecutar DESPUÉS de 01_crear_base_datos.sql y 02_mejoras_costes_flota.sql.
-- Generado con tools/generar_coordenadas.py a partir de
-- database/original/coordenadas_destinos.csv.
--
--   * pone las coordenadas nuevas a los 1.500 destinos (no borra ninguno)
--   * los 120 destinos que eran de Portugal o Andorra pasan a ser de España
--   * elimina Portugal y Andorra de Provincias, PreciosCombustible y Paises
--   * Coordenadas = POINT(Longitud, Latitud) y recalcula DistanciaKmOrigen
--
-- Se puede volver a ejecutar, también sobre una BD con datos: no toca pedidos
-- ni planificaciones. Si ya existían carreteras (06 y 07), hay que volver a
-- ejecutar 07_matriz_carretera.sql después, porque cambian todos los puntos.
-- =====================================================================

USE `BDIADelivery`;
SET NAMES utf8mb4;
SET @OLD_SQL_SAFE_UPDATES = @@SQL_SAFE_UPDATES, SQL_SAFE_UPDATES = 0;

-- 1. Coordenadas nuevas (tabla temporal)
DROP TEMPORARY TABLE IF EXISTS `tmp_CoordenadasDestinos`;
CREATE TEMPORARY TABLE `tmp_CoordenadasDestinos` (
  `IdDestino`    INT NOT NULL PRIMARY KEY,
  `IdProvincia`  INT NOT NULL,
  `Ciudad`       VARCHAR(100) NOT NULL,
  `CodigoPostal` VARCHAR(10)  NOT NULL,
  `Latitud`      DECIMAL(10,7) NOT NULL,
  `Longitud`     DECIMAL(10,7) NOT NULL
);
"""

PIE = """
-- 2. Aplicar a Destinos
UPDATE `Destinos` d
  JOIN `tmp_CoordenadasDestinos` t ON t.`IdDestino` = d.`IdDestino`
   SET d.`IdProvincia`  = t.`IdProvincia`,
       d.`Pais`         = 'España',
       d.`IdPais`       = 'ES',
       d.`Ciudad`       = t.`Ciudad`,
       d.`CodigoPostal` = t.`CodigoPostal`,
       d.`Latitud`      = t.`Latitud`,
       d.`Longitud`     = t.`Longitud`,
       d.`Coordenadas`  = POINT(t.`Longitud`, t.`Latitud`);

DROP TEMPORARY TABLE `tmp_CoordenadasDestinos`;

-- 3. Eliminar Portugal y Andorra (si algún dato los usara, la clave foránea lo impediría)
DELETE FROM `Provincias`         WHERE `IdPais` IN ('PT', 'AD');
DELETE FROM `PreciosCombustible` WHERE `IdPais` IN ('PT', 'AD');
DELETE FROM `Paises`             WHERE `IdPais` IN ('PT', 'AD');

-- 4. Distancias desde Mataró
CALL sp_RecalcularDistancias();

SET SQL_SAFE_UPDATES = @OLD_SQL_SAFE_UPDATES;

-- Comprobación: una fila (ES) con 1.500 destinos
SELECT d.`IdPais`, COUNT(*) AS Destinos, COUNT(DISTINCT d.`IdProvincia`) AS Provincias,
       ROUND(AVG(d.`DistanciaKmOrigen`), 0) AS KmMedioDesdeMataro
FROM `Destinos` d GROUP BY d.`IdPais`;
"""


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def main(origen: str, salida_sql: str, salida_png: str) -> None:
    with open(origen, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    ids = [int(r["IdDestino"]) for r in filas]
    assert ids == list(range(1, 1501)), "se esperan los destinos 1 a 1500, en orden"
    provincias = collections.Counter(int(r["IdProvincia"]) for r in filas)
    assert set(provincias) == set(range(1, 48)), "las 47 provincias deben tener algún destino"

    # El formato de las filas lo lee también tools/simular_envio_directo.py
    valores = [f"({r['IdDestino']}, {r['IdProvincia']}, {q(r['Ciudad'])}, {q(r['CodigoPostal'])}, "
               f"{float(r['Latitud']):.7f}, {float(r['Longitud']):.7f})" for r in filas]
    with open(salida_sql, "w", encoding="utf-8", newline="\n") as f:
        f.write(CABECERA)
        for i in range(0, len(valores), 500):
            f.write("\nINSERT INTO `tmp_CoordenadasDestinos` (`IdDestino`, `IdProvincia`, `Ciudad`, "
                    "`CodigoPostal`, `Latitud`, `Longitud`) VALUES\n")
            f.write(",\n".join(valores[i:i + 500]) + ";\n")
        f.write(PIE)

    fig, ax = plt.subplots(figsize=(9, 7.5))
    ax.scatter([float(r["Longitud"]) for r in filas], [float(r["Latitud"]) for r in filas],
               s=7, c=[int(r["IdProvincia"]) for r in filas], cmap="tab20", alpha=0.8)
    ax.scatter([2.4445], [41.5381], marker="s", s=60, c="black", label="Mataró")
    ax.set_xlim(-10, 4)
    ax.set_ylim(35.5, 44.2)
    ax.set_aspect(1.3)
    ax.grid(alpha=0.3)
    ax.legend(loc="lower right")
    ax.set_title("BDIADelivery - 1.500 destinos en España (color = provincia)")
    fig.tight_layout()
    fig.savefig(salida_png, dpi=110)
    print(f"{len(filas)} destinos en {len(provincias)} provincias (de {min(provincias.values())} "
          f"a {max(provincias.values())} por provincia) -> {salida_sql}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
