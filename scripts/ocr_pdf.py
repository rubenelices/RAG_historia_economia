"""Reconocimiento óptico de caracteres (OCR) para los PDF escaneados.

Algunos documentos antiguos (working papers de los 80–90, el Informe Delors)
son imágenes escaneadas sin texto, o con una capa de texto ilegible. Este
script detecta esos PDF, los convierte en imágenes página a página
(pdftoppm, 300 ppp) y aplica tesseract. El resultado se guarda en
data/raw/documentos/ocr/<hito>/<id>.txt con una marca «[página N]» por página,
para que las citas puedan seguir indicando la página.

La ingesta usa el texto de OCR en lugar del PDF cuando existe. El PDF
original no se modifica.

Requisitos del sistema: poppler (pdftoppm) y tesseract con el idioma inglés.
    macOS: brew install poppler tesseract

Uso:
    python scripts/ocr_pdf.py                 # detecta y procesa los PDF sin texto útil
    python scripts/ocr_pdf.py --solo ID ...   # procesa solo esos documentos
"""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from pypdf import PdfReader

from inventario import RAIZ, guardar_inventario, leer_inventario

PDF = RAIZ / "data" / "raw" / "documentos" / "pdf"
OCR = RAIZ / "data" / "raw" / "documentos" / "ocr"
PALABRAS_COMUNES = {"the", "of", "and", "to", "in", "a", "is", "that", "for", "de", "la", "el", "en", "y", "que", "los"}


def calidad_texto(ruta):
    """Proporción de palabras comunes en la capa de texto: ~0 si está vacía o es ilegible."""
    palabras = []
    for pagina in PdfReader(ruta).pages:
        palabras += re.findall(r"[a-záéíóúñ]+", (pagina.extract_text() or "").lower())
    if len(palabras) < 200:
        return 0.0
    return sum(p in PALABRAS_COMUNES for p in palabras) / len(palabras)


def ocr(ruta, idioma="eng"):
    paginas = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "300", "-png", str(ruta), f"{tmp}/p"], check=True)
        for numero, imagen in enumerate(sorted(Path(tmp).glob("p-*.png")), 1):
            resultado = subprocess.run(
                ["tesseract", str(imagen), "stdout", "-l", idioma, "--psm", "1"],
                check=True, capture_output=True, text=True,
            )
            paginas.append(f"[página {numero}]\n{resultado.stdout.strip()}")
    return "\n\n".join(paginas)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--solo", nargs="*", help="Identificadores de documento")
    parser.add_argument("--umbral", type=float, default=0.15,
                        help="Proporción mínima de palabras comunes para considerar válido el texto del PDF")
    args = parser.parse_args()

    inventario = leer_inventario()
    for ruta in sorted(PDF.glob("*/*.pdf")):
        identificador = ruta.stem
        if args.solo and identificador not in args.solo:
            continue
        calidad = calidad_texto(ruta)
        if not args.solo and calidad >= args.umbral:
            continue
        destino = OCR / ruta.parent.name / f"{identificador}.txt"
        print(f"OCR {identificador} (calidad del texto original {calidad:.2f})…", flush=True)
        texto = ocr(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
        relativa = destino.relative_to(RAIZ).as_posix()
        if identificador in inventario:
            nota = inventario[identificador]["notas"].split(" Texto por OCR")[0]
            inventario[identificador]["notas"] = f"{nota} Texto por OCR (tesseract) en {relativa}."
            guardar_inventario(inventario)
        print(f"  → {relativa} ({len(texto.split()):,} palabras)")


if __name__ == "__main__":
    main()
