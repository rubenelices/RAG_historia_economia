import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.embeddings import cargar_modelo, similitud, vectorizar  # noqa: E402


def test_forma_y_norma():
    v = vectorizar(["paro", "inflación", "petróleo"])
    assert v.shape == (3, cargar_modelo().get_sentence_embedding_dimension())   # 384 con MiniLM, 1024 con Qwen3
    assert v.dtype == np.float32
    assert np.allclose(np.linalg.norm(v, axis=1), 1, atol=1e-5)


def test_sinonimo_mas_cerca_que_tema_distinto():
    paro, desempleo, petroleo = vectorizar(["paro", "desempleo", "petróleo"])
    assert similitud(paro, desempleo) > similitud(paro, petroleo)


def test_multilingue():
    es, en, otro = vectorizar(
        ["embargo de petróleo de 1973", "1973 oil embargo", "creación del euro"]
    )
    assert similitud(es, en) > similitud(es, otro)
