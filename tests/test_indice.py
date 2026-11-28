import sys
from pathlib import Path

import faiss
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.indice import construir  # noqa: E402


def vectores_aleatorios(n, d=384, semilla=0):
    v = np.random.default_rng(semilla).standard_normal((n, d), dtype=np.float32)
    faiss.normalize_L2(v)
    return v


def test_cada_vector_es_su_propio_vecino_mas_cercano():
    v = vectores_aleatorios(200)
    indice = construir(v)
    puntuaciones, ids = indice.search(v[:5], 1)
    assert ids[:, 0].tolist() == [0, 1, 2, 3, 4]
    assert np.allclose(puntuaciones[:, 0], 1, atol=1e-5)   # coseno consigo mismo


def test_puntuacion_es_coseno():
    v = vectores_aleatorios(50)
    indice = construir(v)
    puntuaciones, ids = indice.search(v[:1], 3)
    esperado = v[ids[0]] @ v[0]
    assert np.allclose(puntuaciones[0], esperado, atol=1e-5)


def test_serializar_y_recuperar():
    v = vectores_aleatorios(30)
    indice = construir(v)
    copia = faiss.deserialize_index(faiss.serialize_index(indice))
    assert copia.ntotal == 30
    assert np.allclose(copia.reconstruct_n(0, 30), v)
