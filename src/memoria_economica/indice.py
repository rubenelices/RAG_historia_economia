"""Índice vectorial de los fragmentos (FAISS) y búsqueda semántica.

FAISS solo guarda vectores y devuelve posiciones: «los más parecidos son el
8886 y el 412». El texto, la sección, la página y la URL de cada fragmento
viven en SQLite (corpus.db), y la posición del vector es su `fragmento_id`.
"""

import hashlib
import json
import sqlite3
from datetime import date

import faiss
import numpy as np

from .embeddings import RAIZ, leer_config, vectorizar

CORPUS = RAIZ / "data" / "processed" / "corpus.db"
CARPETA = RAIZ / "data" / "processed" / "indice"
FICHERO = CARPETA / "fragmentos.faiss"
META = CARPETA / "fragmentos.json"


def huella(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def construir(vectores):
    """Índice exacto: compara la pregunta con todos los vectores.

    IndexFlatIP ordena por producto escalar; con vectores de norma 1 es la
    similitud coseno.
    """
    indice = faiss.IndexFlatIP(vectores.shape[1])
    indice.add(np.ascontiguousarray(vectores, dtype=np.float32))
    return indice


def guardar(indice):
    """Escribe el índice y una ficha con qué modelo y qué corpus lo generaron."""
    CARPETA.mkdir(parents=True, exist_ok=True)
    # faiss.write_index no acepta rutas con tildes en todos los sistemas:
    # serializamos a bytes y escribimos con Python.
    FICHERO.write_bytes(faiss.serialize_index(indice).tobytes())
    META.write_text(json.dumps({
        "modelo": leer_config()["modelo_embeddings"],
        "tipo_indice": type(indice).__name__,
        "metrica": "coseno (producto escalar de vectores normalizados)",
        "dimension": indice.d,
        "n_vectores": indice.ntotal,
        "corpus_sha256": huella(CORPUS),
        "fecha": date.today().isoformat(),
    }, indent=2, ensure_ascii=False), encoding="utf-8")


def cargar():
    """Lee el índice y comprueba que sigue siendo coherente con el modelo y el corpus."""
    meta = json.loads(META.read_text(encoding="utf-8"))
    modelo = leer_config()["modelo_embeddings"]
    if meta["modelo"] != modelo:
        raise RuntimeError(
            f"El índice se creó con {meta['modelo']} y la configuración usa {modelo}: "
            "los vectores no son comparables. Ejecuta scripts/indexar.py."
        )
    if meta["corpus_sha256"] != huella(CORPUS):
        raise RuntimeError("corpus.db ha cambiado desde que se indexó. Ejecuta scripts/indexar.py.")
    indice = faiss.deserialize_index(np.frombuffer(FICHERO.read_bytes(), dtype=np.uint8))
    return indice, meta


class Buscador:
    """Busca los fragmentos más parecidos a una pregunta y los devuelve con su procedencia."""

    def __init__(self):
        self.indice, self.meta = cargar()
        # solo lectura: se puede compartir entre los hilos de la interfaz
        self.con = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True, check_same_thread=False)
        self.con.row_factory = sqlite3.Row

    def buscar(self, pregunta, k=5):
        k = min(k, self.indice.ntotal)
        puntuaciones, ids = self.indice.search(vectorizar(pregunta, consulta=True), k)
        pares = [(int(i), float(s)) for i, s in zip(ids[0], puntuaciones[0]) if i >= 0]
        if not pares:
            return []
        # una sola consulta a SQLite para todos los ids; después se respeta el orden de FAISS
        marcas = ",".join("?" * len(pares))
        filas = {
            fila["fragmento_id"]: dict(fila)
            for fila in self.con.execute(
                f"""SELECT f.fragmento_id, f.documento_id, d.titulo, d.tipo, d.idioma, d.hito,
                           d.fecha, d.url, f.seccion, f.pagina_inicio, f.pagina_fin, f.orden,
                           f.palabra_inicio, f.texto
                    FROM fragmentos f JOIN documentos d USING (documento_id)
                    WHERE f.fragmento_id IN ({marcas})""",
                [i for i, _ in pares],
            )
        }
        return [{"puntuacion": s, **filas[i]} for i, s in pares]
