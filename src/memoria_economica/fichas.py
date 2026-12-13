"""Fichas de indicadores: traducen una pregunta en lenguaje natural a una serie de economia.db.

Cada indicador tiene una ficha de texto (nombre, sinónimos, unidad, cobertura
y fuente). Las fichas se vectorizan con el mismo modelo que los documentos y
se buscan igual: «paro en España» encuentra «Tasa de desempleo». Solo se pide
al embedding el concepto; el país y los años se resuelven después con la
tabla de alias y con SQL, que sí los distinguen.

Son 38 vectores, así que el índice se construye en memoria al arrancar
(menos de un segundo) en lugar de guardarse en disco.
"""

import json

from .embeddings import RAIZ, vectorizar

FICHAS = RAIZ / "data" / "processed" / "fichas_indicadores.json"


def resumen_territorios(territorios, n_total):
    """«Estados Unidos», «España, Alemania, Francia y 6 más» o «258 países y agregados»."""
    if not territorios:
        return f"{n_total} países y agregados"
    nombres = [t["nombre"] for t in territorios]
    if len(nombres) <= 3:
        return ", ".join(nombres)
    return f"{', '.join(nombres[:3])} y {len(nombres) - 3} más"


def texto_indexado(ficha):
    """Lo que se vectoriza: corto, para no pasar de 128 tokens, y con lo que la gente diría."""
    return (f"{ficha['nombre']}. También: {', '.join(ficha['sinonimos'])}. "
            f"{ficha['unidad']}. {resumen_territorios(ficha['territorios'], ficha['n_territorios'])}.")


def texto_ficha(ficha):
    """Versión completa y legible, para mostrarla o pasársela al LLM."""
    partes = [f"{ficha['nombre']} ({ficha['institucion']})."]
    if ficha["sinonimos"]:
        partes.append(f"También: {', '.join(ficha['sinonimos'])}.")
    partes.append(f"Unidad: {ficha['unidad']}. Medida: {ficha['medida']}.")
    if ficha["anio_base"]:
        partes.append(f"Año base: {ficha['anio_base']}.")
    partes.append(f"Frecuencia {ficha['frecuencia']}, {ficha['desde']}–{ficha['hasta']}.")
    if ficha["territorios"]:
        detalle = [t["nombre"] + (f" (desde {t['desde']})" if t["desde"] != ficha["desde"] else "")
                   for t in ficha["territorios"]]
        partes.append(f"Territorios: {', '.join(detalle)}.")
    else:
        partes.append(f"Territorios: {ficha['n_territorios']} países y agregados.")
    partes.append(f"Fuente: {ficha['fuente']} ({ficha['indicador_id']}).")
    return " ".join(partes)


class BuscadorIndicadores:
    def __init__(self, ruta=FICHAS):
        from .indice import construir

        self.fichas = json.loads(ruta.read_text(encoding="utf-8"))
        self.indice = construir(vectorizar([f["texto_indexado"] for f in self.fichas]))

    def buscar(self, pregunta, k=3):
        puntuaciones, ids = self.indice.search(vectorizar(pregunta, consulta=True, clave_prompt="prompt_consulta_fichas"), k)
        return [{"puntuacion": float(s), **self.fichas[i]} for s, i in zip(puntuaciones[0], ids[0]) if i >= 0]
