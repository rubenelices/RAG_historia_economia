"""Descarga los documentos de config/documentos.json y registra su procedencia.

- PDF: se guardan tal cual en data/raw/documentos/pdf/<hito>/<id>.pdf
- HTML (ensayos, discursos, ruedas de prensa): se guarda el original en
  data/raw/documentos/html/<hito>/<id>.html y el texto principal extraído en
  data/raw/documentos/txt/<hito>/<id>.txt, que es lo que se indexa.

Cada documento se anota en data/fuentes.csv con URL, fecha de descarga,
licencia, tipo de fuente y huella SHA-256 del fichero original.

Solo se usa en la fase de ingesta: la aplicación no descarga nada al responder.

Uso:
    python scripts/descargar_documentos.py            # descarga lo que falte
    python scripts/descargar_documentos.py --forzar   # vuelve a descargar todo
"""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from inventario import RAIZ, bajar, guardar_inventario, leer_inventario

CONFIG = RAIZ / "config" / "documentos.json"
DOCUMENTOS = RAIZ / "data" / "raw" / "documentos"
MIN_PALABRAS = 200

# Contenedor del texto principal en cada sitio; se prueba en orden.
SELECTORES = {
    "www.federalreservehistory.org": ["article", "main"],
    "millercenter.org": [".transcript-inner", ".presidential-speeches--body", "main"],
    "www.presidency.ucsb.edu": [".field-docs-content"],
    "www.ecb.europa.eu": ["main .section", "main"],
    "www.federalreserve.gov": ["#article", "#content", "main"],
    "avalon.law.yale.edu": ["body"],
}
RUIDO = ["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "button", "svg"]
# Menús propios de cada sitio que no usan etiquetas semánticas.
QUITAR = {
    "avalon.law.yale.edu": [".HeaderContainer", ".site-menu", ".page-menu", ".FooterContainer"],
}
# El texto se corta en la primera aparición de cualquiera de estas marcas (pies de página).
CORTAR_EN = {
    "www.federalreservehistory.org": ["See disclaimer and update policy", "Related Essays", "Related People",
                                      "Related Links", "Download PDF"],
    "www.federalreserve.gov": ["Return to top"],
}


def extraer_texto(html, url):
    """Devuelve el texto principal de una página HTML, con un párrafo por línea."""
    sitio = urlparse(url).netloc
    sopa = BeautifulSoup(html, "html.parser")
    for etiqueta in sopa(RUIDO):
        etiqueta.decompose()
    for selector in QUITAR.get(sitio, []):
        for nodo in sopa.select(selector):
            nodo.decompose()
    candidatos = SELECTORES.get(sitio, []) + ["article", "main", "body"]
    for selector in candidatos:
        nodo = sopa.select_one(selector)
        if nodo is None:
            continue
        lineas = (linea.strip() for linea in nodo.get_text("\n").splitlines())
        texto = "\n".join(linea for linea in lineas if linea)
        texto = re.sub(r"[ \t]+", " ", texto)
        posiciones = [texto.find(marca) for marca in CORTAR_EN.get(sitio, [])]
        posiciones = [p for p in posiciones if p > 0]
        if posiciones:
            texto = texto[:min(posiciones)].rstrip()
        if len(texto.split()) >= MIN_PALABRAS:
            return texto, selector
    raise ValueError("no se encontró el texto principal de la página")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forzar", action="store_true")
    parser.add_argument("--reextraer", action="store_true",
                        help="Vuelve a extraer el texto de los HTML ya guardados, sin descargar")
    args = parser.parse_args()

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    licencias = config["licencias"]
    inventario = leer_inventario()
    fallos = []

    for doc in config["documentos"]:
        es_pdf = doc["url"].lower().endswith(".pdf")
        if es_pdf:
            ruta = DOCUMENTOS / "pdf" / doc["hito"] / f'{doc["id"]}.pdf'
        else:
            ruta = DOCUMENTOS / "txt" / doc["hito"] / f'{doc["id"]}.txt'
            ruta_html = DOCUMENTOS / "html" / doc["hito"] / f'{doc["id"]}.html'
        relativa = ruta.relative_to(RAIZ).as_posix()
        if args.reextraer:
            if not es_pdf and ruta_html.exists():
                html = ruta_html.read_text(encoding="utf-8", errors="replace")
                texto, _ = extraer_texto(html, doc["url"])
                ruta.write_text(texto, encoding="utf-8")
                print(f"↻ reextraído {relativa} ({len(texto.split()):,} palabras)")
            continue
        if ruta.exists() and not args.forzar:
            print(f"· ya existe  {relativa}")
            continue

        try:
            original = bajar(doc["url"])
            if es_pdf:
                if not original.startswith(b"%PDF"):
                    raise ValueError("la respuesta no es un PDF")
                notas_extra = ""
            else:
                texto, selector = extraer_texto(original.decode("utf-8", "replace"), doc["url"])
                notas_extra = f' Texto extraído del HTML (selector «{selector}»); original en {ruta_html.relative_to(RAIZ).as_posix()}.'
        except Exception as error:
            fallos.append((doc["id"], error))
            print(f"✗ error      {doc['id']}: {error}")
            continue

        ruta.parent.mkdir(parents=True, exist_ok=True)
        if es_pdf:
            ruta.write_bytes(original)
            tamano = f"{len(original) / 1024:,.0f} KB"
        else:
            ruta_html.parent.mkdir(parents=True, exist_ok=True)
            ruta_html.write_bytes(original)
            ruta.write_text(texto, encoding="utf-8")
            tamano = f"{len(texto.split()):,} palabras"

        inventario[doc["id"]] = {
            "id": doc["id"],
            "titulo": doc["titulo"],
            "autor_institucion": doc["autor"],
            "tipo": doc["tipo"],
            "formato": "pdf" if es_pdf else "txt (desde html)",
            "periodo": doc["fecha"],
            "url": doc["url"],
            "fecha_descarga": date.today().isoformat(),
            "licencia": licencias[doc["licencia"]],
            "ruta": relativa,
            "sha256": hashlib.sha256(original).hexdigest(),
            "notas": f'Hito: {doc["hito"]}. Idioma: {doc["idioma"]}.{notas_extra}',
        }
        guardar_inventario(inventario)
        print(f"✓ descargado {relativa} ({tamano})")
        time.sleep(1)

    if fallos:
        print(f"\n{len(fallos)} documentos sin descargar.")
        sys.exit(1)


if __name__ == "__main__":
    main()
