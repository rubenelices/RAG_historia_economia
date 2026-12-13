"""Interpretación de la pregunta por el LLM: de texto libre a un JSON ordenado.

Es la primera de las dos tareas que el enunciado permite al LLM. En lugar de
ampliar sin fin las reglas a mano (alias, gentilicios, «tras la crisis de
2008»…), el LLM devuelve un JSON con un formato fijo (ESQUEMA). El código no se
fía de él: `validar` comprueba cada campo contra el catálogo real (indicadores
que existen, territorios de economia.db, años posibles) y descarta lo que no
cuadra. Las reglas del orquestador siguen como plan B si el LLM falla.

`consulta_ingles` sirve para buscar también en los documentos en inglés, que
hoy salen menos porque las preguntas llegan en español.
"""

import json
import re
from dataclasses import dataclass, field

from .entidades import ULTIMO_ANIO, territorios

PRIMER_ANIO = 1800
TIPOS = ("texto", "numeros", "mixta", "fuera_de_alcance")

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tipo", "indicadores", "territorios", "periodo", "tema", "consulta_ingles"],
    "properties": {
        "tipo": {"type": "string", "enum": list(TIPOS),
                 "description": "texto: pide explicaciones; numeros: pide cifras; mixta: las dos cosas; fuera_de_alcance: no es historia económica"},
        "indicadores": {"type": "array", "items": {"type": "string"},
                        "description": "identificadores del catálogo que responden a la pregunta (vacío si no pide cifras)"},
        "territorios": {"type": "array", "items": {"type": "string"},
                        "description": "países, regiones o agregados mencionados, con su nombre en español"},
        "periodo": {"type": "object", "additionalProperties": False, "required": ["desde", "hasta"],
                    "properties": {"desde": {"type": ["integer", "null"]}, "hasta": {"type": ["integer", "null"]}}},
        "tema": {"type": "string", "description": "el asunto en pocas palabras"},
        "consulta_ingles": {"type": "string", "description": "la pregunta traducida al inglés para buscar en documentos en inglés"},
    },
}


def instrucciones(fichas, anio_actual=ULTIMO_ANIO + 1):
    """Instrucciones para que el LLM ordene la pregunta; incluyen el catálogo de indicadores."""
    catalogo = "\n".join(f"- {f['indicador_id']}: {f['nombre']} ({f['unidad']}; {f['desde']}–{f['hasta']})" for f in fichas)
    return f"""Tu única tarea es ordenar la pregunta del usuario en un JSON con el esquema indicado. No la respondas.

- tipo: «texto» si pide explicaciones (causas, consecuencias, qué fue), «numeros» si pide cifras, «mixta» si pide las dos cosas, «fuera_de_alcance» si no trata de historia o datos económicos.
- indicadores: elige SOLO identificadores de este catálogo; si ninguno encaja, lista vacía.
{catalogo}
- territorios: países, regiones o agregados en español («España», «zona euro», «mundo»). Si no se menciona ninguno, lista vacía.
- periodo: años de inicio y fin. Traduce expresiones como «los años setenta» (1970–1979), «tras la crisis de 2008» (desde 2008 hasta {anio_actual - 1}), «la pandemia» (2020–2023). Si no hay periodo, null en los dos.
- tema: el asunto en pocas palabras.
- consulta_ingles: la pregunta traducida al inglés.

Devuelve únicamente el JSON, sin texto alrededor."""


def leer_json(texto):
    """Extrae el primer objeto JSON de la respuesta del LLM (por si añade texto o ```json)."""
    m = re.search(r"\{.*\}", texto, re.S)
    if not m:
        raise ValueError("la respuesta no contiene un objeto JSON")
    return json.loads(m.group(0))


@dataclass
class Interpretacion:
    tipo: str = "texto"
    indicadores: list = field(default_factory=list)
    grupos_territorio: list = field(default_factory=list)
    intervalos: list = field(default_factory=list)
    tema: str = ""
    consulta_ingles: str = ""
    errores: list = field(default_factory=list)


def validar(datos, ids_validos, alias):
    """Comprueba el JSON del LLM contra el catálogo y devuelve una Interpretacion limpia.

    >>> alias = {"espana": ["ESP"], "zona euro": ["EA20", "EMU"]}
    >>> i = validar({"tipo": "numeros", "indicadores": ["wb:SL.UEM.TOTL.ZS", "inventado"],
    ...              "territorios": ["España", "Atlántida"], "periodo": {"desde": 2008, "hasta": 2015},
    ...              "tema": "paro", "consulta_ingles": "Unemployment in Spain"}, {"wb:SL.UEM.TOTL.ZS"}, alias)
    >>> i.indicadores, i.grupos_territorio, i.intervalos
    (['wb:SL.UEM.TOTL.ZS'], [['ESP']], [(2008, 2015)])
    >>> i.errores
    ['indicador desconocido: inventado', 'territorio no reconocido: Atlántida']
    """
    r = Interpretacion()
    tipo = datos.get("tipo")
    if tipo in TIPOS:
        r.tipo = tipo
    else:
        r.errores.append(f"tipo no válido: {tipo!r}")

    for ind in datos.get("indicadores") or []:
        (r.indicadores.append(ind) if ind in ids_validos else r.errores.append(f"indicador desconocido: {ind}"))

    for nombre in datos.get("territorios") or []:
        grupos = territorios(str(nombre), alias)
        if grupos:
            r.grupos_territorio.extend(g for g in grupos if g not in r.grupos_territorio)
        else:
            r.errores.append(f"territorio no reconocido: {nombre}")

    periodo = datos.get("periodo") or {}
    desde, hasta = periodo.get("desde"), periodo.get("hasta")
    if desde is not None or hasta is not None:
        desde = desde if desde is not None else hasta
        hasta = hasta if hasta is not None else ULTIMO_ANIO
        if not (isinstance(desde, int) and isinstance(hasta, int)):
            r.errores.append(f"periodo no numérico: {periodo}")
        elif desde > hasta:
            r.errores.append(f"periodo invertido: {desde}–{hasta}")
        elif desde > ULTIMO_ANIO:
            r.errores.append(f"periodo futuro: {desde}–{hasta}")      # se tratará como falta de evidencia
        else:
            r.intervalos = [(max(desde, PRIMER_ANIO), min(hasta, ULTIMO_ANIO))]

    r.tema = str(datos.get("tema") or "")[:200]
    r.consulta_ingles = str(datos.get("consulta_ingles") or "")[:400]
    return r
