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


PARCIAL = RAIZ / "data" / "processed" / "indice_parcial"
BLOQUE = 1000    # fragmentos por bloque: cada bloque terminado se guarda en disco
LOTE = 16        # fragmentos a la vez en la GPU: con modelos grandes, lotes pequeños para no agotar la memoria


CACHE = RAIZ / "data" / "processed" / "indice" / "cache_vectores.npz"


def huella_texto(texto):
    import hashlib
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:20]


def leer_cache(modelo):
    """Vectores ya calculados, por huella del texto. Si el modelo cambió, no sirven."""
    import numpy as np

    if not CACHE.exists():
        return {}
    datos = np.load(CACHE, allow_pickle=False)
    if str(datos["modelo"]) != modelo:
        return {}
    return dict(zip(datos["huellas"].tolist(), datos["vectores"]))


def guardar_cache(modelo, huellas, vectores):
    import numpy as np

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez(CACHE, modelo=np.array(modelo), huellas=np.array(huellas), vectores=vectores)


def vectorizar_por_bloques(textos):
    """Vectoriza solo los textos nuevos y reutiliza los ya calculados (caché por huella del texto).

    Al añadir fuentes, los fragmentos de siempre no se recalculan: solo los nuevos.
    Los nuevos se procesan por bloques que se guardan en disco: si el proceso se
    corta, al repetirlo sigue donde iba.
    """
    import numpy as np

    from memoria_economica.embeddings import leer_config

    modelo = leer_config()["modelo_embeddings"]
    huellas = [huella_texto(t) for t in textos]
    cache = leer_cache(modelo)
    pendientes = sorted({h: t for h, t in zip(huellas, textos) if h not in cache}.items())
    print(f"  {len(textos) - sum(h not in cache for h in huellas)} fragmentos reutilizados, {len(pendientes)} por vectorizar", flush=True)

    firma = huella_texto(modelo + "|" + "".join(h for h, _ in pendientes))[:12]
    PARCIAL.mkdir(parents=True, exist_ok=True)
    for n, desde in enumerate(range(0, len(pendientes), BLOQUE)):
        ruta = PARCIAL / f"{firma}_{n:03d}.npy"
        lote = pendientes[desde:desde + BLOQUE]
        if ruta.exists():
            bloque = np.load(ruta)
        else:
            t = time.perf_counter()
            bloque = vectorizar([texto for _, texto in lote], lote=LOTE)
            np.save(ruta, bloque)
            print(f"  bloque {n + 1}/{-(-len(pendientes) // BLOQUE)} en {time.perf_counter() - t:.0f} s", flush=True)
            try:
                import torch
                if torch.backends.mps.is_available():
                    torch.mps.empty_cache()     # libera la memoria de la GPU entre bloques
            except ImportError:
                pass
        cache.update({h: v for (h, _), v in zip(lote, bloque)})
    vectores = np.vstack([cache[h] for h in huellas]).astype(np.float32)
    guardar_cache(modelo, huellas, vectores)
    for ruta in PARCIAL.glob(f"{firma}_*.npy"):
        ruta.unlink()
    return vectores


def main():
    con = sqlite3.connect(CORPUS)
    filas = con.execute("SELECT fragmento_id, texto_indexado FROM fragmentos ORDER BY fragmento_id").fetchall()
    con.close()
    # la posición en FAISS debe coincidir con fragmento_id
    assert [i for i, _ in filas] == list(range(len(filas))), "fragmento_id no es correlativo desde 0"

    inicio = time.perf_counter()
    vectores = vectorizar_por_bloques([t for _, t in filas])
    print(f"{len(filas)} fragmentos vectorizados en {time.perf_counter() - inicio:.0f} s → {vectores.shape}")

    indice = construir(vectores)
    guardar(indice)
    print(f"Índice guardado en {FICHERO.relative_to(RAIZ)} ({FICHERO.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
