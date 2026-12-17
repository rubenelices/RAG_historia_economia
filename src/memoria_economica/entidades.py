"""Extracción determinista de territorios y periodos de una pregunta.

Es justo lo que los embeddings hacen mal (distinguir 2013 de 1933, o España de
Alemania), así que se resuelve con reglas y con la tabla de alias de
economia.db, sin LLM. Cada regla se puede probar con un test.
"""

import json
import re
import sqlite3
from datetime import date
from functools import lru_cache
from pathlib import Path

from .texto import clave

# Gentilicios y expresiones que no están en la tabla de alias.
GENTILICIOS = {
    "espanol": "ESP", "espanola": "ESP", "aleman": "DEU", "alemana": "DEU",
    "frances": "FRA", "francesa": "FRA", "italiano": "ITA", "italiana": "ITA",
    "portugues": "PRT", "portuguesa": "PRT", "griego": "GRC", "griega": "GRC",
    "irlandes": "IRL", "irlandesa": "IRL", "estadounidense": "USA", "norteamericano": "USA",
    "norteamericana": "USA", "britanico": "GBR", "britanica": "GBR", "japones": "JPN",
    "japonesa": "JPN", "chino": "CHN", "argentino": "ARG", "argentina": "ARG",
    "mexicano": "MEX", "mexicana": "MEX", "latinoamericano": "LCN", "latinoamericana": "LCN",
    "ruso": "RUS", "rusa": "RUS", "coreano": "KOR", "coreana": "KOR", "sovietico": "SUN", "sovietica": "SUN",
}
# Nombres de uso corriente de países que en la base tienen el nombre oficial del Banco
# Mundial («Corea, República de», «Federación de Rusia») o el de Maddison («Former USSR»).
# Se suman a la tabla de alias al cargarla.
NOMBRES_COMUNES = {
    "corea del sur": "KOR", "corea": "KOR", "republica de corea": "KOR", "corea del norte": "PRK",
    "rusia": "RUS", "iran": "IRN", "egipto": "EGY", "siria": "SYR", "hong kong": "HKG",
    "vietnam": "VNM", "laos": "LAO", "eslovaquia": "SVK", "chequia": "CZE", "macedonia": "MKD",
    "micronesia": "FSM", "holanda": "NLD", "nueva zelanda": "NZL", "zimbabue": "ZWE",
    "costa de marfil": "CIV", "arabia saudi": "SAU", "urss": "SUN", "union sovietica": "SUN",
    "taiwan": "TWN", "del yen": "JPN", "el yen": "JPN", "al yen": "JPN", "yen japones": "JPN", "marco aleman": "DEU", "peseta": "ESP", "libra esterlina": "GBR",
    "lira italiana": "ITA", "franco frances": "FRA", "rublo": "RUS", "yuan": "CHN", "kazajistan": "KAZ", "kazakhstan": "KAZ", "kirguizistan": "KGZ", "bielorrusia": "BLR",
    "birmania": "MMR", "moldavia": "MDA", "suazilandia": "SWZ", "timor oriental": "TLS", "tanzania": "TZA",
    "palestina": "PSE", "gaza": "PSE", "congo": "COG", "republica democratica del congo": "COD",
    "camboya": "KHM", "turquia": "TUR",
}
# Prefijos oficiales que se quitan para sacar el nombre corto: «República Federal de Somalia» → «somalia».
PREFIJOS_OFICIALES = ("republica federal de ", "republica democratica popular ", "republica de ", "republica ",
                      "region administrativa especial de ", "federacion de ")
# Expresiones que equivalen a uno o varios grupos de territorios.
REGIONES = {
    "europa": [["EU27_2020", "EUU"]], "europeo": [["EU27_2020", "EUU"]], "europea": [["EU27_2020", "EUU"]],
    "asia": [["EAS"], ["SAS"]],   # el Banco Mundial no tiene «Asia»: oriental y Pacífico + meridional
}

# Territorios que ya no existen: nombre en español y último año. Si la pregunta no trae años, se usan
# los diez anteriores a su desaparición (no los últimos con dato: «Former USSR» de Maddison sigue
# después de 1991, pero entonces es la suma de los países que la formaban).
TERRITORIOS_DESAPARECIDOS = {
    "SUN": ("Antigua URSS", 1991), "YUG": ("Antigua Yugoslavia", 1991), "CSK": ("Checoslovaquia", 1992),
}

# Periodos con nombre propio (solo se usan si la pregunta no trae años).
PERIODOS_CON_NOMBRE = {
    "perestroika": (1985, 1991), "disolucion de la urss": (1991, 1991), "fin de la urss": (1991, 1991),
    "disolucion de la union sovietica": (1991, 1991), "caida de la urss": (1991, 1991),
    "reunificacion alemana": (1990, 1991), "reunificacion de alemania": (1990, 1991),
    "unificacion alemana": (1990, 1991), "llegada del euro": (1999, 2002), "brexit": (2016, 2020),
    "crac del 29": (1929, 1933), "gran depresion": (1929, 1939), "entreguerras": (1919, 1939),
    "felices anos veinte": (1920, 1929), "posguerra": (1945, 1960), "plan marshall": (1948, 1952),
    "bretton woods": (1944, 1971), "crisis del petroleo": (1973, 1981), "estanflacion": (1973, 1982),
    "crisis de la deuda latinoamericana": (1982, 1989), "decada perdida": (1980, 1989),
    "gran moderacion": (1985, 2007), "crisis financiera asiatica": (1997, 1998),
    "burbuja puntocom": (1997, 2002), "gran recesion": (2007, 2013), "crisis financiera": (2007, 2013),
    "crisis de la deuda": (2010, 2015), "pandemia": (2020, 2023), "covid": (2020, 2023),
}

DECADAS = {"veinte": 1920, "treinta": 1930, "cuarenta": 1940, "cincuenta": 1950, "sesenta": 1960,
           "setenta": 1970, "ochenta": 1980, "noventa": 1990}

MANDATOS = Path(__file__).resolve().parents[2] / "config" / "mandatos.json"

ANIO = r"(1[89]\d\d|20[0-3]\d)"
ULTIMO_ANIO = date.today().year - 1   # último año completo: hasta donde llega «después de 2008»


def periodos(pregunta):
    """Intervalos (desde, hasta) que menciona la pregunta y de dónde salen.

    >>> periodos("¿Cómo evolucionó el paro en España entre 2008 y 2015?")
    ([(2008, 2015)], 'explicito')
    >>> periodos("las crisis de 1929 y 2008")
    ([(1929, 1929), (2008, 2008)], 'explicito')
    >>> periodos("¿Qué inflación tuvo España en los años setenta?")
    ([(1970, 1979)], 'explicito')
    >>> periodos("¿Qué factores contribuyeron a la Gran Depresión?")
    ([(1929, 1939)], 'nombrado')
    >>> periodos("¿Qué pasó con el paro después de 2008?")[0][0][0]
    2008
    >>> periodos("¿Cómo evolucionó el crédito hipotecario antes de la crisis de 2008?")
    ([(1998, 2008)], 'explicito')
    >>> periodos("¿Qué fue el New Deal?")
    ([], None)
    """
    texto = clave(pregunta)
    intervalos, usados = [], set()

    rangos = rf"entre (?:el )?{ANIO} y (?:el )?{ANIO}|(?:de|desde) (?:el )?{ANIO} (?:a|al|hasta)(?: el)? {ANIO}"
    for m in re.finditer(rangos, texto):
        a, b = [g for g in m.groups() if g]
        intervalos.append((int(a), int(b)))
        usados.update({a, b})
    for m in re.finditer(rf"{ANIO} {ANIO}", texto):          # 2008-2015 queda «2008 2015» tras clave()
        if m.group(1) not in usados and int(m.group(1)) < int(m.group(2)) and "-" in pregunta + "–":
            intervalos.append((int(m.group(1)), int(m.group(2))))
            usados.update({m.group(1), m.group(2)})
    for m in re.finditer(rf"antes de (?:la crisis de |la |el )?(?:el )?{ANIO}", texto):
        if m.group(1) not in usados:                           # «antes de la crisis de 2008»: los diez años previos
            intervalos.append((int(m.group(1)) - 10, int(m.group(1))))
            usados.add(m.group(1))
    for m in re.finditer(rf"(?:despues de|tras|a partir de|desde) (?:el )?{ANIO}", texto):
        if m.group(1) not in usados:
            intervalos.append((int(m.group(1)), max(ULTIMO_ANIO, int(m.group(1)))))
            usados.add(m.group(1))
    for m in re.finditer(r"(?:anos|decada de los|los) (veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)", texto):
        d = DECADAS[m.group(1)]
        intervalos.append((d, d + 9))
    for m in re.finditer(r"(?:anos|los|decada de(?: los)?) ([2-9]0)\b", texto):
        d = 1900 + int(m.group(1))
        intervalos.append((d, d + 9))
    for m in re.finditer(rf"decada de {ANIO}", texto):
        d = int(m.group(1)) // 10 * 10
        intervalos.append((d, d + 9))
        usados.add(m.group(1))
    for m in re.finditer(rf"\b{ANIO}\b", texto):
        if m.group(1) not in usados:
            a = int(m.group(1))
            intervalos.append((a, a))
            usados.add(m.group(1))
    if intervalos:
        return sorted(set(intervalos)), "explicito"
    encontrados = mandatos(pregunta)
    if encontrados:
        return sorted({tuple(i) for m in encontrados for i in m["intervalos"]}), "mandato"
    for nombre, intervalo in PERIODOS_CON_NOMBRE.items():
        if nombre in texto:
            return [intervalo], "nombrado"
    return [], None


NUCLEOS_ACONTECIMIENTO = (r"crisis|guerra|ca[ií]da|accidente|atentados?|revoluci[oó]n|entrada|salida|reunificaci[oó]n|"
                          r"independencia|golpe|embargo|bloqueo|plan|acuerdo|tratado|pacto|reforma|ley|cumbre|"
                          r"conferencia|brexit|crac|quiebra|invasi[oó]n|desastre|disoluci[oó]n|ca[ií]da")
# Lo que viene después del acontecimiento y ya no es parte de él: «… a la economía de Alemania», «… entre Cuba y…»
CORTE_ACONTECIMIENTO = re.compile(
    r"\s+(?:(?:a|al|en|para|sobre|de)\s+(?:(?:la|el|los|las)\s+)?(?:econom|inflaci|paro|desempleo|crecimiento|pib|deuda|"
    r"comercio|precios?|empleo|tipos?|cambio|salari|cr[eé]dito|export|import|bolsa|vivienda)\w*|entre|para)\b.*$", re.I)
PATRON_NOMBRE_ACONTECIMIENTO = re.compile(rf"\b(?:el|la|los|las)\s+((?:{NUCLEOS_ACONTECIMIENTO})\b[^?¿,.;]*)", re.I)

PATRONES_ACONTECIMIENTO = [
    re.compile(r"\bel año (?:de|del|de la|de los|de las|en (?:el )?que|en el que)\s+(.+)", re.I),
    re.compile(r"\bcuando\s+(.+)", re.I),
]


def acontecimiento(pregunta):
    """El acontecimiento que fecha la pregunta («el año de Chernóbil»), si no trae años.

    El año no se pone a mano: lo buscan en los documentos el orquestador y el código.

    >>> acontecimiento("¿Cuál fue el PIB de la URSS el año de Chernóbil?")
    'Chernóbil'
    >>> acontecimiento("¿Qué inflación tenía Estados Unidos cuando Nixon cerró la ventanilla del oro?")
    'Nixon cerró la ventanilla del oro'
    >>> acontecimiento("¿Cuál fue el paro en 2010?") is None
    True
    >>> acontecimiento("¿Cuál fue el impacto económico de la crisis de los misiles entre Cuba y Estados Unidos?")
    'crisis de los misiles'
    >>> acontecimiento("¿Cómo afectó la caída del muro de Berlín a la economía de Alemania?")
    'caída del muro de Berlín'
    >>> acontecimiento("¿Qué impacto económico tuvo la entrada de España en el euro?")
    'entrada de España en el euro'
    """
    if re.search(ANIO, pregunta):
        return None
    for patron in PATRONES_ACONTECIMIENTO:
        m = patron.search(pregunta)
        if m:
            evento = re.sub(r"[?¿!.]+$", "", m.group(1)).strip()
            return evento or None
    m = PATRON_NOMBRE_ACONTECIMIENTO.search(pregunta)
    if m:
        evento = CORTE_ACONTECIMIENTO.sub("", m.group(1)).strip()
        return evento if len(evento.split()) >= 2 or evento.lower() == "brexit" else None
    return None


@lru_cache(maxsize=None)
def leer_mandatos(ruta=MANDATOS):
    return json.loads(ruta.read_text(encoding="utf-8"))["mandatos"] if ruta.exists() else []


def mandatos(pregunta):
    """Gobernantes o responsables económicos que nombra la pregunta, con el periodo de su mandato.

    >>> [(m["persona"], m["intervalos"]) for m in mandatos("¿Cómo influyó Zapatero en el PIB de España?")]
    [('José Luis Rodríguez Zapatero', [(2004, 2011)])]
    >>> mandatos("¿Qué fue el franco suizo?")
    []
    """
    texto = f" {clave(pregunta)} "
    encontrados = []
    for m in leer_mandatos():
        if any(f" {nombre} " in texto for nombre in m["nombres"]):
            intervalos = [(a, b if b is not None else ULTIMO_ANIO) for a, b in m["periodos"]]
            encontrados.append({**m, "intervalos": intervalos})
    return encontrados


def cargar_alias(ruta):
    """Diccionario alias → lista de territorios (un alias puede tener varios: «zona euro»)."""
    con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    alias = {}
    for a, t in con.execute("SELECT alias, territorio_id FROM territorio_alias"):
        alias.setdefault(a, []).append(t)
    existen = {t for (t,) in con.execute("SELECT territorio_id FROM territorios")}
    con.close()
    for nombre, t in NOMBRES_COMUNES.items():
        if t in existen:
            alias.setdefault(nombre, [t])
    # nombres cortos sacados del oficial, solo si no chocan con otro territorio
    cortos = {}
    for t, nombre in con_nombres(ruta):
        corto = nombre_corto(nombre)
        if corto and corto != clave(nombre):
            cortos.setdefault(corto, set()).add(t)
    for corto, ts in cortos.items():
        if len(ts) == 1 and len(corto) > 3:
            alias.setdefault(corto, list(ts))
    return alias


def con_nombres(ruta):
    con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    try:
        return con.execute("SELECT territorio_id, nombre FROM territorios").fetchall()
    except sqlite3.OperationalError:      # bases de prueba sin la columna nombre
        return []
    finally:
        con.close()


def nombre_corto(nombre):
    """Nombre de uso corriente a partir del oficial del Banco Mundial.

    >>> nombre_corto("República Federal de Somalia")
    'somalia'
    >>> nombre_corto("Yemen, Rep. del")
    'yemen'
    >>> nombre_corto("Región Administrativa Especial de Macao, China")
    'macao'
    >>> nombre_corto("República Checa")
    'checa'
    """
    texto = clave(nombre.split(",")[0] if "," in nombre else nombre)
    for prefijo in PREFIJOS_OFICIALES:
        if texto.startswith(prefijo):
            texto = texto[len(prefijo):]
            break
    return texto.strip()


def territorios(pregunta, alias):
    """Grupos de territorios mencionados, en orden de aparición.

    Cada grupo es una lista de alternativas equivalentes: «zona euro» da
    ["EA20", "EMU"] (Eurostat y Banco Mundial la codifican distinto) y el
    filtro de cobertura elige la que tenga datos. Los alias de 2 o 3 letras
    («es», «al», «no»…) solo cuentan si en la pregunta van en mayúsculas
    (UE, USA), porque en minúsculas suelen ser palabras corrientes.
    """
    palabras = clave(pregunta).split()
    mayusculas = {clave(p) for p in re.findall(r"\b[A-ZÑ]{2,3}\b", pregunta)}
    encontrados, i = [], 0
    while i < len(palabras):
        for n in range(5, 0, -1):               # primero la coincidencia más larga
            frase = " ".join(palabras[i:i + n])
            if len(palabras[i:i + n]) < n:
                continue
            grupos = None
            if frase in alias and (len(frase) > 3 or frase in mayusculas):
                grupos = [alias[frase]]
            elif n == 1 and frase in REGIONES:
                grupos = REGIONES[frase]
            elif n == 1 and frase in GENTILICIOS:
                grupos = [[GENTILICIOS[frase]]]
            if grupos:
                encontrados += [g for g in grupos if g not in encontrados]
                i += n
                break
        else:
            i += 1
    return encontrados
