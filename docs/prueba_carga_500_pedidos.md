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

La mejor flota factible hallada fue de 19 vehículos, con una cota inferior de dos. La inversión estimada para esa flota completa es de 3.610.000 €, a 190.000 € por vehículo. La validación con la red viaria del escenario transfronterizo queda pendiente.
