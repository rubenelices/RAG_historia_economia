"""Plan B: respuesta sin LLM, montada solo con lo que ya está comprobado.

Sirve para dos cosas:

1. Que la aplicación responda de principio a fin aunque no haya LLM, o si la
   API falla, se agota el saldo o tarda más del tiempo máximo en la demo.
2. Red de seguridad: si la redacción del LLM no supera la comprobación
   automática (cifras sin respaldo o citas que no existen), se muestra esta.

No redacta nada nuevo. Las cifras salen del bloque calculado por código [C] y
el texto son frases copiadas literalmente de los fragmentos recuperados,
elegidas por su parecido con la pregunta (con el mismo modelo de embeddings).
Cada frase lleva su cita, así que todo se puede verificar. Es menos fluida que
la del LLM, pero no puede inventar.
"""

import re

from .calculo import en_palabras, numero, rango_legible
from .generacion import ABSTENCION

FRASES_POR_RESPUESTA = 3
INICIO_DE_FRASE = re.compile(r"[A-ZÁÉÍÓÚÑ¿¡«\"(0-9]")
FIN_DE_FRASE = re.compile(r"[.!?»\")]$")
# Referencias bibliográficas: parecen muy relevantes (repiten el título) pero no explican nada.
BIBLIOGRAFIA = re.compile(r"\b(Journal|Review of|Quarterly|University Press|Working Paper|ISBN|doi|vol\.|pp\.|no\.\s?\d|eds?\.)", re.I)


def es_bibliografia(frase):
    """>>> es_bibliografia("Easley, D., The Postal Savings System, Journal of Economic History, 39, no. 3 (1979).")
    True
    >>> es_bibliografia("La crisis del petróleo de 1973 consolidó la estanflación.")
    False
    """
    digitos = sum(c.isdigit() for c in frase) / max(len(frase), 1)
    return bool(BIBLIOGRAFIA.search(frase)) or digitos > 0.12


# ── texto: frases literales de las fuentes ─────────────────────────────────
def frases(texto):
    """Frases completas de un fragmento: la ventana de 60 palabras corta frases al principio y al final.

    >>> frases("del año anterior. La crisis empezó en 2007 en Estados Unidos. Después se extendió a")
    ['La crisis empezó en 2007 en Estados Unidos.']
    """
    piezas = [re.sub(r"^\d{1,2}\s+(?=[A-ZÁÉÍÓÚ])", "", p)   # número de nota al pie pegado a la frase
              for p in re.split(r"(?<=[.!?])\s+", texto.strip())]
    if piezas and not INICIO_DE_FRASE.match(piezas[0]):
        piezas = piezas[1:]
    if piezas and not FIN_DE_FRASE.search(piezas[-1]):
        piezas = piezas[:-1]
    return [p for p in piezas
            if 6 <= len(p.split()) <= 70 and INICIO_DE_FRASE.match(p) and not es_bibliografia(p)]


def recorte(texto, palabras=45):
    """Si un fragmento no tiene ninguna frase completa, se cita un trozo marcado con «…»."""
    trozo = texto.split()
    return "…" + " ".join(trozo[:palabras]) + "…"


def elegir_frases(pregunta, fragmentos, k=FRASES_POR_RESPUESTA):
    """Las k frases más parecidas a la pregunta, como mucho una por fragmento, en el orden de las fuentes."""
    from .embeddings import similitud, vectorizar

    candidatas, penalizacion = [], []
    for n, f in enumerate(fragmentos, start=1):
        completas = frases(f["texto"])
        for frase in completas or [recorte(f["texto"])]:
            candidatas.append((n, f, frase))
            penalizacion.append(0 if completas else 0.05)   # a igualdad, mejor una frase entera
    if not candidatas:
        return []
    parecido = similitud(vectorizar(pregunta, consulta=True), vectorizar([c[2] for c in candidatas]))[0] - penalizacion
    elegidas, usados = [], set()
    for i in sorted(range(len(candidatas)), key=lambda i: -parecido[i]):
        n, f, frase = candidatas[i]
        if n not in usados:
            elegidas.append((n, f, frase))
            usados.add(n)
        if len(elegidas) == k:
            break
    return sorted(elegidas, key=lambda c: c[0])


def parrafos_texto(pregunta, fragmentos):
    parrafos = []
    for n, f, frase in elegir_frases(pregunta, fragmentos):
        idioma = " (en inglés)" if f.get("idioma") == "en" else ""
        parrafos.append(f"Según «{f['titulo']}»{idioma}: «{frase}» [{n}]")
    return parrafos


# ── cifras: plantilla fija sobre el bloque calculado ───────────────────────
def con_unidad(valor, unidad):
    return f"{numero(valor)} %" if unidad.startswith("%") else numero(valor)


def frase_territorio(r, e):
    """Una frase por territorio con las cifras principales y la cita [C]."""
    u, v = e.unidad, r.variacion
    if r.inicio is r.fin or r.inicio.periodo == r.fin.periodo:
        return f"{r.nombre}: {con_unidad(r.fin.valor, u)} en {r.fin.periodo} [C]."
    if e.medida == "tasa":
        frase = f"{r.nombre}: media de {numero(v['media'])} % entre {r.inicio.periodo} y {r.fin.periodo}"
        if "acumulado_pct" in v:
            frase += f" ({numero(v['acumulado_pct'])} % acumulado)"
        return (frase + f", con un mínimo de {numero(r.minimo.valor)} % en {r.minimo.periodo} "
                f"y un máximo de {numero(r.maximo.valor)} % en {r.maximo.periodo} [C].")
    frase = (f"{r.nombre}: pasó de {con_unidad(r.inicio.valor, u)} en {r.inicio.periodo} "
             f"a {con_unidad(r.fin.valor, u)} en {r.fin.periodo}")
    if "variacion_pp" in v:
        frase += f" ({numero(v['variacion_pp'])} puntos porcentuales)"
    elif "factor" in v:
        frase += f": el valor final es {en_palabras(v['factor'])} veces el inicial"
    elif "variacion_pct" in v:
        frase += f" ({numero(v['variacion_pct'])} %)"
    extremos = []
    if "hasta_maximo" in v:
        extremos.append(f"un máximo de {con_unidad(r.maximo.valor, u)} en {r.maximo.periodo}")
    if "hasta_minimo" in v:
        extremos.append(f"un mínimo de {con_unidad(r.minimo.valor, u)} en {r.minimo.periodo}")
    if extremos:
        frase += ", con " + " y ".join(extremos)
    if v.get("anuales") and len(v["anuales"]) <= 6:
        frase += "; cada año: " + ", ".join(f"{periodo} {numero(cambio)} %" for periodo, cambio in v["anuales"])
    return frase + " [C]."


def frase_contraste(c, e):
    u = e.unidad
    if c["coinciden"]:
        return (f"Para {c['territorio']}, {c['institucion']} da datos prácticamente iguales "
                f"(diferencia máxima de {numero(abs(c['diferencia']), 2)} {'puntos' if c['en_puntos'] else '%'}) [C].")
    return (f"Las fuentes no coinciden: para {c['territorio']} en {c['anio_mayor_diferencia']}, {e.institucion} da "
            f"{con_unidad(c['valor_principal'], u)} y {c['institucion']} da {con_unidad(c['valor_otra'], u)} "
            f"({c['nombre']}) [C].")


def parrafos_cifras(e, notas_territorio=()):
    base = f", año base {e.anio_base}" if e.anio_base and any(c.isdigit() for c in e.anio_base) else ""
    cabecera = f"Según {e.institucion} ({e.nombre}, {e.unidad}{base}):"
    frases_cifras, huecos = [], []
    for r in e.resumenes:
        if not r.observaciones:
            huecos.append(f"No dispongo de evidencia suficiente sobre {r.nombre}: la serie no tiene datos para ese periodo.")
            continue
        frases_cifras.append(frase_territorio(r, e))
        if r.anios_sin_dato:
            huecos.append(f"No dispongo de evidencia suficiente sobre {r.nombre} en {rango_legible(r.anios_sin_dato)}: "
                          "la serie no tiene dato para esos años.")
    parrafos = [cabecera + " " + " ".join(frases_cifras)] if frases_cifras else []
    extra = [f"Comparación: {'; '.join(e.comparaciones)} [C]."] if e.comparaciones else []
    for a in e.agregados:
        extra.append(f"«{a['nombre']}» es un agregado calculado por el sistema a partir de "
                     f"{' y '.join(r.nombre for r in e.resumenes if r.territorio_id in a['componentes'])}; "
                     "los países incluidos y el método figuran en las notas de las cifras [C].")
    extra += [frase_contraste(c, e) for c in e.contrastes]
    extra += [f"{nota.rstrip('.')} [C]." for nota in notas_territorio]
    if extra:
        parrafos.append(" ".join(extra))
    if huecos:
        parrafos.append(" ".join(huecos))
    return parrafos


# ── respuesta completa ─────────────────────────────────────────────────────
def redactar(pregunta, tipo, evidencia, fragmentos, notas_territorio=()):
    """Texto de la respuesta sin LLM, con citas [n] y [C]. None si no hay nada que mostrar."""
    if tipo == "sin_evidencia":
        return ABSTENCION
    parrafos = []
    if evidencia and tipo in ("numeros", "mixta"):
        parrafos += parrafos_cifras(evidencia, notas_territorio)
    if fragmentos and tipo in ("texto", "mixta"):
        parrafos += parrafos_texto(pregunta, fragmentos)
    return "\n\n".join(parrafos) or None
