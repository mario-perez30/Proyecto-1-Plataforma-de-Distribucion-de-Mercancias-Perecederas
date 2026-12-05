-- =====================================================================
-- BDIADelivery - TRÁFICO, HORARIOS DE LOS DESTINOS Y CONDUCCIÓN SEMANAL
-- Ejecutar después de 01 a 07. Se puede volver a ejecutar.
--
-- Parámetros que usa el optimizador (optimizador/datos.py):
--   * Tráfico: los días laborables, en hora punta, los primeros y los últimos
--     TraficoKmUrbanos km de cada tramo (entrada y salida de las ciudades)
--     tardan TraficoFactorHoraPunta veces más. No hay datos reales de tráfico:
--     los valores son orientativos y se pueden cambiar aquí.
--   * Horarios: la descarga tiene que empezar y terminar entre Destinos.HoraApertura
--     y Destinos.HoraCierre. Si el camión llega con el destino cerrado, espera.
--   * Conducción semanal (Reglamento (CE) 561/2006): 56 h por semana, 90 h en
--     dos semanas seguidas y descanso semanal de 45 h tras 6 jornadas. Se aplican
--     al asignar los conductores a los viajes.
-- =====================================================================

USE `BDIADelivery`;
SET NAMES utf8mb4;

INSERT INTO `ParametrosSistema` (`Clave`, `Valor`, `Unidad`, `Descripcion`) VALUES
('TraficoFactorHoraPunta',        1.5000, 'factor',   'Tiempo de los km urbanos en hora punta frente al tiempo sin tráfico (1 = sin tráfico)'),
('TraficoKmUrbanos',             15.0000, 'km',       'Km del principio y del final de cada tramo que cruzan una ciudad'),
('TraficoPuntaMananaInicioH',     7.0000, 'h',        'Inicio de la hora punta de la mañana (días laborables)'),
('TraficoPuntaMananaFinH',       10.0000, 'h',        'Fin de la hora punta de la mañana'),
('TraficoPuntaTardeInicioH',     17.0000, 'h',        'Inicio de la hora punta de la tarde (días laborables)'),
('TraficoPuntaTardeFinH',        20.0000, 'h',        'Fin de la hora punta de la tarde'),
('UsarHorariosDestino',           1.0000, '0/1',      '1 = la descarga tiene que hacerse dentro del horario del destino'),
('ConduccionMaxSemanalH',        56.0000, 'h',        'Reglamento (CE) 561/2006: conducción máxima en una semana'),
('ConduccionMaxBisemanalH',      90.0000, 'h',        'Reglamento (CE) 561/2006: conducción máxima en dos semanas seguidas'),
('DescansoSemanalMinH',          45.0000, 'h',        'Reglamento (CE) 561/2006: descanso semanal normal'),
('JornadasMaxSinDescansoSemanal', 6.0000, 'jornadas', 'Reglamento (CE) 561/2006: jornadas seguidas antes del descanso semanal')
ON DUPLICATE KEY UPDATE `Valor` = VALUES(`Valor`), `Unidad` = VALUES(`Unidad`), `Descripcion` = VALUES(`Descripcion`);

SELECT COUNT(*) AS ParametrosTraficoHorarios FROM `ParametrosSistema`
WHERE `Clave` LIKE 'Trafico%' OR `Clave` IN ('UsarHorariosDestino', 'ConduccionMaxSemanalH',
      'ConduccionMaxBisemanalH', 'DescansoSemanalMinH', 'JornadasMaxSinDescansoSemanal');
