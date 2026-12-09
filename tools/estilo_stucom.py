"""Genera la copia de la memoria con el estilo de Stucom (como la memoria de EasyTeeth).

Parte de la exportación a Word de Claude Docs:
  1. quita el título y la línea «fecha · @autor» (los pone la portada),
  2. sube un nivel los títulos (secciones = Título 1, apartados = Título 2),
  3. pone la página en A4,
  4. llama a tools/estilo_stucom.ps1, que con Word añade la portada, el índice,
     la cabecera con la S de Stucom, el número de página, los saltos de página
     por apartado y los espacios.

Uso (Windows con Word instalado):
  python tools/estilo_stucom.py export.docx "docs/Proyecto 1 - Documentacion (estilo Stucom).docx"
"""
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
RAIZ = TOOLS.parent


def preparar(entrada: Path, salida: Path) -> None:
    with zipfile.ZipFile(entrada) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    xml = partes["word/document.xml"].decode("utf-8")
    xml = re.sub(r'<w:p><w:pPr><w:pStyle w:val="Heading1"/>.*?</w:p>', "", xml, count=1)
    xml = re.sub(r'<w:p><w:pPr></w:pPr><w:r><w:t xml:space="preserve">[A-Z][a-z]{2} \d{1,2}, \d{4}</w:t></w:r>.*?</w:p>',
                 "", xml, count=1)
    xml = xml.replace('<w:t xml:space="preserve">@Mario</w:t>', '<w:t xml:space="preserve">Mario Pérez</w:t>')
    for a, b in (("Heading2", "Heading1"), ("Heading3", "Heading2"), ("Heading4", "Heading3")):
        xml = xml.replace(f'<w:pStyle w:val="{a}"/>', f'<w:pStyle w:val="{b}"/>')
    xml = re.sub(r'<w:pgSz w:w="\d+" w:h="\d+"/>', '<w:pgSz w:w="11906" w:h="16838"/>', xml)
    partes["word/document.xml"] = xml.encode("utf-8")
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zout:
        for n, b in partes.items():
            zout.writestr(n, b)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    entrada, salida = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "base.docx"
        preparar(entrada, base)
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(TOOLS / "estilo_stucom.ps1"), "-Base", str(base), "-Salida", str(salida),
                        "-LogoStucom", str(TOOLS / "logo_stucom.png"),
                        "-LogoProyecto", str(RAIZ / "interfaz" / "marca.svg")], check=True)
    # Quita los saltos que dejan páginas medio vacías (también sirve sobre un Word editado a mano)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(TOOLS / "redistribuir_paginas.ps1"), "-Docx", str(salida)], check=True)


if __name__ == "__main__":
    main()
