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
| RoutePulse (React) y prototipo Streamlit | Disponibles |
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
  08_importacion_pedidos.sql     Referencias únicas de los pedidos importados desde Excel
  08_trafico_horarios.sql        Parámetros de tráfico, horarios de los destinos y conducción semanal
  original/script_sqlserver.sql  Export original de SQL Server (UTF-16), fuente de los scripts
  tests/verificar.sql            Comprobaciones de datos, vistas y costes
  tests/probar_triggers.sql      Prueba de los triggers (se deshace con ROLLBACK)
tools/                           Scripts de Python que generan y validan los SQL
analysis/                        Resultados de análisis (CSV y mapas)
docs/                            Documentación del proyecto
frontend/                        Interfaz RoutePulse en React, TypeScript y Tailwind CSS
webapp.py                        API local y servidor de la interfaz React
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
8. `database/08_importacion_pedidos.sql`
9. `database/08_trafico_horarios.sql`

En una base ya instalada con los scripts 01 a 07, ejecuta solo las migraciones 08 que falten para habilitar la importación de pedidos y los parámetros de tráfico y horarios.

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

En RoutePulse, **Menos camiones y entregas más tempranas** busca primero una flota pequeña y prueba combinaciones de viajes para reducir el tiempo medio desde que cada pedido está listo hasta su entrega. Este objetivo no añade camiones a la flota encontrada. Si aparece «Flota mínima demostrada», la demostración se refiere al número de camiones. El tiempo de entrega corresponde a la mejor combinación encontrada en la búsqueda.

`columnas` minimiza una penalización por viaje (10.000 €, que no es un coste real) más el coste real de los viajes. Si puede, **demuestra** que la solución es la óptima para ese objetivo. Si no, y ya usa el mínimo demostrado de viajes, indica cuánto podría bajar el coste como mucho. Si no tiene tiempo para calcularlo, lo dice. La demostración se refiere al modelo, con los km, tiempos y costes de la BD y cada viaje saliendo cuando todos sus pedidos están listos; no incluye el número de camiones. El método está explicado en `optimizador/columnas.py`.

Un camión puede hacer varios viajes si llega a tiempo. Con los otros algoritmos, los viajes se reparten con un método rápido (*best fit*), que puede usar más camiones de los necesarios. Los horarios respetan el Reglamento (CE) 561/2006: pausa de 45 min cada 4,5 h y descanso de 11 h tras 9 h de conducción.

Con `08_trafico_horarios.sql`, los horarios tienen en cuenta también:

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

En la simulación, el trazado de cada tramo se pide a OSRM la primera vez y se guarda en `GeometriaTramos`. RoutePulse requiere el trazado completo para reproducir un viaje. La matriz proporciona los tiempos base. El optimizador aplica los horarios y, si está activado, el tráfico simulado de hora punta. No hay información sobre cortes ni tráfico en directo. Datos de rutas © colaboradores de OpenStreetMap (ODbL).

## RoutePulse (React)

El código de la interfaz está en `frontend/`. Al compilarlo se generan los archivos que abre el navegador en `frontend/dist/`. El servidor Python de `webapp.py` sirve esos archivos y consulta MySQL. La dirección `127.0.0.1` apunta al propio equipo, así que cada integrante arranca su servidor y abre la interfaz en su ordenador.

### Primera vez en Windows (PowerShell)

1. Abre PowerShell en la carpeta raíz del repositorio, donde están `README.md`, `webapp.py` e `iniciar-routepulse.ps1`. Usa una versión del repositorio que incluya esos archivos y `frontend/`.
2. Ten instalados Python 3.12, Node.js 24 y pnpm 11. Arranca MySQL. Para la demo, sigue [Instalar la base de datos](#instalar-la-base-de-datos). Para empezar con datos propios, sigue [Instalación para un cliente](#instalación-para-un-cliente). Si ya tienes una base de la demo, consérvala y aplica solo las migraciones que falten. El script 01 recrea la base completa.
3. Si todavía no tienes el entorno `.venv`, créalo e instala las dependencias Python:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

### Arrancar y abrir la interfaz

Desde la carpeta raíz, ejecuta:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-routepulse.ps1 -SolicitarClave
```

El script instala y compila el frontend si aún no existe `frontend/dist/index.html`. Cuando aparezca `Clave de MySQL`, escribe la contraseña de esa conexión directamente en PowerShell y pulsa Enter. La contraseña se introduce sin mostrar los caracteres. Si tu usuario no tiene contraseña, omite `-SolicitarClave`.

**Cuando la terminal muestre `Running on http://127.0.0.1:8082`, abre [RoutePulse](http://127.0.0.1:8082/) en el navegador.** Deja la terminal abierta mientras uses la aplicación. Para detenerla, pulsa `Ctrl+C`. En los siguientes arranques basta con ejecutar el mismo comando. Después de cambiar el código del frontend, añade `-Compilar` para actualizar la compilación.

- **Conexión a MySQL.** Por defecto se usa `127.0.0.1:3306`, el usuario `root` y la base `BDIADelivery`. Si tu conexión en Workbench usa otros valores, configura `BDIA_HOST`, `BDIA_PORT`, `BDIA_USER` o `BDIA_DB` en esa misma terminal antes de arrancar. El error `1045` indica que MySQL rechazó las credenciales.
- **Puerto de la web.** Si `8082` está ocupado, añade `-PuertoWeb 8083` al comando y abre [RoutePulse en el puerto 8083](http://127.0.0.1:8083/). Este parámetro cambia el puerto al que se conecta el navegador. `BDIA_PORT` controla el puerto de MySQL.

### Arrancar con Python (comando corto)

También puedes arrancar la web con un solo comando de Python desde la carpeta raíz:

```powershell
.\.venv\Scripts\python.exe iniciar.py
```

Si tienes el `.venv` activado, basta con `python iniciar.py`. El script compila el frontend si falta `frontend/dist/index.html` (con pnpm o, si no está instalado, con el `vite` de `frontend/node_modules`), arranca el servidor y abre [RoutePulse](http://127.0.0.1:8082/) en el navegador. Para pararlo, pulsa `Ctrl+C`.

- `--compilar`: vuelve a compilar el frontend antes de arrancar.
- `--clave`: pide la contraseña de MySQL sin mostrarla.
- `--puerto 8083`: usa otro puerto para la web.

### Opcional: reproducir el lote de la demo

Para ver **135 pedidos pendientes en España, Portugal y Andorra**, añade `-SincronizarDemo` al comando de arranque:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-routepulse.ps1 -SolicitarClave -SincronizarDemo
```

El script comprueba que **Dataset inicial** contiene los 133 pedidos base y añade las dos altas de demostración que falten. Aplica la migración 08 si falta la tabla de referencias. Puedes repetir el comando sin duplicar los pedidos. Si hay pedidos ajenos a la demo o faltan pedidos del lote base, la sincronización se detiene antes de modificar los pedidos. Los scripts de la demo siguen cargando los 133 pedidos originales.

### Instalación para un cliente

1. Genera el SQL para una base nueva. Esto conserva la base `BDIADelivery` de la demo y prepara una instalación con el almacén de Mataró, los tipos de camiones y el escenario vacío **Operación diaria**. Los clientes, destinos, productos, pedidos, matrículas y conductores se dejan vacíos.

   ```powershell
   .\.venv\Scripts\python.exe -m tools.preparar_routepulse_cliente --salida "$env:TEMP\routepulse-cliente.sql"
   ```

2. En MySQL Workbench, abre y ejecuta el SQL generado con una cuenta que pueda crear bases, con la opción de detener el script ante el primer error. El nombre por defecto es `BDIADelivery_Cliente`. Si ya existe, elige otro con `--base` y repite la generación. Ejecuta el SQL una sola vez por base nueva.
3. En PowerShell selecciona esa base y arranca RoutePulse:

   ```powershell
   $env:BDIA_DB = 'BDIADelivery_Cliente'
   powershell -NoProfile -ExecutionPolicy Bypass -File .\iniciar-routepulse.ps1 -SolicitarClave
   ```

4. Abre [RoutePulse](http://127.0.0.1:8082/) y sigue **Planifica tu primer reparto**. En **Datos → Importar catálogos**, descarga el Excel, completa las hojas de **Clientes**, **Destinos** y **Productos**, valida y confirma. Puedes cargar las hojas por separado. Asigna un código entero positivo a cada registro y usa esos mismos códigos en la plantilla de pedidos. El importador añade registros y avisa si un código ya existe. Para cada destino, indica el país y las coordenadas en grados decimales.
5. Pulsa **Continuar a pedidos** y después **Importar pedidos**. Descarga su plantilla, rellena **Pedidos** y **Líneas**, valida y confirma. Pulsa **Planificar este escenario**, calcula y guarda el reparto. La planificación calcula la flota teórica. Si la base no tiene matrículas o conductores, las rutas guardadas quedan sin esa asignación.

Al calcular, RoutePulse solicita a OSRM los tramos que falten para el lote y guarda los disponibles para futuras consultas. OSRM recibe las coordenadas de los puntos, sin datos de clientes ni de pedidos. Si faltan tramos, el resultado avisa que usa distancias estimadas. Para reproducir un viaje se requiere el trazado completo.

#### Cambiar o crear un escenario

Un escenario agrupa los pedidos de una operación o de una simulación. Los catálogos se comparten dentro de la base y cada escenario admite varios planes guardados. Cambia de escenario en el selector de **Planificar** o **Pedidos**. En **Pedidos → Nuevo escenario**, indica el nombre y el uso. Tras crearlo, RoutePulse lo selecciona. Al importar un Excel puedes elegir otro **Escenario de destino**.

### Desarrollo del frontend

Con la conexión a MySQL ya configurada y las dependencias Python instaladas, también puedes compilar y arrancar manualmente:

```powershell
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend build
.\.venv\Scripts\python.exe webapp.py
```

Si MySQL requiere contraseña, la ejecución directa de `webapp.py` usa `BDIA_PASSWORD`. Para ver los cambios del frontend mientras editas, deja el servidor Python en el puerto `8082`, ejecuta `pnpm --dir frontend dev` en otra terminal y abre la URL que imprime Vite. Vite redirige `/api` al servidor Python.

### Uso de la aplicación

1. En **Planificar**, elige el escenario o pulsa **Importar pedidos** en la barra flotante de la esquina superior derecha del mapa. El panel de pedidos muestra el próximo límite de entrega y los vehículos disponibles. El lote usa todos los pedidos pendientes por defecto. La búsqueda y el filtro por país ayudan a localizarlos. Usa **Personalizar lote** para calcular un lote específico.
2. Si quieres cambiar los ajustes, abre **Objetivo y vehículo**. Con **Menos camiones y entregas más tempranas**, primero se busca reducir la flota y después se intenta acortar el tiempo medio hasta la entrega con esa flota. En **Opciones avanzadas** puedes ajustar el tiempo de cálculo. Pulsa **Listo** y después **Calcular rutas**. La vista general muestra el orden de paradas. Selecciona un viaje para cargar su trazado por carretera y ver las horas previstas. Las marcas **P** y **D** indican respectivamente una pausa corta y un descanso diario. Su posición sobre la carretera es estimada y sirve para la simulación académica.
3. Guarda el resultado válido y ábrelo desde **Planes**. El historial muestra la fecha, el objetivo, los camiones y el tiempo medio desde que los pedidos están listos hasta que se entregan. Puedes buscar por objetivo, escenario, número o método y filtrar por fechas. La comparación de planes del mismo lote indica cuántas horas antes o después entrega cada plan respecto al seleccionado. **Ver plan** abre los viajes, con su conductor, matrícula y velocidad estimada. Mientras se carga el trazado se indica el estado de la consulta. Si falta algún tramo, puedes volver a intentar cargarlo. En pantallas estrechas, los botones al pie del mapa abren y cierran los paneles. Desde el detalle también puedes confirmar **Eliminar plan** para borrar sus rutas y paradas y conservar los pedidos.

En **Pedidos** puedes cambiar el escenario, filtrar los pedidos y recorrer la lista por páginas. Pulsa **Ver** para consultar los productos y sus cantidades, la fecha en que el pedido está listo y su límite de entrega. También puedes importar un Excel con la plantilla o crear un pedido de forma manual.

En **Datos** puedes consultar los catálogos paginados de clientes, productos y destinos, con el total de resultados de cada búsqueda. Los destinos muestran su país y los productos su vida útil. Usa **Copiar** para llevar el código del catálogo a la plantilla de Excel.

Las coordenadas se usan para la simulación académica. La accesibilidad física de cada destino en tráiler queda fuera de esta simulación. El mapa base de OpenStreetMap se carga por internet.

## Prototipo anterior (Streamlit)

```bash
.venv/Scripts/streamlit run app.py      # abre http://localhost:8501
```

RoutePulse usa una barra superior con acceso directo a Inicio, Red, Planificación y Comparar. Abre **Datos** para gestionar los pedidos o importar Excel, y **Más** para acceder a la simulación, la flota, los parámetros o la apariencia. El tema y la tipografía Inter se definen en `.streamlit/config.toml`. Los componentes comunes están en `interfaz/estilo.py` e `interfaz/tema.css`.

| Sección | Página | Qué hace |
| --- | --- | --- |
| Operación | Inicio | Centro de operaciones con indicadores y un mapa vinculado a la lista de pedidos. Busca por pedido, cliente o destino, selecciona un pedido para localizarlo o pulsa un punto del mapa para ver sus pedidos. «Ver red de distribución» acerca el mapa al área de Mataró, y «Ir al mapa» abre la vista sin animación |
| | Mapa de la red | Destinos de España, Portugal y Andorra. Al elegir un viaje se resalta su ruta y se muestran los pedidos, la llegada prevista y el margen hasta el límite actual de cada entrega |
| | Simulación | Eliges una planificación y un viaje, y el camión se mueve por el mapa. Muestra conductor, matrícula, estado (conduciendo, pausa, descanso diario, descarga), velocidad, km, horas al volante del día y seguidas, carga a bordo, próxima parada, pausas y descansos en el mapa y una línea de tiempo en la que se puede hacer clic. Debajo, qué transporta (familias y régimen de temperatura) y el itinerario con el margen de cada entrega |
| Planificación | Planificar rutas | Configura el lote y el objetivo junto al mapa de los pedidos seleccionados. Antes de guardar, revisa la cobertura, las sobrecargas, las cargas anticipadas y las entregas fuera de plazo, además del resultado de la optimización y la inversión estimada. Una vez guardado el plan, abre un viaje concreto en el mapa o en la simulación |
| | Comparar escenarios | Filtra por escenario y lote exacto de pedidos guardados. Muestra los pedidos del lote, compara coste, camiones, CO2 y ocupación, y abre un viaje concreto en el mapa o en la simulación |
| Datos | Pedidos | Pedidos con sus fechas de fabricación, caducidad, límite de entrega y horas de reparto, con filtros y búsqueda |
| | Nuevo pedido | Alta de un pedido con sus líneas |
| | Importar pedidos | Descarga la plantilla Excel, revisa las incidencias por hoja, fila y campo, y confirma el lote en un escenario |
| | Productos y destinos | Catálogo de productos por régimen de temperatura y caducidad, y destinos con horario y distancia a Mataró |
| | Flota y conductores | Camiones y conductores, y los viajes, horas y km de cada uno en una planificación |
| Configuración | Parámetros | Coste por km de cada camión desglosado, parámetros del sistema y precios de combustible |

Los mapas cargan MapLibre y Leaflet, el mapa base de OpenStreetMap, el relieve (Terrain Tiles de AWS y sombreado de Esri) y la tipografía desde internet.

`database/05_flota_conductores.sql` (generado con `tools/generar_flota.py`) carga 70 camiones y 60 conductores **ficticios**. Al guardar una planificación, cada viaje recibe un camión del tipo elegido y un conductor que haya descansado 11 h desde su viaje anterior.

### Importar pedidos desde Excel

1. Abre **Datos → Importar pedidos** y descarga la plantilla `.xlsx`. Completa **Pedidos** y **Líneas** con la misma referencia para cada pedido en ambas hojas. Sustituye la fila de ejemplo y conserva las cabeceras. En la aplicación puedes buscar los códigos de cliente, destino y producto.
2. Selecciona el escenario de destino, sube el Excel y pulsa **Validar archivo**. Corrige las incidencias indicadas y vuelve a cargar el archivo. La aplicación comprueba los datos obligatorios, los códigos del catálogo, las referencias repetidas, las cantidades y que cada pedido quepa completo en un vehículo.
3. Pulsa **Confirmar importación**. El lote se guarda completo en una transacción y la aplicación muestra la relación entre las referencias del Excel y los pedidos creados. La misma referencia solo se puede importar una vez por escenario. Pulsa **Planificar este escenario** para incluir los nuevos pedidos en el lote pendiente.

Los destinos sin una matriz completa pueden hacer que el planificador use distancias estimadas.

## Regenerar los scripts

Los scripts SQL generados indican el comando en su cabecera. El pipeline comprueba que los scripts 01, 03 y 05 se regeneran sin cambios.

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
