# Prueba de carga de 500 pedidos

El escenario del enunciado se representa con 500 pedidos pendientes al mismo tiempo, 100 líneas por pedido de media y un máximo de 500 unidades por línea. Se compara el dimensionamiento de una flota homogénea de tráileres frigoríficos de 40 t, con capacidad de 33.000 unidades por viaje.

## Ejecución

Desde la raíz del repositorio, con las dependencias instaladas y una base `BDIADelivery` inicializada. La conexión usa las mismas variables `BDIA_*` que el optimizador.

```bash
python -m tools.probar_carga_500_pedidos --segundos 120 --salida resultados_500_pedidos.json
```

La prueba usa el catálogo y los pedidos pendientes del escenario 1 para generar en memoria los pedidos sintéticos con la semilla 50040. Si todos los pedidos de partida tienen la misma fecha, la generación reparte su entrada a lo largo de un intervalo de unas dos semanas. La fecha de disponibilidad y el plazo se calculan con la producción sincronizada (`CaducidadModoEnunciado = 0`) y el margen de seguridad configurado. La prueba accede a la base mediante una transacción de solo lectura.

El informe guarda la huella de los pedidos sintéticos, la cobertura por país, el uso de la matriz de carretera y las comprobaciones de cada solución. Los destinos, el modelo de carretera y los costes dependen de la base conectada. La búsqueda con límite de tiempo puede producir resultados distintos al repetir la prueba.

## Resultados del 3 de diciembre de 2026

La ejecución de referencia se hizo con el código de `b58fa16`, a partir de la muestra local de 133 pedidos. Se generaron 500 pedidos y 50.000 líneas, con un máximo de 499 unidades por línea. Los pedidos estaban pendientes el 25 de noviembre a las 17:26 y estuvieron listos a lo largo de 14 fechas. La muestra cubrió 120 destinos españoles y utilizó distancias y tiempos estimados. [Informe original en JSON](../analysis/resultados_500_pedidos_2026-12-03.json)

| Algoritmo | Vehículos | Viajes | Distancia estimada | Coste de reparto | Tiempo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Envío directo | 60 | 500 | 696.437,54 km | 1.013.422,05 € | 0,10 s |
| Clarke–Wright | 21 | 77 | 118.398,60 km | 176.560,73 € | 0,20 s |
| `flota` | **19** | **77** | **118.398,60 km** | **176.560,73 €** | **120,58 s** |

El plan de 19 vehículos cubrió los 500 pedidos sin duplicados, sobrecargas, cargas previas a la disponibilidad, solapamientos ni entregas tardías. La holgura mínima fue de 86,71 minutos y la asignación utilizó 25 conductores de prueba. En el envío directo, 73 viajes quedaron sin conductor con el personal de prueba disponible.

Al repetir la prueba con el script del repositorio se obtuvo la misma huella, el mismo número de vehículos y viajes y el mismo coste de reparto con `flota`. La nueva ordenación horaria dejó una holgura mínima de 135,26 minutos.

La mejor flota factible hallada fue de 19 vehículos, con una cota inferior de dos. La inversión estimada para esa flota completa es de 3.610.000 €, a 190.000 € por vehículo.

## Aceptación transfronteriza

En un escenario posterior de 500 pedidos (455 en España, 24 en Portugal y 21 en Andorra), la matriz OSRM del repositorio cubrió todos los tramos necesarios. El algoritmo `flota` encontró un plan factible de 16 vehículos y 79 viajes, con todas las entregas dentro de plazo y una cota inferior de dos vehículos.

El simulador usa coordenadas generadas aleatoriamente y estima los tiempos de los camiones a partir de rutas de turismo de OSRM. La aceptación se limitó a validar la planificación en memoria. El acceso físico de los tráileres y el guardado y la reproducción del plan en Streamlit quedan fuera del alcance de esta prueba.

### Repetición y presupuesto de adquisición

La repetición del 3 de diciembre de 2026 usó los mismos pedidos, con la misma huella SHA-256, y la matriz OSRM versionada. Los 14.280 tramos dirigidos necesarios estaban disponibles. [Informe de la repetición en JSON](../analysis/resultados_transfronterizos_repeticion_2026-12-03.json)

| Algoritmo | Vehículos | Viajes | Coste de reparto | Tiempo de cálculo | Viajes sin conductor |
| --- | ---: | ---: | ---: | ---: | ---: |
| Envío directo | 53 | 500 | 987.384,79 € | 0,05 s | 43 |
| Clarke–Wright | 19 | 79 | 183.551,91 € | 0,15 s | 0 |
| `flota` | **16** | **79** | **183.551,91 €** | **120,89 s** | **0** |

Se reprodujo el plan de 16 vehículos y 79 viajes, con 124.908,60 km, 22 conductores de prueba y una holgura mínima de 28,73 minutos. El plan entregó cada pedido completo una vez, sin sobrecargas, cargas anticipadas, solapamientos ni retrasos. Con un presupuesto de búsqueda de 120 segundos, el mínimo de vehículos quedó entre 2 y 16.

Para el presupuesto del simulador se toma como referencia una **flota de 16 tráileres de 40 t**. A 190.000 € por vehículo, adquirir la flota completa supone **3.040.000 €**, 570.000 € menos que adquirir los 19 vehículos del plan Clarke–Wright, con el mismo coste de reparto en esta muestra. Si ya hubiera 10 vehículos equivalentes disponibles, adquirir los 6 adicionales supondría 1.140.000 €. Los 10 vehículos incluidos en los datos de ejemplo son ficticios. El coste de reparto corresponde a los 500 pedidos de la prueba e incluye el coste fijo imputado por kilómetro.

## Comparación con externalizar

Los dos informes JSON incluyen el coste de externalizar los mismos 500 pedidos con la tarifa del transportista (`outsourcing_cost`):

| Prueba | Externalizar | Plan de flota | Diferencia | Envío directo |
| --- | ---: | ---: | ---: | ---: |
| 500 pedidos en España | 704.204,72 € | 176.560,73 € | 75 % menos | 1.013.422,05 € |
| 500 pedidos en España, Portugal y Andorra | 708.489,39 € | 183.551,91 € | 74 % menos | 987.384,79 € |

El envío directo con camiones propios, un viaje por pedido, cuesta más que externalizar: la flota propia es rentable porque agrupa los pedidos en viajes. En la prueba transfronteriza, 7 viajes del plan de flota entregan en Portugal y 5 en Andorra.

## Repetir la aceptación transfronteriza sin base de datos

`tools/aceptacion_transfronteriza.py`, preparado por Yixin Huang, carga en memoria los datos de los scripts SQL versionados (01, 03 y 07), genera los mismos 500 pedidos con la semilla 50040 y comprueba que la matriz OSRM cubre todos los tramos antes de planificar. No necesita MySQL. Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -B -m tools.aceptacion_transfronteriza resultados.json
```

El script devuelve un código de error si el plan de flota tiene algún error de entrega o algún viaje sin conductor.

Repetida el 9 de diciembre de 2026 con el código actual, da la misma huella de pedidos y el mismo plan de flota: 16 tráileres, 79 viajes y 183.551,91 €, sin errores de entrega ni viajes sin conductor. La holgura mínima baja a 6,19 minutos y el envío directo deja 102 viajes sin conductor, frente a 43, porque la asignación de conductores aplica ahora los límites semanales de conducción.
