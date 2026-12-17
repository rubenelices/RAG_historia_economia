"""Capa de cálculo determinista: de una serie elegida a cifras citables.

El LLM nunca calcula. Aquí se leen las observaciones con SQL y se obtienen
inicio, fin, máximo, mínimo y la variación que corresponde a cada tipo de
medida, sin mezclar conceptos:

    nivel / índice  → variación en % y tasa media anual compuesta
    ratio (un %)    → variación en puntos porcentuales (no en %)
    tasa (variación)→ media del periodo y crecimiento acumulado; nunca se suman

Cada cifra conserva su procedencia (fichero, ubicación) y la consulta SQL
queda guardada para poder repetirla.

Además:
- agregados que la fuente no publica («Asia»), con los territorios que
  incluyen y el método escritos en config/agregados.json;
- contraste con otras fuentes del mismo concepto (el paro según Eurostat, el
  Banco Mundial y JST): si discrepan, la respuesta lo dice y atribuye cada dato.
"""

import json
import math
import sqlite3
from dataclasses import dataclass, field
from functools import lru_cache

from .embeddings import RAIZ
from .entidades import TERRITORIOS_DESAPARECIDOS

SERIES = RAIZ / "data" / "processed" / "economia.db"
AGREGADOS = RAIZ / "config" / "agregados.json"
# Diferencia a partir de la cual dos fuentes «discrepan» (en puntos, para tasas y ratios en %).
TOLERANCIA_PUNTOS = 0.3
# Hasta cuántos años se da la variación de cada año en niveles e índices (más sería ruido).
ANIOS_VARIACION_ANUAL = 15
ESTADOS = {"p": "provisional", "e": "estimado", "b": "ruptura de serie", "d": "definición distinta"}


# ── funciones puras ────────────────────────────────────────────────────────
def variacion_porcentual(inicio, fin):
    """>>> round(variacion_porcentual(100, 125), 1)
    25.0
    """
    return (fin / inicio - 1) * 100


def tasa_media_compuesta(inicio, fin, anios):
    """Crecimiento anual constante que lleva de `inicio` a `fin` en `anios` años.

    >>> round(tasa_media_compuesta(100, 121, 2), 1)
    10.0
    """
    if anios <= 0 or inicio <= 0 or fin <= 0:
        return None
    return ((fin / inicio) ** (1 / anios) - 1) * 100


def crecimiento_acumulado(tasas):
    """Encadena tasas en %: -10 y +10 no se compensan.

    >>> round(crecimiento_acumulado([-10, 10]), 1)
    -1.0
    """
    return (math.prod(1 + t / 100 for t in tasas) - 1) * 100


def anios_entre(periodo_inicio, periodo_fin):
    """Años transcurridos entre dos periodos («2008», «1973-01» o «2020-T2»).

    >>> anios_entre("2008", "2015")
    7
    >>> round(anios_entre("1973-01", "1974-12"), 2)
    1.92
    >>> anios_entre("2020-T1", "2021-T1")
    1.0
    """
    def a_numero(p):
        if "-T" in p:
            a, t = p.split("-T")
            return int(a) + (int(t) - 1) / 4
        if "-" in p:
            a, m = p.split("-")
            return int(a) + (int(m) - 1) / 12
        return int(p)
    return a_numero(periodo_fin) - a_numero(periodo_inicio)


def numero(valor, decimales=None):
    """Formato español: 1.234,5.

    >>> numero(26.094)
    '26,1'
    >>> numero(22930)
    '22.930'
    >>> numero(-0.456)
    '-0,46'
    >>> numero(0.0000123456)   # índices muy pequeños (p. ej. precios antes de una hiperinflación)
    '0,0000123'
    """
    if valor is None:
        return "—"
    if decimales is None:
        if 0 < abs(valor) < 0.01:  # tres cifras significativas, para no mostrar «0,00»
            decimales = min(12, 2 - math.floor(math.log10(abs(valor))))
        else:
            decimales = 0 if abs(valor) >= 1000 else 1 if abs(valor) >= 10 else 2
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def en_palabras(valor):
    """Número grande legible, con tres cifras significativas (para factores como «× 50.800 millones»).

    >>> en_palabras(23.4567)
    '23,5'
    >>> en_palabras(50_812_345_678)
    '50.800 millones'
    >>> en_palabras(5.08e12)
    '5,08 billones'
    """
    def tres_cifras(x):
        return round(x, 2 - math.floor(math.log10(abs(x)))) if x else 0
    for escala, nombre in ((1e12, "billones"), (1e6, "millones")):
        if abs(valor) >= escala:
            x = tres_cifras(valor / escala)
            return f"{numero(x, 0 if abs(x) >= 100 else 1 if abs(x) >= 10 else 2)} {nombre}"
    x = tres_cifras(valor)
    return numero(x, 0 if abs(x) >= 100 else 1 if abs(x) >= 10 else 2)


# ── estructuras ────────────────────────────────────────────────────────────
@dataclass
class Observacion:
    periodo: str
    anio: int
    valor: float
    estado: str | None
    ubicacion: str


@dataclass
class Resumen:
    territorio_id: str
    nombre: str
    observaciones: list
    agregado_anual: bool = False
    inicio: Observacion | None = None
    fin: Observacion | None = None
    maximo: Observacion | None = None
    minimo: Observacion | None = None
    variacion: dict = field(default_factory=dict)
    anios_sin_dato: list = field(default_factory=list)


@dataclass
class EvidenciaNumerica:
    indicador_id: str
    nombre: str
    unidad: str
    medida: str
    anio_base: str | None
    frecuencia: str
    fuente: str
    url: str
    fecha_descarga: str
    ruta: str
    intervalos: list
    resumenes: list
    comparaciones: list = field(default_factory=list)
    notas: list = field(default_factory=list)
    sql: str = ""
    institucion: str = ""
    agregados: list = field(default_factory=list)    # agregados calculados: territorios incluidos y método
    contrastes: list = field(default_factory=list)   # la misma magnitud según otras fuentes


# ── cálculo ────────────────────────────────────────────────────────────────
SQL_OBSERVACIONES = """SELECT periodo, anio, valor, estado, ubicacion FROM observaciones
WHERE indicador_id = ? AND territorio_id = ? AND ({filtro})
ORDER BY periodo"""


def anualizar(observaciones):
    """Media anual de datos mensuales o trimestrales (solo para niveles, ratios e índices)."""
    por_anio = {}
    for o in observaciones:
        por_anio.setdefault(o.anio, []).append(o)
    return [Observacion(str(a), a, sum(x.valor for x in obs) / len(obs), None,
                        f"media de {len(obs)} datos ({obs[0].ubicacion} a {obs[-1].ubicacion})")
            for a, obs in sorted(por_anio.items())]


def cambios_anuales(previo, obs):
    """Variación de cada año respecto al anterior; con `previo` (el año antes del periodo), también la del primero.

    Con cambios enormes (hiperinflación) se añade el factor, porque un % de doce cifras no se lee.

    >>> o = lambda a, v: Observacion(str(a), a, v, None, "")
    >>> v = cambios_anuales(o(1922, 2e-9), [o(1923, 2.0)])
    >>> v["base_anual"], [(p, round(c)) for p, c in v["anuales"]], [(p, round(f)) for p, f in v["factores_anuales"]]
    (('1922', 2e-09), [('1923', 99999999900)], [('1923', 1000000000)])
    """
    serie = ([previo] if previo and previo.anio == obs[0].anio - 1 else []) + obs
    v = {}
    if serie[0] is not obs[0]:
        v["base_anual"] = (previo.periodo, previo.valor)   # se muestra: hace verificable la 1.ª variación
    pares = [(a, b) for a, b in zip(serie, serie[1:]) if a.valor and b.anio == a.anio + 1]
    v["anuales"] = [(b.periodo, variacion_porcentual(a.valor, b.valor)) for a, b in pares]
    factores = [(b.periodo, b.valor / a.valor) for a, b in pares if a.valor > 0 and b.valor / a.valor >= 10]
    if factores:
        v["factores_anuales"] = factores
    return v


def resumir(territorio_id, nombre, observaciones, medida, frecuencia, pedidos, previo=None):
    """`previo` es el dato del año anterior al periodo, para la variación del primer año."""
    r = Resumen(territorio_id, nombre, observaciones)
    if not observaciones:
        r.anios_sin_dato = sorted(pedidos)
        return r
    anios = {o.anio for o in observaciones}
    r.anios_sin_dato = sorted(pedidos - anios) if pedidos else []
    # con más de dos años, los datos mensuales o trimestrales se resumen por año
    if frecuencia != "anual" and len(anios) > 2 and medida != "tasa":
        r.observaciones, r.agregado_anual = anualizar(observaciones), True
    obs = r.observaciones
    r.inicio, r.fin = obs[0], obs[-1]
    r.maximo = max(obs, key=lambda o: o.valor)
    r.minimo = min(obs, key=lambda o: o.valor)
    anuales = all(o.periodo.isdigit() for o in obs)
    if len(obs) < 2:
        # Un índice solo dice algo comparado: la inflación de 1923 es el índice de 1923 frente al de 1922.
        if medida == "indice" and anuales and previo and previo.anio == obs[0].anio - 1:
            r.variacion = cambios_anuales(previo, obs)
        return r
    anios_transcurridos = anios_entre(r.inicio.periodo, r.fin.periodo)
    if medida in ("nivel", "indice"):
        r.variacion = {"variacion_pct": variacion_porcentual(r.inicio.valor, r.fin.valor),
                       "tasa_media_anual": tasa_media_compuesta(r.inicio.valor, r.fin.valor, anios_transcurridos)}
        # Año a año (solo series anuales cortas): con un índice del PIB se ven la caída y la recuperación;
        # con un índice de precios, la inflación de cada año (también si se piden solo dos años).
        if anuales and (2 < len(obs) or medida == "indice") and len(obs) <= ANIOS_VARIACION_ANUAL:
            r.variacion.update(cambios_anuales(previo, obs))
        # Con cambios enormes (hiperinflación, PIB por habitante en un siglo) el % es ilegible: se da el factor.
        if r.inicio.valor > 0 and r.fin.valor / r.inicio.valor >= 10:
            r.variacion["factor"] = r.fin.valor / r.inicio.valor
    elif medida == "ratio":
        r.variacion = {"variacion_pp": r.fin.valor - r.inicio.valor}
    if medida in ("nivel", "indice", "ratio"):
        # el pico o el valle a mitad de periodo suelen ser lo importante (paro 2008 → 2013 → 2025)
        for clave_extremo, extremo in (("hasta_maximo", r.maximo), ("hasta_minimo", r.minimo)):
            if extremo not in (r.inicio, r.fin):
                cambio = (extremo.valor - r.inicio.valor if medida == "ratio"
                          else variacion_porcentual(r.inicio.valor, extremo.valor))
                r.variacion[clave_extremo] = (extremo.periodo, cambio)
    if medida == "tasa":
        tasas = [o.valor for o in obs]
        r.variacion = {"media": sum(tasas) / len(tasas)}
        if frecuencia == "anual":
            r.variacion["acumulado_pct"] = crecimiento_acumulado(tasas)
    return r


def evidencia_de_plan(plan, con=None):
    """Calcula la serie que eligió el orquestador (None si no eligió ninguna) y la contrasta
    con las otras fuentes del mismo concepto que encontró."""
    if not plan.serie:
        return None
    con = con or sqlite3.connect(f"file:{SERIES}?mode=ro", uri=True)
    e = calcular(plan.serie.ficha["indicador_id"], plan.serie.territorios, plan.intervalos, con)
    for alternativa in getattr(plan, "contraste", []):
        otra = calcular(alternativa.ficha["indicador_id"], alternativa.territorios, e.intervalos, con, con_agregados=False)
        e.contrastes += contrastar(e, otra)
    if e.contrastes:
        discrepan = [c for c in e.contrastes if not c["coinciden"]]
        e.notas.append(f"Contrastado con {len({c['indicador_id'] for c in e.contrastes})} fuente(s) más: "
                       + ("discrepan en algún año" if discrepan else "los datos coinciden"))
    e.notas += getattr(plan, "notas_territorio", [])
    return e


# ── agregados que la fuente no publica ─────────────────────────────────────
@lru_cache(maxsize=None)
def leer_agregados(ruta=AGREGADOS):
    return json.loads(ruta.read_text(encoding="utf-8"))


METODOS = {
    "suma": "suma de los valores de {componentes}",
    "crecimiento_de_la_suma": ("tasa calculada sobre la suma del PIB real (USD constantes) de {componentes}: "
                               "(suma del año / suma del año anterior − 1) × 100, que equivale a ponderar cada región "
                               "por su PIB; es el método con el que el Banco Mundial calcula sus propias regiones"),
    "cociente_de_sumas": "suma del PIB real de {componentes} dividida por la suma de su población",
}


def valores_anuales(con, indicador_id, territorio_id, desde, hasta):
    return dict(con.execute("SELECT anio, valor FROM observaciones WHERE indicador_id = ? AND territorio_id = ? "
                            "AND anio BETWEEN ? AND ?", (indicador_id, territorio_id, desde, hasta)))


def suma_componentes(con, indicador_id, componentes, desde, hasta):
    """{año: suma} solo para los años en que todos los componentes tienen dato."""
    series = [valores_anuales(con, indicador_id, t, desde, hasta) for t in componentes]
    comunes = set.intersection(*(set(s) for s in series))
    return {a: sum(s[a] for s in series) for a in sorted(comunes)}


def agregar(con, agregado, indicador_id, pedidos):
    """Observaciones del agregado para los años pedidos, o None si el indicador no tiene método."""
    regla = agregado["metodos"].get(indicador_id)
    if not regla or not pedidos:
        return None
    comps, desde, hasta = agregado["componentes"], min(pedidos), max(pedidos)
    if regla["metodo"] == "suma":
        valores = suma_componentes(con, indicador_id, comps, desde, hasta)
    elif regla["metodo"] == "crecimiento_de_la_suma":
        niveles = suma_componentes(con, regla["nivel"], comps, desde - 1, hasta)
        valores = {a: variacion_porcentual(niveles[a - 1], niveles[a]) for a in niveles if a - 1 in niveles and a >= desde}
    elif regla["metodo"] == "cociente_de_sumas":
        num = suma_componentes(con, regla["numerador"], comps, desde, hasta)
        den = suma_componentes(con, regla["denominador"], comps, desde, hasta)
        valores = {a: num[a] / den[a] for a in num if den.get(a)}
    else:
        raise ValueError(f"método de agregación desconocido: {regla['metodo']}")
    ubicacion = f"calculado: {regla['metodo']} de {' + '.join(comps)}"
    return [Observacion(str(a), a, v, None, ubicacion) for a, v in sorted(valores.items()) if a in pedidos]


def anadir_agregados(e, con, territorios, pedidos):
    for agregado in leer_agregados()["agregados"]:
        if not set(agregado["componentes"]) <= set(territorios):
            continue
        regla = agregado["metodos"].get(e.indicador_id)
        comps = ", ".join(r.nombre for r in e.resumenes if r.territorio_id in agregado["componentes"])
        if not regla:
            e.notas.append(f"{agregado['nombre']}: no se agrega para este indicador porque {agregado['sin_metodo']}")
            continue
        observaciones = agregar(con, agregado, e.indicador_id, pedidos)
        if not observaciones:
            continue
        metodo = METODOS[regla["metodo"]].format(componentes=comps)
        e.resumenes.append(resumir(agregado["id"], agregado["nombre"], observaciones, e.medida, "anual", pedidos))
        e.agregados.append({"id": agregado["id"], "nombre": agregado["nombre"], "componentes": agregado["componentes"],
                            "incluye": agregado["incluye"], "excluye": agregado["excluye"], "metodo": metodo})
        e.notas.append(f"{agregado['nombre']} es un agregado calculado por el sistema: incluye {agregado['incluye']}; "
                       f"no incluye {agregado['excluye']}. Método: {metodo}")


# ── contraste entre fuentes ────────────────────────────────────────────────
def contrastar(principal, otra):
    """Compara, territorio a territorio y año a año, la serie elegida con otra fuente del mismo concepto.

    Solo se comparan magnitudes homogéneas: misma medida y, si no son porcentajes, misma unidad.
    """
    if principal.medida != otra.medida or (not principal.unidad.startswith("%") and principal.unidad != otra.unidad):
        return []
    en_puntos = principal.unidad.startswith("%")
    contrastes = []
    for r, s in zip(principal.resumenes, otra.resumenes):
        a = {o.anio: o.valor for o in r.observaciones}
        b = {o.anio: o.valor for o in s.observaciones}
        comunes = sorted(set(a) & set(b))
        if not comunes:
            continue
        difs = {anio: b[anio] - a[anio] if en_puntos else variacion_porcentual(a[anio], b[anio]) for anio in comunes if en_puntos or a[anio]}
        if not difs:
            continue
        anio_max = max(difs, key=lambda x: abs(difs[x]))
        coinciden = abs(difs[anio_max]) <= (TOLERANCIA_PUNTOS if en_puntos else 2.0)
        contrastes.append({
            "indicador_id": otra.indicador_id, "nombre": otra.nombre, "unidad": otra.unidad, "fuente": otra.fuente,
            "institucion": otra.institucion,
            "territorio": r.nombre, "anios_comunes": len(comunes), "coinciden": coinciden,
            "anio_mayor_diferencia": anio_max, "valor_principal": a[anio_max], "valor_otra": b[anio_max],
            "diferencia": difs[anio_max], "en_puntos": en_puntos,
            "serie": [{"periodo": str(x), "valor": b[x]} for x in comunes],
        })
    return contrastes


def texto_contraste(c, fuente_principal):
    unidad = "puntos" if c["en_puntos"] else "%"
    veredicto = "coinciden" if c["coinciden"] else "discrepan"
    return (f"{c['territorio']}: {c['nombre']} [{c['indicador_id']}], {c['unidad']}. En los {c['anios_comunes']} años comunes "
            f"las dos fuentes {veredicto}: la mayor diferencia es de {numero(abs(c['diferencia']), 2)} {unidad} en "
            f"{c['anio_mayor_diferencia']} ({numero(c['valor_principal'])} según {fuente_principal} frente a "
            f"{numero(c['valor_otra'])} según {c['institucion']})")


def quien_publica(institucion, titulo):
    """Nombre corto para atribuir un dato: «Banco Mundial», «Eurostat»… o la base si la firman personas.

    >>> quien_publica("Banco Mundial · World Development Indicators", "PIB real")
    'Banco Mundial'
    >>> quien_publica("Òscar Jordà, Moritz Schularick y Alan M. Taylor · Macrohistory Lab",
    ...               "Jordà-Schularick-Taylor Macrohistory Database, R6 (18 economías avanzadas, 1870–2020)")
    'Jordà-Schularick-Taylor Macrohistory Database'
    """
    primero = (institucion or "").split(" · ")[0]
    return titulo.split(",")[0] if " y " in primero or not primero else primero


SERIES_ENTERAS = {"jst:crisisJST"}   # sin años en la pregunta se miran enteras, no los diez últimos


def calcular(indicador_id, territorios, intervalos, con=None, con_agregados=True):
    """Lee la serie para cada territorio y calcula el resumen y las comparaciones."""
    con = con or sqlite3.connect(f"file:{SERIES}?mode=ro", uri=True)
    meta = con.execute(
        """SELECT i.nombre, i.unidad, i.medida, i.anio_base, i.frecuencia, f.titulo, f.url,
                  f.fecha_descarga, f.ruta, f.institucion
           FROM indicadores i JOIN fuentes f USING (fuente_id) WHERE i.indicador_id = ?""",
        (indicador_id,)).fetchone()
    nombre, unidad, medida, anio_base, frecuencia, fuente, url, fecha, ruta, institucion = meta
    if not intervalos and indicador_id in SERIES_ENTERAS:
        # «¿Cuándo ha tenido España crisis bancarias?»: la respuesta son los años con 1 en toda la serie
        intervalos = [con.execute("SELECT MIN(anio), MAX(anio) FROM observaciones WHERE indicador_id = ?",
                                  (indicador_id,)).fetchone()]
    if not intervalos:   # sin periodo: los diez últimos años con dato
        ultimo = con.execute("SELECT MAX(anio) FROM observaciones WHERE indicador_id = ?", (indicador_id,)).fetchone()[0]
        intervalos = [(ultimo - 9, ultimo)]
    filtro = " OR ".join("anio BETWEEN ? AND ?" for _ in intervalos)
    sql = SQL_OBSERVACIONES.format(filtro=filtro)
    pedidos = {a for d, h in intervalos for a in range(d, h + 1)}

    evidencia = EvidenciaNumerica(indicador_id, nombre, unidad, medida, anio_base, frecuencia,
                                  fuente, url, fecha, ruta, intervalos, [], sql=sql,
                                  institucion=quien_publica(institucion, fuente))
    for t in territorios:
        nombre_t = con.execute("SELECT nombre FROM territorios WHERE territorio_id = ?", (t,)).fetchone()[0]
        nombre_t = TERRITORIOS_DESAPARECIDOS.get(t, (nombre_t,))[0]          # «Former USSR» → «Antigua URSS»
        filas = con.execute(sql, [indicador_id, t, *[x for i in intervalos for x in i]]).fetchall()
        observaciones = [Observacion(*f) for f in filas]
        previo = None
        if medida in ("nivel", "indice") and frecuencia == "anual" and observaciones:
            fila = con.execute("SELECT periodo, anio, valor, estado, ubicacion FROM observaciones "
                               "WHERE indicador_id = ? AND territorio_id = ? AND anio = ?",
                               (indicador_id, t, observaciones[0].anio - 1)).fetchone()
            previo = Observacion(*fila) if fila else None
        evidencia.resumenes.append(resumir(t, nombre_t, observaciones, medida, frecuencia, pedidos, previo))

    if con_agregados:
        anadir_agregados(evidencia, con, territorios, pedidos)
    comparar(evidencia)
    anotar(evidencia)
    return evidencia


def comparar(e):
    """Diferencias entre territorios en el último año común."""
    if len(e.resumenes) < 2:
        return
    base = e.resumenes[0]
    for otro in e.resumenes[1:]:
        comunes = {o.anio for o in base.observaciones} & {o.anio for o in otro.observaciones}
        if not comunes:
            continue
        anio = max(comunes)
        a = next(o.valor for o in base.observaciones if o.anio == anio)
        b = next(o.valor for o in otro.observaciones if o.anio == anio)
        if e.medida in ("nivel", "indice") and b:
            e.comparaciones.append(f"En {anio}, {base.nombre} = {numero(a / b * 100, 1)} % del valor de {otro.nombre}")
        else:
            e.comparaciones.append(f"En {anio}, {base.nombre} − {otro.nombre} = {numero(a - b)} puntos")


def anotar(e):
    if e.indicador_id in SERIES_ENTERAS:
        # una serie de 0 y 1 no se entiende con inicio, fin y máximos: se dice en qué años vale 1
        for r in e.resumenes:
            anios = [o.periodo for o in r.observaciones if o.valor == 1]
            e.notas.append(f"{r.nombre}: empieza una crisis bancaria en " + (", ".join(anios) if anios else "ningún año")
                           + f" (de {r.observaciones[0].periodo} a {r.observaciones[-1].periodo})" if r.observaciones else "")
    for r in e.resumenes:
        if r.territorio_id in TERRITORIOS_DESAPARECIDOS:
            nombre, fin = TERRITORIOS_DESAPARECIDOS[r.territorio_id]
            if any(o.anio > fin for o in r.observaciones):
                e.notas.append(f"{nombre} dejó de existir en {fin}: los datos posteriores son la suma de los "
                               f"países que la formaban, no {nombre}")
        if r.anios_sin_dato:
            e.notas.append(f"{r.nombre}: sin dato para {rango_legible(r.anios_sin_dato)}")
        if r.agregado_anual:
            e.notas.append(f"{r.nombre}: datos {e.frecuencia}es resumidos en medias anuales")
        estados = {ESTADOS[o.estado] for o in r.observaciones if o.estado in ESTADOS}
        if estados:
            e.notas.append(f"{r.nombre}: hay valores marcados como {', '.join(sorted(estados))} por la fuente")
    if e.medida == "tasa":
        e.notas.append("Son tasas de variación: no se suman; el acumulado se obtiene encadenándolas")
    if e.medida == "indice" and "precios" in e.nombre.lower() and any(r.variacion.get("anuales") for r in e.resumenes):
        e.notas.append("El índice no es la inflación: la inflación de cada año es la variación del índice "
                       "respecto al año anterior")


def rango_legible(anios):
    """>>> rango_legible([2008, 2009, 2010, 2015])
    '2008–2010, 2015'
    """
    tramos, inicio = [], anios[0]
    for previo, actual in zip(anios, anios[1:] + [None]):
        if actual != previo + 1 if actual else True:
            tramos.append(str(inicio) if inicio == previo else f"{inicio}–{previo}")
            inicio = actual
    return ", ".join(tramos)


# ── texto para el LLM ──────────────────────────────────────────────────────
def a_texto(e, max_filas=30):
    """Bloque que recibirá el LLM: cifras ya calculadas, unidad, fuente y notas."""
    lineas = [f"SERIE: {e.nombre} [{e.indicador_id}]",
              f"Unidad: {e.unidad} · medida: {e.medida}" + (f" · año base: {e.anio_base}" if e.anio_base else ""),
              f"Fuente: {e.institucion}, «{e.fuente}» ({e.url}), descargado el {e.fecha_descarga}"]
    for r in e.resumenes:
        lineas.append(f"\n{r.nombre} ({r.territorio_id}):")
        if not r.observaciones:
            lineas.append("  sin datos en el periodo")
            continue
        obs = r.observaciones
        if len(obs) > max_filas:
            paso = math.ceil(len(obs) / max_filas)
            obs = obs[::paso] + ([obs[-1]] if obs[-1] is not obs[::paso][-1] else [])
        lineas.append("  " + " · ".join(f"{o.periodo}: {numero(o.valor)}" for o in obs))
        lineas.append(f"  Inicio {r.inicio.periodo}: {numero(r.inicio.valor)} · fin {r.fin.periodo}: {numero(r.fin.valor)}"
                      f" · máximo {r.maximo.periodo}: {numero(r.maximo.valor)} · mínimo {r.minimo.periodo}: {numero(r.minimo.valor)}")
        v = r.variacion
        if "variacion_pct" in v:
            extra = f" (tasa media anual {numero(v['tasa_media_anual'])} %)" if v.get("tasa_media_anual") is not None else ""
            lineas.append(f"  Variación {r.inicio.periodo}–{r.fin.periodo}: {numero(v['variacion_pct'])} %{extra}")
        if "factor" in v:
            lineas.append(f"  El valor de {r.fin.periodo} es {en_palabras(v['factor'])} veces el de {r.inicio.periodo}")
        if v.get("anuales"):
            base = f" (punto de partida, {v['base_anual'][0]}: {numero(v['base_anual'][1])})" if v.get("base_anual") else ""
            lineas.append(f"  Variación de cada año respecto al anterior{base}: "
                          + " · ".join(f"{periodo}: {numero(cambio)} %" for periodo, cambio in v["anuales"]))
        for periodo, factor in v.get("factores_anuales", []):
            lineas.append(f"  En {periodo}, el valor fue {en_palabras(factor)} veces el del año anterior")
        if "variacion_pp" in v:
            lineas.append(f"  Variación {r.inicio.periodo}–{r.fin.periodo}: {numero(v['variacion_pp'])} puntos porcentuales")
        unidad_cambio = "puntos porcentuales" if e.medida == "ratio" else "%"
        for clave_extremo, texto_extremo in (("hasta_maximo", "máximo"), ("hasta_minimo", "mínimo")):
            if clave_extremo in v:
                periodo, cambio = v[clave_extremo]
                lineas.append(f"  De {r.inicio.periodo} al {texto_extremo} ({periodo}): {numero(cambio)} {unidad_cambio}")
        if "media" in v:
            lineas.append(f"  Media del periodo: {numero(v['media'])} %"
                          + (f" · crecimiento acumulado: {numero(v['acumulado_pct'])} %" if "acumulado_pct" in v else ""))
    if e.comparaciones:
        lineas.append("\nComparación: " + "; ".join(e.comparaciones))
    if e.contrastes:
        lineas.append("\nCONTRASTE CON OTRAS FUENTES (si discrepan, menciona las dos y atribuye cada dato):")
        lineas += [f"  {texto_contraste(c, e.institucion)}" for c in e.contrastes]
    if e.notas:
        lineas.append("Notas: " + "; ".join(n.rstrip(".") for n in e.notas))
    return "\n".join(lineas)
