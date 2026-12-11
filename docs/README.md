# Documentación

Aquí se guardan las versiones exportadas de la memoria del proyecto (Markdown, Word o PDF) en cada entrega.

La memoria sigue los entregables del enunciado: requisitos, casos de uso, arquitectura, especificaciones técnicas, pruebas, análisis de rendimiento y manual de usuario.

La [prueba de carga de 500 pedidos](prueba_carga_500_pedidos.md) reúne el procedimiento y los resultados para el apartado de pruebas y rendimiento.

## Memoria en Word

`Proyecto 1 - Documentacion (estilo Stucom).docx` es la última versión de la memoria, con el formato de las memorias de Stucom: portada con el equipo, índice, cabecera con el logo de Stucom y el curso, títulos subrayados, cada apartado en una página nueva salvo que la anterior quede medio vacía, y número de página.

Para generarla, exporta el documento de Claude Docs a Word (`export.docx`) y, con Word instalado, ejecuta:

```
python tools/estilo_stucom.py export.docx "docs/Proyecto 1 - Documentacion (estilo Stucom).docx"
```

Si se edita el Word a mano, `tools/redistribuir_paginas.ps1` vuelve a repartir las páginas sin tocar el texto:

```
powershell -File tools/redistribuir_paginas.ps1 -Docx "docs/Proyecto 1 - Documentacion (estilo Stucom).docx"
```
