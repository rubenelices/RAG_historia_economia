"""Recuperación de evidencias documentales: diversidad por documento y umbral.

Sobre la búsqueda pura de FAISS añade dos reglas:

1. Diversidad: se piden muchos candidatos y se eligen los mejores sin que un
   mismo documento aporte más de `max_por_documento`. Sin esto, un documento
   largo (el informe del BdE tiene 2.300 fragmentos) acapara los resultados.
2. Umbral de evidencia: si ni el mejor fragmento llega a `umbral_evidencia`,
   la pregunta no trata de nada que esté en el corpus. Es un primer filtro
   grueso; no detecta preguntas de economía que el corpus no cubre (ver
   eval/calibrar_umbral.py).
"""

from dataclasses import dataclass, field

from .embeddings import leer_config


@dataclass
class Recuperacion:
    pregunta: str
    fragmentos: list = field(default_factory=list)
    mejor_puntuacion: float = 0.0
    umbral: float = 0.0

    @property
    def suficiente(self):
        return self.mejor_puntuacion >= self.umbral


def diversificar(candidatos, k, max_por_documento):
    """Elige los k mejores candidatos (ya ordenados) con un tope por documento."""
    elegidos, por_documento = [], {}
    for c in candidatos:
        n = por_documento.get(c["documento_id"], 0)
        if n < max_por_documento:
            elegidos.append(c)
            por_documento[c["documento_id"]] = n + 1
            if len(elegidos) == k:
                break
    return elegidos


class Recuperador:
    def __init__(self, buscador=None):
        from .indice import Buscador   # import diferido: los tests no necesitan FAISS cargado

        self.buscador = buscador or Buscador()
        self.parametros = leer_config()["busqueda"]

    def recuperar(self, pregunta, k=None):
        p, k = self.parametros, k or self.parametros["k"]
        n = p["candidatos"]
        while True:
            candidatos = self.buscador.buscar(pregunta, n)
            elegidos = diversificar(candidatos, k, p["max_por_documento"])
            # si un documento largo copa todos los candidatos, se piden más
            if len(elegidos) == k or n >= self.buscador.indice.ntotal:
                break
            n *= 4
        return Recuperacion(
            pregunta=pregunta,
            fragmentos=elegidos,
            mejor_puntuacion=candidatos[0]["puntuacion"] if candidatos else 0.0,
            umbral=p["umbral_evidencia"],
        )
