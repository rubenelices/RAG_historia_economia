"""Comprueba cuántos fragmentos superan el límite de tokens del modelo de embeddings.

El modelo recorta sin avisar todo lo que pase de `max_seq_length` (128 tokens
en paraphrase-multilingual-MiniLM-L12-v2): esas palabras están en el texto,
pero no influyen en el vector. Este script justifica el tamaño de ventana
elegido en config/recuperacion.json.

Uso:
    python scripts/medir_tokens.py
"""

import sqlite3
import sys

import numpy as np

from inventario import RAIZ

sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.embeddings import cargar_modelo  # noqa: E402


def main():
    modelo = cargar_modelo()
    limite, tokenizador = modelo.max_seq_length, modelo.tokenizer
    con = sqlite3.connect(RAIZ / "data" / "processed" / "corpus.db")
    filas = con.execute(
        "SELECT d.idioma, d.extraccion, f.texto_indexado "
        "FROM fragmentos f JOIN documentos d USING (documento_id)"
    ).fetchall()
    tokens = np.array([len(tokenizador(t)["input_ids"]) for _, _, t in filas])

    def linea(nombre, mascara):
        t = tokens[mascara]
        print(f"{nombre:8} {len(t):6} fragmentos  mediana {int(np.median(t)):3} tokens  "
              f"p95 {int(np.percentile(t, 95)):3}  recortados {(t > limite).mean():6.1%}")

    print(f"Límite del modelo: {limite} tokens\n")
    linea("total", np.ones(len(filas), bool))
    for campo, valores in ((0, ("es", "en")), (1, ("txt", "pdf", "ocr"))):
        for v in valores:
            linea(v, np.array([f[campo] == v for f in filas]))


if __name__ == "__main__":
    main()
