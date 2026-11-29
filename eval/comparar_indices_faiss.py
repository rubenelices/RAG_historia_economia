"""Compara el índice exacto (IndexFlatIP) con dos índices aproximados de FAISS.

Usa los vectores reales del corpus. Como consultas toma 500 fragmentos al azar
y mide, para cada índice:
    - tiempo de construcción,
    - tiempo medio por consulta,
    - recall@10: qué parte de los 10 vecinos exactos recupera el aproximado.

Después repite la búsqueda exacta sobre colecciones sintéticas más grandes
para ver cómo crece el tiempo con el número de vectores.

Uso:
    python eval/comparar_indices_faiss.py
"""

import json
import sys
import time
from pathlib import Path

import faiss
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.indice import cargar  # noqa: E402

K = 10


def cronometrar(funcion):
    inicio = time.perf_counter()
    resultado = funcion()
    return resultado, time.perf_counter() - inicio


def main():
    exacto, _ = cargar()
    vectores = exacto.reconstruct_n(0, exacto.ntotal)
    n, d = vectores.shape
    consultas = vectores[np.random.default_rng(0).choice(n, 500, replace=False)]
    (_, verdad), t = cronometrar(lambda: exacto.search(consultas, K))
    print(f"{n} vectores de {d} dimensiones, 500 consultas, k={K}\n")
    print(f"{'índice':28} {'construir':>10} {'ms/consulta':>12} {'recall@10':>10}")
    print(f"{'IndexFlatIP (exacto)':28} {'—':>10} {t / 500 * 1000:12.3f} {1:10.3f}")
    resultados = {"vectores": int(n), "dimension": int(d), "indices": [
        {"indice": "IndexFlatIP (exacto)", "construir_s": 0, "ms_consulta": t / 500 * 1000, "recall10": 1.0}], "escala": []}

    hnsw = faiss.IndexHNSWFlat(d, 32, faiss.METRIC_INNER_PRODUCT)
    hnsw.hnsw.efSearch = 64
    cuantizador = faiss.IndexFlatIP(d)
    ivf = faiss.IndexIVFFlat(cuantizador, d, 128, faiss.METRIC_INNER_PRODUCT)
    ivf.nprobe = 8

    for nombre, indice in [("IndexHNSWFlat (M=32, ef=64)", hnsw), ("IndexIVFFlat (128 listas, 8)", ivf)]:
        def construir_indice():
            if not indice.is_trained:
                indice.train(vectores)
            indice.add(vectores)
        _, t_construir = cronometrar(construir_indice)
        (_, ids), t = cronometrar(lambda: indice.search(consultas, K))
        recall = np.mean([len(set(a) & set(b)) / K for a, b in zip(ids, verdad)])
        print(f"{nombre:28} {t_construir:9.2f}s {t / 500 * 1000:12.3f} {recall:10.3f}")
        resultados["indices"].append({"indice": nombre, "construir_s": t_construir,
                                      "ms_consulta": t / 500 * 1000, "recall10": float(recall)})

    print("\nBúsqueda exacta con más vectores (aleatorios, solo para medir tiempo):")
    rng = np.random.default_rng(1)
    for tamano in (16_000, 100_000, 500_000):
        sinteticos = rng.standard_normal((tamano, d), dtype=np.float32)
        faiss.normalize_L2(sinteticos)
        indice = faiss.IndexFlatIP(d)
        indice.add(sinteticos)
        _, t = cronometrar(lambda: indice.search(consultas, K))
        print(f"  {tamano:>9,} vectores  {t / 500 * 1000:7.3f} ms/consulta  "
              f"{tamano * d * 4 / 1e6:7.0f} MB en memoria")
        resultados["escala"].append({"vectores": tamano, "ms_consulta": t / 500 * 1000, "mb": tamano * d * 4 / 1e6})
    salida = RAIZ / "eval" / "resultados" / "comparacion_indices.json"
    salida.write_text(json.dumps(resultados, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nGuardado en {salida.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
