# Proyecto 1 · Plataforma de Distribución de Mercancías Perecederas

[![CI](https://github.com/mario-perez30/Proyecto-1-Plataforma-de-Distribucion-de-Mercancias-Perecederas/actions/workflows/ci.yml/badge.svg)](https://github.com/mario-perez30/Proyecto-1-Plataforma-de-Distribucion-de-Mercancias-Perecederas/actions/workflows/ci.yml)

Prototipo de IA que calcula las rutas de reparto de **IA DELIVERY SL** desde Mataró (Barcelona) y la **flota mínima de camiones propios** necesaria para dejar de externalizar el transporte de sus productos perecederos a España, Portugal y Andorra.

Proyecto del Máster de FP en Inteligencia Artificial y Big Data (Stucom).

**Equipo:** Mario ([@mario-perez30](https://github.com/mario-perez30)), Olalla Sánchez Bernad y Yixin Huang.

## Estado

| Parte | Estado |
| --- | --- |
| Base de datos `BDIADelivery` (datos, costes, flota, reglas, vistas) | Hecha y validada en CI |
| Optimizador de rutas y flota mínima, con límites demostrados | Hecho y probado en CI |
| Interfaz con mapa de rutas (Streamlit) | Hecha |
| Documentación (memoria) | En curso |

## Estructura

```
database/
  01_crear_base_datos.sql        Crea la BD y carga los datos originales
  02_mejoras_costes_flota.sql    Costes, flota, cadena de frío, escenarios, resultados, funciones y vistas
  03_corregir_coordenadas.sql    Coordenadas realistas para los 1.500 destinos
  04_fechas_caducidad.sql        Fechas de fabricación y caducidad y totales de cada pedido, con triggers
  05_flota_conductores.sql       70 camiones y 60 conductores ficticios
  06_carreteras.sql              Tablas de km/tiempos y trazados por carretera real
  07_matriz_carretera.sql        Matriz 127 x 127 por carretera (OSRM), generada
  08_trafico_horarios.sql        Parámetros de tráfico, horarios de los destinos y conducción semanal
  original/script_sqlserver.sql  Export original de SQL Server (UTF-16), fuente de los scripts
  tests/verificar.sql            Comprobaciones de datos, vistas y costes
  tests/probar_triggers.sql      Prueba de los triggers (se deshace con ROLLBACK)
tools/                           Scripts de Python que generan y validan los SQL
analysis/                        Resultados de análisis (CSV y mapas)
docs/                            Documentación del proyecto
.github/                         Pipeline de CI y plantillas de issues y pull requests
```

## Instalar la base de datos

Requisitos: MySQL 8.0, MySQL 5.7 o MariaDB 10.4 o superior, y MySQL Workbench (o el cliente `mysql`).

En MySQL Workbench, abre y ejecuta **en este orden** cada script con el rayo (*Execute*):

1. `database/01_crear_base_datos.sql`. Borra y vuelve a crear `BDIADelivery`.
2. `database/02_mejoras_costes_flota.sql`
3. `database/03_corregir_coordenadas.sql`
4. `database/04_fechas_caducidad.sql`
5. `database/05_flota_conductores.sql`
6. `database/06_carreteras.sql`
7. `database/07_matriz_carretera.sql`
8. `database/08_trafico_horarios.sql`

Desde la línea de comandos:

```bash
for f in database/0*.sql; do mysql -u root -p < "$f"; done
mysql -u root -p -N BDIADelivery < database/tests/verificar.sql        # todas las filas deben acabar en 1
mysql -u root -p -N BDIADelivery < database/tests/probar_triggers.sql  # ídem
```

### Fechas de caducidad

`Pedidos` guarda, calculadas a partir de sus líneas y productos, las columnas `FechaInicioFabricacion`, `FechaListoEnvio`, `FechaCaducidad`, `FechaLimiteEntrega` (caducidad menos el margen de seguridad) y `HorasDisponiblesReparto`, además de `NumLineas`, `UnidadesTotales` e `ImporteTotal`. Los triggers las recalculan al cambiar las líneas o la fecha del pedido. Si cambias los parámetros de caducidad en `ParametrosSistema`, ejecuta `CALL sp_RecalcularFechasPedidos(NULL);`. La vista `vw_LineasPedidoCaducidad` muestra la caducidad de cada línea y cuál limita el pedido.

El supuesto de producción es inicio escalonado y fin sincronizado dentro de cada pedido (`CaducidadModoEnunciado = 0`). La fabricación más larga empieza al día siguiente del pedido. Cada línea comienza en `FechaListoEnvio` menos sus días de fabricación y todas terminan en `FechaListoEnvio`. La vida útil de cada línea empieza en esa fecha común de fin. La primera caducidad determina la caducidad del pedido. El margen de seguridad es de 24 horas por defecto. La vista `vw_LineasPedidoCaducidad` permite comprobar el inicio y fin de fabricación de cada producto.

## Optimizador de rutas

Paquete `optimizador/` en Python. Lee un escenario de la BD, calcula las rutas y la flota mínima y guarda el resultado en `Planificaciones`, `Rutas` y `ParadasRuta`.

| Algoritmo | Qué hace |
| --- | --- |
| `directo` | Un camión por pedido (línea base) |
| `clarke-wright` | Heurística de ahorros de Clarke-Wright |
| `ortools` | Google OR-Tools: rutas con capacidad y plazos + Guided Local Search |
| `columnas` | Generación de columnas + cortes + CP-SAT: busca los mejores viajes, con penalización por viaje, y calcula una cota inferior |
| `flota` (por defecto) | Menos camiones, después menor coste y después entregas lo antes posible: viajes más baratos de `columnas` (sin penalización) + reparto entre camiones con recocido simulado y CP-SAT |

`flota` calcula el **mínimo de camiones** de cualquier plan que cumpla los plazos. Si la solución lo alcanza, el número de camiones queda **demostrado**; si no, indica entre qué cifras está. También indica cuánto podría bajar el coste como mucho, comparado con cualquier plan, use los camiones que use. Si no tiene tiempo para calcular algún límite, lo dice. No busca el menor coste de todos los planes con ese número de camiones. La demostración se refiere al modelo: usa los km, tiempos y costes de la BD y no tiene en cuenta las averías, el mantenimiento ni los pedidos que no pueden llegar a tiempo. Los límites están explicados en `optimizador/flota_minima.py`.

Al final, con los mismos viajes y camiones (y, por tanto, el mismo coste), `flota` reparte las salidas para que los pedidos **lleguen lo antes posible**. Indica la espera media hasta que sale cada viaje y una cota inferior de esa espera. Con `--camiones-extra N` (en la app, «Camiones de más») se añaden N camiones para entregar antes, y así se puede ver cuánto compensa comprar alguno más.

`columnas` minimiza una penalización por viaje (10.000 €, que no es un coste real) más el coste real de los viajes. Si puede, **demuestra** que la solución es la óptima para ese objetivo. Si no, y ya usa el mínimo demostrado de viajes, indica cuánto podría bajar el coste como mucho. Si no tiene tiempo para calcularlo, lo dice. La demostración se refiere al modelo, con los km, tiempos y costes de la BD y cada viaje saliendo cuando todos sus pedidos están listos; no incluye el número de camiones. El método está explicado en `optimizador/columnas.py`.

Un camión puede hacer varios viajes si llega a tiempo. Con los otros algoritmos, los viajes se reparten con un método rápido (*best fit*), que puede usar más camiones de los necesarios. Los horarios respetan el Reglamento (CE) 561/2006: pausa de 45 min cada 4,5 h y descanso de 11 h tras 9 h de conducción.

Con el script 08, los horarios tienen en cuenta también:

- **Horario de los destinos.** La descarga tiene que empezar y terminar entre `HoraApertura` y `HoraCierre`. Si el camión llega con el destino cerrado, espera: una espera de 11 h o más cuenta como descanso diario y una de 45 min o más como pausa; el resto se paga como trabajo.
- **Tráfico.** No hay datos reales: los días laborables, de 7 a 10 y de 17 a 20 h, los primeros y últimos 15 km de cada tramo tardan 1,5 veces más. Los valores están en `ParametrosSistema`.
- **Conducción semanal.** Los conductores se asignan sin pasar de 56 h por semana ni de 90 h en dos semanas, con descanso semanal de 45 h tras 6 jornadas (`optimizador/conductores.py`). La planificación indica cuántos conductores hacen falta.

Con horarios o tráfico, un viaje ya no dura lo mismo salga a la hora que salga, así que cada vez que cambia su salida se vuelve a simular. Las cotas demostradas (camiones, coste y espera) se calculan sin horarios ni tráfico: siguen siendo válidas, porque esperar o ir más despacio solo puede alargar los viajes y subir el coste.

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
.venv/Scripts/python -m optimizador --algoritmo todos --tipo 1           # compara los cinco y los guarda
.venv/Scripts/python -m optimizador --tipo 3 --segundos 180 --no-guardar  # flota mínima con el tráiler
.venv/Scripts/python -m optimizador --camiones-extra 1 --no-guardar      # un camión de más para entregar antes
.venv/Scripts/python -m pytest -q                                         # tests
```

La conexión usa las variables `BDIA_HOST`, `BDIA_PORT`, `BDIA_USER`, `BDIA_PASSWORD` y `BDIA_DB`. Por defecto, MySQL de XAMPP en local con `root` sin contraseña.

### Carreteras reales

Con `UsarCarreteras = 1` (por defecto), el optimizador usa los km y tiempos por carretera de `TramosCarretera`, calculados con [OSRM](https://project-osrm.org/) sobre OpenStreetMap. La velocidad del camión en cada tramo es `min(90 km/h, 0,88 × velocidad de un turismo)`: va más rápido por autovía que por nacional o en ciudad. Si se añaden destinos con pedidos, la matriz se recalcula con:

```bash
.venv/Scripts/python -m optimizador.carreteras --hasta-pedido 133 --sql database/07_matriz_carretera.sql
```

En la simulación, el trazado de cada tramo se pide a OSRM la primera vez y se guarda en `GeometriaTramos`. Sin conexión, la ruta se dibuja en línea recta. Datos de rutas © colaboradores de OpenStreetMap (ODbL).

## Interfaz (Streamlit)

```bash
.venv/Scripts/streamlit run app.py      # abre http://localhost:8501
```

El menú lateral agrupa las páginas en cuatro secciones. El tema (paleta, tipografía IBM Plex) está en `.streamlit/config.toml` y los componentes comunes (cabeceras, indicadores, gráficos) en `interfaz/estilo.py`.

| Sección | Página | Qué hace |
| --- | --- | --- |
| Operación | Resumen | Pedidos pendientes, primer límite de entrega, camiones disponibles, mapa de destinos y pedidos más urgentes |
| | Mapa de la red | Destinos de España, Portugal y Andorra y todas las rutas de una planificación; al elegir una ruta de la lista se resalta en el mapa |
| | Simulación | Eliges una planificación y un viaje, y el camión se mueve por el mapa. Muestra conductor, matrícula, estado (conduciendo, pausa, descanso diario, descarga), velocidad, km, horas al volante del día y seguidas, carga a bordo, próxima parada, pausas y descansos en el mapa y una línea de tiempo en la que se puede hacer clic. Debajo, qué transporta (familias y régimen de temperatura) y el itinerario con el margen de cada entrega |
| Planificación | Planificar rutas | Calcula una planificación nueva con el algoritmo elegido (con camiones de más, si se quiere entregar antes), muestra qué está demostrado (camiones, viajes o coste), la entrega media y la vida útil mínima al llegar, el calendario de viajes de cada camión y la guarda con camión y conductor asignados |
| | Comparar escenarios | Coste frente a camiones, coste, CO2 y ocupación de todas las planificaciones, por tipo de camión |
| Datos | Pedidos | Pedidos con sus fechas de fabricación, caducidad, límite de entrega y horas de reparto, con filtros y búsqueda |
| | Nuevo pedido | Alta de un pedido con sus líneas |
| | Productos y destinos | Catálogo de productos por régimen de temperatura y caducidad, y destinos con horario y distancia a Mataró |
| | Flota y conductores | Camiones y conductores, y los viajes, horas y km de cada uno en una planificación |
| Configuración | Parámetros | Coste por km de cada camión desglosado, parámetros del sistema y precios de combustible |

Los mapas cargan MapLibre y Leaflet, el mapa base de OpenStreetMap, el relieve (Terrain Tiles de AWS y sombreado de Esri) y la tipografía desde internet.

`database/05_flota_conductores.sql` (generado con `tools/generar_flota.py`) carga 70 camiones y 60 conductores **ficticios**. Al guardar una planificación, cada viaje recibe un camión del tipo elegido y un conductor que haya descansado 11 h desde su viaje anterior.

## Regenerar los scripts

Los SQL de `database/` se generan desde el export original con los scripts de `tools/`. El pipeline comprueba que se regeneran idénticos.

```bash
pip install -r requirements.txt
python tools/convertir_sqlserver_a_mysql.py database/original/script_sqlserver.sql database/01_crear_base_datos.sql
python tools/generar_coordenadas.py database/original/script_sqlserver.sql database/03_corregir_coordenadas.sql analysis/mapa_destinos_corregido.png
python tools/simular_envio_directo.py database/original/script_sqlserver.sql database/03_corregir_coordenadas.sql
```

## Integración continua

Cada push a `main` y cada pull request ejecuta [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

- **Python:** análisis estático con `ruff`, tests del optimizador con `pytest` y comprobación de que `01` y `03` se regeneran idénticos.
- **Base de datos:** crea la BD con todos los scripts `database/0*.sql` en MySQL 8.0, MySQL 5.7, MariaDB 10.4 y MariaDB 11.4, y ejecuta las pruebas de `database/tests/` (número de filas, coordenadas, caducidad, costes de la línea base y triggers). Después ejecuta el optimizador contra esa BD y comprueba que la planificación guardada cubre los 133 pedidos sin ninguno fuera de plazo.

## Cómo contribuir

`main` está protegida: todos los cambios entran por rama y pull request con el pipeline en verde. Consulta [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentación

La memoria del proyecto se redacta en un documento compartido del equipo y se exporta a `docs/` en cada entrega. Los enunciados del máster no se publican en este repositorio.
