"""Datos de la página del proyecto, leídos en el momento de los ficheros reales.

Nada está escrito a mano: si se añade un documento o se repite una
evaluación, la página lo refleja al recargar.
"""

import csv
import json
import re
import sqlite3
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PROCESADOS = RAIZ / "data" / "processed"
RESULTADOS = RAIZ / "eval" / "resultados"

HITOS = [
    ("patron_oro_entreguerras", "Patrón oro y entreguerras", 1900, 1929),
    ("gran_depresion", "Gran Depresión", 1929, 1939),
    ("bretton_woods_posguerra", "Bretton Woods y posguerra", 1944, 1971),
    ("petroleo_estanflacion_deuda_latam", "Petróleo, estanflación y deuda", 1973, 1989),
    ("globalizacion_integracion_euro", "Globalización y euro", 1990, 2007),
    ("crisis_2008", "Crisis de 2008", 2007, 2014),
    ("deuda_europea", "Crisis de deuda europea", 2010, 2015),
    ("covid", "Pandemia", 2020, 2023),
    ("reciente", "Economía reciente", 2016, 2025),
    ("espana", "España (transversal)", 1959, 2025),
    ("pensamiento_economico", "Pensamiento económico (transversal)", 1900, 2025),
    ("conceptos_basicos", "Conceptos básicos (transversal)", 1900, 2025),
]


def solo_lectura(ruta):
    return sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)


def leer_csv(nombre):
    ruta = RESULTADOS / nombre
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def leer_json(nombre):
    ruta = RESULTADOS / nombre
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None


def contar_tests():
    """Funciones test_ de tests/ más los ejemplos de los doctests de src/."""
    unitarios = sum(len(re.findall(r"^def test_", p.read_text(encoding="utf-8"), re.M))
                    for p in (RAIZ / "tests").glob("test_*.py"))
    doctests = sum(len(re.findall(r'^\s+""">>>|^\s+>>> ', p.read_text(encoding="utf-8"), re.M)) > 0
                   for p in (RAIZ / "src").rglob("*.py"))
    return {"unitarios": unitarios, "modulos_con_doctest": doctests}


def datos():
    corpus = solo_lectura(PROCESADOS / "corpus.db")
    series = solo_lectura(PROCESADOS / "economia.db")
    config = json.loads((RAIZ / "config" / "recuperacion.json").read_text(encoding="utf-8"))

    por_hito = {h: (d, f) for h, d, f in corpus.execute(
        "SELECT hito, COUNT(DISTINCT documento_id), COUNT(*) FROM fragmentos JOIN documentos USING (documento_id) GROUP BY hito")}
    hitos = [{"id": h, "nombre": n, "desde": a, "hasta": b,
              "documentos": por_hito.get(h, (0, 0))[0], "fragmentos": por_hito.get(h, (0, 0))[1]}
             for h, n, a, b in HITOS]

    def agrupar(columna):
        return [{"clave": k, "documentos": d, "fragmentos": f} for k, d, f in corpus.execute(
            f"SELECT {columna}, COUNT(DISTINCT documento_id), COUNT(*) FROM fragmentos "
            f"JOIN documentos USING (documento_id) GROUP BY {columna} ORDER BY 3 DESC")]

    fuentes_series = [{"institucion": i, "indicadores": n, "observaciones": o, "desde": a, "hasta": b}
                      for i, n, o, a, b in series.execute(
        """SELECT f.institucion, COUNT(DISTINCT i.indicador_id), COUNT(o.observacion_id), MIN(o.anio), MAX(o.anio)
           FROM indicadores i JOIN fuentes f USING (fuente_id) JOIN observaciones o USING (indicador_id)
           GROUP BY f.institucion ORDER BY 3 DESC""")]

    calibracion = [{"grupo": f["grupo"], "pregunta": f["pregunta"], "puntuacion": float(f["mejor_puntuacion"])}
                   for f in leer_csv("calibracion_umbral.csv")]
    fichas = leer_csv("evaluacion_fichas.csv")
    planes = leer_csv("planes_orquestador.csv")
    respuestas = leer_csv("evaluacion_respuestas.csv")

    def fraccion(columna):
        filas = [r[columna] for r in respuestas if r.get(columna) not in (None, "")]
        return {"bien": sum(v == "True" for v in filas), "total": len(filas)}

    cifras = [r["cifras_ok"].split("/") for r in respuestas if "/" in (r.get("cifras_ok") or "")]

    return {
        "cifras": {
            "documentos": corpus.execute("SELECT COUNT(*) FROM documentos").fetchone()[0],
            "palabras": corpus.execute("SELECT SUM(n_palabras) FROM documentos").fetchone()[0],
            "fragmentos": corpus.execute("SELECT COUNT(*) FROM fragmentos").fetchone()[0],
            "indicadores": series.execute("SELECT COUNT(*) FROM indicadores").fetchone()[0],
            "territorios": series.execute("SELECT COUNT(DISTINCT territorio_id) FROM observaciones").fetchone()[0],
            "observaciones": series.execute("SELECT COUNT(*) FROM observaciones").fetchone()[0],
            "ficheros": sum(1 for _ in csv.DictReader((RAIZ / "fuentes" / "inventario.csv").open(encoding="utf-8"))),
        },
        "hitos": hitos,
        "por_tipo": agrupar("tipo"),
        "por_idioma": agrupar("idioma"),
        "por_extraccion": agrupar("extraccion"),
        "fuentes_series": fuentes_series,
        "parametros": config,
        "tokens": leer_json("tokens_fragmentos.json"),
        "indices": leer_json("comparacion_indices.json"),
        "calibracion": calibracion,
        "fichas": {"total": len(fichas),
                   "acierto1": sum(f["acierto_1"] == "True" for f in fichas),
                   "acierto3": sum(f["acierto_3"] == "True" for f in fichas)},
        "respuestas": {"abstencion": fraccion("abstencion_ok"), "fidelidad": fraccion("fidelidad_ok"),
                       "recuperacion": fraccion("recuperacion_ok"),
                       "cifras": {"bien": sum(int(a) for a, _ in cifras), "total": sum(int(b) for _, b in cifras)}},
        "orquestador": {"total": len(planes), "aciertos": sum(p["acierto"] == "True" for p in planes),
                        "planes": [{"pregunta": p["pregunta"], "tipo": p["tipo"], "esperado": p["esperado"],
                                    "serie": p["serie"], "acierto": p["acierto"] == "True"} for p in planes]},
        "tests": contar_tests(),
    }
