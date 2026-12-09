# Documentación

Aquí se guardan las versiones exportadas de la memoria del proyecto (Markdown, Word o PDF) en cada entrega.

La memoria sigue los entregables del enunciado: requisitos, casos de uso, arquitectura, especificaciones técnicas, pruebas, análisis de rendimiento y manual de usuario.

La [prueba de carga de 500 pedidos](prueba_carga_500_pedidos.md) reúne el procedimiento y los resultados para el apartado de pruebas y rendimiento.

## Exportar la memoria a Word

1. En Claude Docs, exportar el documento a Word.
2. Añadir la portada (Claude Docs no tiene saltos de página), que además pone la página en A4:

   ```
   python tools/portada_docx.py export.docx "docs/Proyecto 1 - Documentacion.docx"
   ```

`Proyecto 1 - Documentacion.docx` es la última versión exportada.

## Versión con el estilo de Stucom

`Proyecto 1 - Documentacion (estilo Stucom).docx` es la misma memoria con el formato de las memorias de Stucom: portada con el equipo, índice, cabecera con el logo de Stucom y el curso, títulos subrayados, cada apartado en una página nueva salvo que la anterior quede medio vacía, y número de página. Se genera con Word instalado, desde la misma exportación:

```
python tools/estilo_stucom.py export.docx "docs/Proyecto 1 - Documentacion (estilo Stucom).docx"
```

Si se edita el Word a mano, `tools/redistribuir_paginas.ps1` vuelve a repartir las páginas sin tocar el texto:

```
powershell -File tools/redistribuir_paginas.ps1 -Docx "docs/Proyecto 1 - Documentacion (estilo Stucom).docx"
```
