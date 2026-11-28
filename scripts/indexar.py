"""Vectoriza los fragmentos de corpus.db y construye el índice FAISS.

Lee `texto_indexado` (título · sección: texto) en orden de `fragmento_id`,
lo convierte en vectores con el modelo de config/recuperacion.json y guarda:

    data/processed/indice/fragmentos.faiss   vectores (IndexFlatIP, búsqueda exacta)
    data/processed/indice/fragmentos.json    modelo, dimensión, nº de vectores y
                                             huella de corpus.db con que se generó

Se ejecuta en la ingesta, nunca al responder. Hay que repetirlo si cambia el
modelo de embeddings o se vuelve a trocear el corpus.

Uso:
    python scripts/indexar.py
"""

import sqlite3
import sys
import time

from inventario import RAIZ

sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.embeddings import vectorizar  # noqa: E402
from memoria_economica.indice import CORPUS, FICHERO, construir, guardar  # noqa: E402


def main():
    con = sqlite3.connect(CORPUS)
    filas = con.execute("SELECT fragmento_id, texto_indexado FROM fragmentos ORDER BY fragmento_id").fetchall()
    con.close()
    # la posición en FAISS debe coincidir con fragmento_id
    assert [i for i, _ in filas] == list(range(len(filas))), "fragmento_id no es correlativo desde 0"

    inicio = time.perf_counter()
    vectores = vectorizar([t for _, t in filas], lote=64)
    print(f"{len(filas)} fragmentos vectorizados en {time.perf_counter() - inicio:.0f} s → {vectores.shape}")

    indice = construir(vectores)
    guardar(indice)
    print(f"Índice guardado en {FICHERO.relative_to(RAIZ)} ({FICHERO.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
