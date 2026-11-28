"""Trocea los documentos del inventario y guarda los fragmentos en SQLite.

Para cada documento (enciclopédico, institucional, primario o académico) elige
el mejor texto disponible:
    1. el OCR de data/raw/documentos/ocr/, si el PDF estaba escaneado;
    2. el texto del PDF extraído con pypdf, con marcas [página N];
    3. el TXT ya extraído (Wikipedia y páginas HTML).

Resultado, data/processed/corpus.db:

    documentos(documento_id PK, titulo, autor, tipo, idioma, hito, fecha, url,
               licencia, ruta_original, ruta_texto, extraccion, sha256, n_palabras)
    fragmentos(fragmento_id PK, documento_id → documentos, orden, seccion,
               pagina_inicio, pagina_fin, palabra_inicio, n_palabras,
               texto, texto_indexado)

`fragmento_id` empieza en 0 y es correlativo: será la posición del vector en
el índice FAISS. `texto` es lo que verá el LLM; `texto_indexado` lleva además
el título y la sección y es lo que se vectoriza.

Uso:
    python scripts/fragmentar.py
"""

import json
import re
import sqlite3
import sys

from pypdf import PdfReader

from inventario import RAIZ, leer_inventario

sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.fragmentos import (  # noqa: E402
    palabras_con_posicion,
    texto_para_indexar,
    trocear,
)

BASE = RAIZ / "data" / "processed" / "corpus.db"
TIPOS_DOCUMENTO = {"enciclopedico", "institucional", "primario", "academico"}

ESQUEMA = """
CREATE TABLE documentos (
    documento_id TEXT PRIMARY KEY, titulo TEXT, autor TEXT, tipo TEXT, idioma TEXT,
    hito TEXT, fecha TEXT, url TEXT, licencia TEXT, ruta_original TEXT,
    ruta_texto TEXT, extraccion TEXT, sha256 TEXT, n_palabras INTEGER
);
CREATE TABLE fragmentos (
    fragmento_id INTEGER PRIMARY KEY,
    documento_id TEXT NOT NULL REFERENCES documentos,
    orden INTEGER, seccion TEXT, pagina_inicio INTEGER, pagina_fin INTEGER,
    palabra_inicio INTEGER, n_palabras INTEGER, texto TEXT, texto_indexado TEXT
);
CREATE INDEX fragmentos_documento ON fragmentos(documento_id, orden);
"""


def nota(fila, campo):
    """Saca «Hito: x.» o «Idioma: x.» del campo notas del inventario."""
    m = re.search(rf"{campo}: ([\w-]+)", fila["notas"])
    return m.group(1) if m else None


def texto_de_pdf(ruta):
    """Texto de un PDF con marcas [página N] y sin cortes de palabra a final de línea."""
    paginas = []
    for n, pagina in enumerate(PdfReader(ruta).pages, start=1):
        texto = pagina.extract_text() or ""
        # eco-\nnomía o eco -\nnomía → economía
        texto = re.sub(r"(\w) ?-[ \t]*\n[ \t]*(\w)", r"\1\2", texto)
        paginas.append(f"[página {n}]\n{texto}")
    return "\n".join(paginas)


def leer_documento(fila, hito):
    """Devuelve (texto, ruta_del_texto, método de extracción)."""
    original = RAIZ / fila["ruta"]
    ocr = RAIZ / "data" / "raw" / "documentos" / "ocr" / hito / f"{fila['id']}.txt"
    if ocr.exists():
        return ocr.read_text(encoding="utf-8"), ocr, "ocr"
    if original.suffix == ".pdf":
        return texto_de_pdf(original), original, "pdf"
    return original.read_text(encoding="utf-8"), original, "txt"


def main():
    parametros = json.loads((RAIZ / "config" / "recuperacion.json").read_text())["fragmentos"]
    filas = [f for f in leer_inventario().values() if f["tipo"] in TIPOS_DOCUMENTO]

    temporal = BASE.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)
    con = sqlite3.connect(temporal)
    con.executescript(ESQUEMA)

    siguiente_id = 0
    for fila in sorted(filas, key=lambda f: f["id"]):
        hito = nota(fila, "Hito")
        idioma = nota(fila, "Idioma") or ("es" if fila["tipo"] == "enciclopedico" else None)
        texto, ruta_texto, extraccion = leer_documento(fila, hito)
        palabras = palabras_con_posicion(texto)
        fragmentos = trocear(
            palabras,
            ventana=parametros["ventana_palabras"],
            paso=parametros["paso_palabras"],
            minimo=parametros["minimo_palabras"],
        )
        con.execute(
            "INSERT INTO documentos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fila["id"], fila["titulo"], fila["autor_institucion"], fila["tipo"], idioma,
             hito, fila["periodo"] or None, fila["url"], fila["licencia"], fila["ruta"],
             str(ruta_texto.relative_to(RAIZ)), extraccion, fila["sha256"], len(palabras)),
        )
        con.executemany(
            "INSERT INTO fragmentos VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(siguiente_id + f.orden, fila["id"], f.orden, f.seccion, f.pagina_inicio,
              f.pagina_fin, f.palabra_inicio, f.n_palabras, f.texto,
              texto_para_indexar(fila["titulo"], f)) for f in fragmentos],
        )
        siguiente_id += len(fragmentos)
        print(f"{len(fragmentos):5} fragmentos  {extraccion:3}  {fila['id']}")

    con.commit()
    con.close()
    temporal.replace(BASE)
    print(f"\n{len(filas)} documentos, {siguiente_id} fragmentos → {BASE.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
