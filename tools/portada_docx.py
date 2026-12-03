"""Añade la portada a la memoria exportada a Word desde Claude Docs.

Claude Docs no tiene saltos de página, así que la portada se añade después de exportar:

    python tools/portada_docx.py export.docx "docs/Proyecto 1 - Documentacion.docx"

Además pone la página en A4, quita la línea «fecha · @autor» que hay bajo el título,
cambia la mención «@Mario» por el nombre completo y hace que el título empiece en
una página nueva, detrás de la portada.
"""

from __future__ import annotations

import re
import sys
import zipfile
from xml.sax.saxutils import escape

AZUL, GRIS = "1F3864", "595959"
FECHA = "3 de diciembre de 2026"
EQUIPO = ("Mario Pérez", "Olalla Sánchez Bernad", "Yixin Huang")


def parrafo(texto: str = "", tam: int = 12, negrita: bool = False, color: str | None = None,
            antes: int = 0, despues: int = 0, mayus: bool = False) -> str:
    """Párrafo centrado en OOXML; tam en puntos y espacios antes/después en puntos."""
    rpr = f'<w:sz w:val="{tam * 2}"/><w:szCs w:val="{tam * 2}"/>'
    rpr += "<w:b/>" if negrita else ""
    rpr += f'<w:color w:val="{color}"/>' if color else ""
    rpr += "<w:caps/>" if mayus else ""
    run = f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(texto)}</w:t></w:r>' if texto else ""
    return (f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="{antes * 20}" w:after="{despues * 20}"/>'
            f"</w:pPr>{run}</w:p>")


def linea(despues: int = 0) -> str:
    """Párrafo vacío con una línea azul debajo."""
    return (f'<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="12" w:space="1" w:color="{AZUL}"/></w:pBdr>'
            f'<w:spacing w:after="{despues * 20}"/></w:pPr></w:p>')


def portada() -> str:
    """Contenido de la portada: máster, título, subtítulo, equipo y fecha."""
    return "".join([
        parrafo("Máster de FP en Inteligencia Artificial y Big Data", 14, True, AZUL, antes=10),
        parrafo("Stucom · Curso 2026-2027", 12, color=GRIS, despues=90),
        parrafo("Proyecto 1", 16, color=GRIS, mayus=True, despues=6),
        linea(despues=12),
        parrafo("Plataforma de Distribución de", 28, True, AZUL),
        parrafo("Mercancías Perecederas", 28, True, AZUL, despues=12),
        linea(despues=12),
        parrafo("Memoria técnica del prototipo de IA", 15, color=GRIS, despues=4),
        parrafo("Rutas de reparto y flota mínima para IA DELIVERY SL (Mataró, Barcelona)", 12, color=GRIS,
                despues=110),
        parrafo("Equipo", 13, True, AZUL, despues=6),
        *(parrafo(nombre, 13, despues=2) for nombre in EQUIPO[:-1]),
        parrafo(EQUIPO[-1], 13, despues=90),
        parrafo(FECHA, 12, color=GRIS),
    ])


def anadir_portada(xml: str) -> str:
    """Devuelve el document.xml con la portada y los ajustes de la exportación."""
    # Línea «Nov 25, 2026 · @Mario» que Claude Docs pone bajo el título
    xml = re.sub(r'<w:p><w:pPr></w:pPr><w:r><w:t xml:space="preserve">[A-Z][a-z]{2} \d{1,2}, \d{4}</w:t></w:r>'
                 r".*?</w:p>", "", xml, count=1)
    xml = xml.replace('<w:t xml:space="preserve">@Mario</w:t>', '<w:t xml:space="preserve">Mario Pérez</w:t>')
    xml = re.sub(r'<w:pgSz w:w="\d+" w:h="\d+"/>', '<w:pgSz w:w="11906" w:h="16838"/>', xml)   # A4
    xml = xml.replace('<w:pStyle w:val="Heading1"/>', '<w:pStyle w:val="Heading1"/><w:pageBreakBefore/>', 1)
    return xml.replace("<w:body>", "<w:body>" + portada(), 1)


def main(entrada: str, salida: str) -> None:
    with zipfile.ZipFile(entrada) as zin:
        partes = {nombre: zin.read(nombre) for nombre in zin.namelist()}
    partes["word/document.xml"] = anadir_portada(partes["word/document.xml"].decode("utf-8")).encode("utf-8")
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zout:
        for nombre, datos in partes.items():
            zout.writestr(nombre, datos)
    print(f"Portada añadida: {salida}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
