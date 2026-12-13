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
    modelo = SentenceTransformer(
        nombre or config["modelo_embeddings"],
        local_files_only=config.get("solo_local", True),
    )
    # Qwen3 admite 32.768 tokens, pero reservaría memoria para textos enormes: nuestros
    # trozos no pasan de ~470, así que con 512 no se corta ninguno y la memoria no se dispara.
    if config.get("max_tokens_embeddings"):
        modelo.max_seq_length = min(modelo.max_seq_length, config["max_tokens_embeddings"])
    return modelo


def vectorizar(textos, modelo=None, lote=32, consulta=False, clave_prompt="prompt_consulta"):
    """Devuelve una matriz (n_textos, dimensión) en float32 con filas de norma 1.

    Al normalizar, el producto escalar entre dos filas es su similitud coseno.
    Con `consulta=True` (la pregunta del usuario, no un fragmento) se antepone la
    instrucción `prompt_consulta` de config/recuperacion.json: modelos como
    Qwen3-Embedding buscan mejor si saben que el texto es una pregunta. Los
    fragmentos se vectorizan sin instrucción. `clave_prompt` elige otra instrucción
    de la configuración (las fichas de indicadores usan «prompt_consulta_fichas»).
    """
    if isinstance(textos, str):
        textos = [textos]
    prompt = leer_config().get(clave_prompt) if consulta else None
    vectores = cargar_modelo(modelo).encode(
        list(textos),
        prompt=prompt or None,
        batch_size=lote,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=len(textos) > 256,
    )
    # Modelos como Qwen3 calculan en media precisión (bfloat16): se renormaliza en float32
    # para que la norma sea exactamente 1 y el producto escalar sea de verdad el coseno.
    vectores = vectores.astype(np.float32)
    return vectores / np.linalg.norm(vectores, axis=1, keepdims=True)


def similitud(a, b):
    """Similitud coseno entre todas las filas de `a` y todas las de `b`."""
    return np.asarray(a) @ np.asarray(b).T
