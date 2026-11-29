"""Capa de cálculo determinista: de una serie elegida a cifras citables.

El LLM nunca calcula. Aquí se leen las observaciones con SQL y se obtienen
inicio, fin, máximo, mínimo y la variación que corresponde a cada tipo de
medida, sin mezclar conceptos:

    nivel / índice  → variación en % y tasa media anual compuesta
    ratio (un %)    → variación en puntos porcentuales (no en %)
    tasa (variación)→ media del periodo y crecimiento acumulado; nunca se suman

Cada cifra conserva su procedencia (fichero, ubicación) y la consulta SQL
queda guardada para poder repetirla.
"""

import math
import sqlite3
from dataclasses import dataclass, field

from .embeddings import RAIZ

SERIES = RAIZ / "data" / "processed" / "economia.db"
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
    """
    if valor is None:
        return "—"
    if decimales is None:
        decimales = 0 if abs(valor) >= 1000 else 1 if abs(valor) >= 10 else 2
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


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


def resumir(territorio_id, nombre, observaciones, medida, frecuencia, pedidos):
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
    if len(obs) < 2:
        return r
    anios_transcurridos = anios_entre(r.inicio.periodo, r.fin.periodo)
    if medida in ("nivel", "indice"):
        r.variacion = {"variacion_pct": variacion_porcentual(r.inicio.valor, r.fin.valor),
                       "tasa_media_anual": tasa_media_compuesta(r.inicio.valor, r.fin.valor, anios_transcurridos)}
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
    """Atajo: calcula la serie que eligió el orquestador (None si no eligió ninguna)."""
    if not plan.serie:
        return None
    return calcular(plan.serie.ficha["indicador_id"], plan.serie.territorios, plan.intervalos, con)


def calcular(indicador_id, territorios, intervalos, con=None):
    """Lee la serie para cada territorio y calcula el resumen y las comparaciones."""
    con = con or sqlite3.connect(f"file:{SERIES}?mode=ro", uri=True)
    meta = con.execute(
        """SELECT i.nombre, i.unidad, i.medida, i.anio_base, i.frecuencia, f.titulo, f.url,
                  f.fecha_descarga, f.ruta
           FROM indicadores i JOIN fuentes f USING (fuente_id) WHERE i.indicador_id = ?""",
        (indicador_id,)).fetchone()
    nombre, unidad, medida, anio_base, frecuencia, fuente, url, fecha, ruta = meta
    if not intervalos:   # sin periodo: los diez últimos años con dato
        ultimo = con.execute("SELECT MAX(anio) FROM observaciones WHERE indicador_id = ?", (indicador_id,)).fetchone()[0]
        intervalos = [(ultimo - 9, ultimo)]
    filtro = " OR ".join("anio BETWEEN ? AND ?" for _ in intervalos)
    sql = SQL_OBSERVACIONES.format(filtro=filtro)
    pedidos = {a for d, h in intervalos for a in range(d, h + 1)}

    evidencia = EvidenciaNumerica(indicador_id, nombre, unidad, medida, anio_base, frecuencia,
                                  fuente, url, fecha, ruta, intervalos, [], sql=sql)
    for t in territorios:
        nombre_t = con.execute("SELECT nombre FROM territorios WHERE territorio_id = ?", (t,)).fetchone()[0]
        filas = con.execute(sql, [indicador_id, t, *[x for i in intervalos for x in i]]).fetchall()
        observaciones = [Observacion(*f) for f in filas]
        evidencia.resumenes.append(resumir(t, nombre_t, observaciones, medida, frecuencia, pedidos))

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
    for r in e.resumenes:
        if r.anios_sin_dato:
            e.notas.append(f"{r.nombre}: sin dato para {rango_legible(r.anios_sin_dato)}")
        if r.agregado_anual:
            e.notas.append(f"{r.nombre}: datos {e.frecuencia}es resumidos en medias anuales")
        estados = {ESTADOS[o.estado] for o in r.observaciones if o.estado in ESTADOS}
        if estados:
            e.notas.append(f"{r.nombre}: hay valores marcados como {', '.join(sorted(estados))} por la fuente")
    if e.medida == "tasa":
        e.notas.append("Son tasas de variación: no se suman; el acumulado se obtiene encadenándolas")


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
              f"Fuente: {e.fuente} ({e.url}), descargado el {e.fecha_descarga}"]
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
    if e.notas:
        lineas.append("Notas: " + "; ".join(e.notas))
    return "\n".join(lineas)
