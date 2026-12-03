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
