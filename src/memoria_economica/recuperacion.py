"""Recuperación de evidencias documentales: diversidad por documento y umbral.

Sobre la búsqueda pura de FAISS añade dos reglas:

1. Diversidad: se piden muchos candidatos y se eligen los mejores sin que un
   mismo documento aporte más de `max_por_documento`. Sin esto, un documento
   largo (el informe del BdE tiene 2.300 fragmentos) acapara los resultados.
2. Umbral de evidencia: si ni el mejor fragmento llega a `umbral_evidencia`,
   la pregunta no trata de nada que esté en el corpus. Es un primer filtro
   grueso; no detecta preguntas de economía que el corpus no cubre (ver
   eval/calibrar_umbral.py).
3. Hueco para fuentes primarias e institucionales: Wikipedia está en español,
   como las preguntas, y suele quedar por delante de informes y discursos en
   inglés aunque sean más fiables. Si entre los k elegidos hay menos de
   `min_no_enciclopedicos` fragmentos que no sean de Wikipedia, se sustituyen
   los últimos de Wikipedia por los mejores de otras fuentes, siempre que estén
   cerca del mejor (`margen_no_enciclopedicos`) y sean buenos por sí mismos
   (`piso_no_enciclopedicos`). Así no se cuela un documento irrelevante.
   No cambia la mejor puntuación, así que no afecta a la abstención.
4. Fragmentos vecinos: a los `vecinos` mejores se les pega el fragmento
   anterior y el siguiente del mismo documento, sin repetir las palabras que
   comparten. Los fragmentos son de 60 palabras para que cada vector hable de
   una sola idea, pero al LLM le sirve leer el párrafo entero: el contexto que
   explica «estas medidas» o la fecha de lo que se cuenta suele estar al lado.
   Se busca con el fragmento corto y se lee el largo. Tampoco cambia la
   puntuación ni el orden.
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


def reservar_hueco(elegidos, candidatos, minimo, margen, piso, max_por_documento):
    """Garantiza hasta `minimo` fragmentos que no sean de Wikipedia entre los elegidos.

    Solo entran candidatos con puntuación ≥ max(piso, mejor - margen); salen los
    fragmentos de Wikipedia peor puntuados. El resultado sigue ordenado.
    """
    if minimo <= 0 or not elegidos:
        return elegidos
    es_wiki = lambda c: c.get("tipo") == "enciclopedico"  # noqa: E731
    faltan = minimo - sum(not es_wiki(c) for c in elegidos)
    corte = max(piso, elegidos[0]["puntuacion"] - margen)
    resultado = list(elegidos)
    por_documento = {}
    for c in resultado:
        por_documento[c["documento_id"]] = por_documento.get(c["documento_id"], 0) + 1
    vistos = {id(c) for c in resultado}
    for c in candidatos:
        if faltan <= 0 or c["puntuacion"] < corte:
            break
        if es_wiki(c) or id(c) in vistos or por_documento.get(c["documento_id"], 0) >= max_por_documento:
            continue
        wikis = [i for i, e in enumerate(resultado) if es_wiki(e)]
        if not wikis:
            break
        sale = resultado.pop(wikis[-1])
        por_documento[sale["documento_id"]] -= 1
        resultado.append(c)
        por_documento[c["documento_id"]] = por_documento.get(c["documento_id"], 0) + 1
        faltan -= 1
    return sorted(resultado, key=lambda c: -c["puntuacion"])


def unir(trozos):
    """Une fragmentos consecutivos de un documento sin repetir el solape.

    >>> unir([{"palabra_inicio": 0, "texto": "a b c d"}, {"palabra_inicio": 2, "texto": "c d e f"}])
    'a b c d e f'
    """
    palabras, fin = [], None
    for t in trozos:
        propias = t["texto"].split()
        if fin is not None:
            propias = propias[max(0, fin - t["palabra_inicio"]):]
        palabras += propias
        fin = t["palabra_inicio"] + len(t["texto"].split())
    return " ".join(palabras)


def contiguos(anterior, siguiente):
    """Si dos fragmentos se tocan o se solapan (no hay palabras sin cubrir entre ellos)."""
    return anterior["palabra_inicio"] + len(anterior["texto"].split()) >= siguiente["palabra_inicio"]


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
        elegidos = reservar_hueco(elegidos, candidatos, p.get("min_no_enciclopedicos", 0),
                                  p.get("margen_no_enciclopedicos", 0.0), p.get("piso_no_enciclopedicos", 1.0),
                                  p["max_por_documento"])
        return Recuperacion(
            pregunta=pregunta,
            fragmentos=self.ampliar(elegidos),
            mejor_puntuacion=candidatos[0]["puntuacion"] if candidatos else 0.0,
            umbral=p["umbral_evidencia"],
        )

    def ampliar(self, elegidos):
        """Pega a los mejores fragmentos su vecino anterior y siguiente (regla 4)."""
        n, con = self.parametros.get("vecinos", 0), getattr(self.buscador, "con", None)
        if not n or con is None:
            return elegidos
        usados = {f["fragmento_id"] for f in elegidos}
        resultado = []
        for i, f in enumerate(elegidos):
            if i >= n or f.get("orden") is None or f.get("palabra_inicio") is None:
                resultado.append(f)
                continue
            filas = [dict(fila) for fila in con.execute(
                """SELECT fragmento_id, orden, palabra_inicio, pagina_inicio, pagina_fin, texto FROM fragmentos
                   WHERE documento_id = ? AND orden IN (?, ?) ORDER BY orden""",
                (f["documento_id"], f["orden"] - 1, f["orden"] + 1))]
            trozos = [f]
            for v in filas:
                if v["fragmento_id"] in usados:
                    continue
                if v["orden"] < f["orden"] and contiguos(v, f):
                    trozos.insert(0, v)
                elif v["orden"] > f["orden"] and contiguos(f, v):
                    trozos.append(v)
                else:
                    continue
                usados.add(v["fragmento_id"])
            if len(trozos) == 1:
                resultado.append(f)
                continue
            inicios = [t["pagina_inicio"] for t in trozos if t.get("pagina_inicio")]
            finales = [t["pagina_fin"] for t in trozos if t.get("pagina_fin")]
            resultado.append({**f, "texto": unir(trozos), "texto_fragmento": f["texto"], "vecinos": len(trozos) - 1,
                              "pagina_inicio": min(inicios) if inicios else f.get("pagina_inicio"),
                              "pagina_fin": max(finales) if finales else f.get("pagina_fin")})
        return resultado
