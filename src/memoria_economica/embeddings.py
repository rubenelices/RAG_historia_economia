"""Conversión de texto en vectores (embeddings).

El mismo modelo se usa al indexar los documentos y al vectorizar la pregunta:
si fueran modelos distintos, los vectores no serían comparables.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
CONFIG = RAIZ / "config" / "recuperacion.json"


def leer_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def cargar_modelo(nombre=None):
    """Carga el modelo una sola vez por proceso.

    Con `solo_local` el modelo se lee de la caché del disco y nunca se consulta
    Hugging Face: en tiempo de consulta no puede haber llamadas a internet.
    """
    from sentence_transformers import SentenceTransformer

    config = leer_config()
    return SentenceTransformer(
        nombre or config["modelo_embeddings"],
        local_files_only=config.get("solo_local", True),
    )


def vectorizar(textos, modelo=None, lote=32):
    """Devuelve una matriz (n_textos, dimensión) en float32 con filas de norma 1.

    Al normalizar, el producto escalar entre dos filas es su similitud coseno.
    """
    if isinstance(textos, str):
        textos = [textos]
    vectores = cargar_modelo(modelo).encode(
        list(textos),
        batch_size=lote,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=len(textos) > 256,
    )
    return vectores.astype(np.float32)


def similitud(a, b):
    """Similitud coseno entre todas las filas de `a` y todas las de `b`."""
    return np.asarray(a) @ np.asarray(b).T
