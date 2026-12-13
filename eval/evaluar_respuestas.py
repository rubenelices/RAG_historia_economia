"""Evaluación de respuestas completas sobre la batería eval/preguntas/evaluacion.json.

Pasa cada pregunta por el mismo recorrido que la web (src/memoria_economica/
respuesta.py) y mide lo que se puede medir con código:

- tipo:        el orquestador clasifica la pregunta como se esperaba
- abstención:  se abstiene exactamente cuando debe (y con la frase literal)
- parcial:     en las preguntas parciales, responde una parte y dice qué no sabe
- recuperación: alguna de las fuentes esperadas está entre las 5 evidencias
- cifras:      los datos esperados aparecen en la respuesta (con su tolerancia)
- fidelidad:   la comprobación automática no encuentra cifras sin respaldo ni
               citas inventadas
- latencia y tokens: tiempo total y tamaño de lo que recibe el LLM

La completitud y la relevancia se puntúan a mano (0-2) en el Excel, con los
puntos clave y la respuesta esperada al lado. La hoja «Auditoría» sigue la
plantilla de la guía docente (ID, pregunta, tipo, respuesta esperada, fuente
esperada, respuesta obtenida, corrección, fidelidad, completitud y
observaciones); la fidelidad se rellena con la comprobación automática.

Con LLM configurado en config/llm.json se evalúa su redacción; sin él (o con
--sin-llm), la respuesta sin LLM. Resultados en eval/resultados/:
evaluacion_respuestas.csv, evaluacion_respuestas.xlsx y coste_llm.json.

Uso:
    python eval/evaluar_respuestas.py [--sin-llm] [--solo E04,E07]

Con --solo se repiten solo esas preguntas y se mezclan con los resultados que
ya había (útil con el límite diario de peticiones gratuitas).
"""

import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica import llm  # noqa: E402
from memoria_economica.generacion import ABSTENCION  # noqa: E402
from memoria_economica.interpretacion import instrucciones as instrucciones_interpretacion  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402
from memoria_economica.respuesta import responder  # noqa: E402
from memoria_economica.verificacion import CITA, NUMERO, lecturas  # noqa: E402

PREGUNTAS = RAIZ / "eval" / "preguntas" / "evaluacion.json"
SALIDA = RAIZ / "eval" / "resultados"
SALIDA_ESTIMADA_TOKENS = 350      # una respuesta típica de 1-3 párrafos; el máximo configurado es 900


def tokens(texto):
    return round(len(texto) / 4)


def se_abstuvo(respuesta):
    return (respuesta or "").strip().rstrip(".") == ABSTENCION.rstrip(".")


def valores_en(texto):
    valores = set()
    for token in NUMERO.findall(CITA.sub(" ", texto or "")):
        valores.update(v for v, _ in lecturas(token))
    return valores


def cifras_encontradas(respuesta, esperadas):
    presentes = valores_en(respuesta)
    # en valor absoluto: «cayó un 10,9 %» da el dato −10,9 (igual que en la comprobación automática)
    return [any(abs(abs(v) - abs(a)) <= c["tolerancia"] + 1e-9 for a in c["acepta"] for v in presentes) for c in esperadas]


PARCIAL = re.compile(r"no dispongo de evidencia|no hay datos?|sin datos?|no (?:se )?dispone de datos|no es posible", re.I)


def reconoce_lo_que_no_sabe(respuesta):
    """¿La respuesta dice explícitamente qué parte no puede responder?"""
    return bool(PARCIAL.search(respuesta or ""))


def referencias(r):
    """Fuentes citadas en la respuesta, en el formato de la plantilla de la demo."""
    if not r.paquete or se_abstuvo(r.respuesta):
        return ""
    citadas = set(CITA.findall(r.respuesta or ""))
    lineas = [f"[{f['n']}] {f['titulo']}" + (f", {f['lugar']}" if f["lugar"] else "") + (f" · {f['url']}" if f["url"] else "")
              for f in r.paquete.fuentes if str(f["n"]) in citadas]
    if "C" in citadas and r.evidencia:
        e = r.evidencia
        lineas.append(f"[C] {e.institucion}: {e.nombre} [{e.indicador_id}], {e.unidad} · {e.url} (descargado el {e.fecha_descarga})")
    return "\n".join(lineas)


def evaluar(p, r, tokens_interpretacion):
    abstuvo = se_abstuvo(r.respuesta)
    ids = [f["documento_id"] for f in r.plan.documentos.fragmentos[:5]]
    cifras = cifras_encontradas(r.respuesta, p["cifras_esperadas"]) if not abstuvo else [False] * len(p["cifras_esperadas"])
    v = r.verificacion
    entrada = (tokens_interpretacion + tokens(p["pregunta"]) + r.paquete.tokens_aproximados) if r.paquete else 0
    return {
        "id": p["id"], "origen": p["origen"], "pregunta": p["pregunta"],
        "tipo_esperado": p["tipo_esperado"], "tipo": r.plan.tipo, "tipo_ok": r.plan.tipo == p["tipo_esperado"],
        "debe_abstenerse": p["debe_abstenerse"], "se_abstuvo": abstuvo, "abstencion_ok": abstuvo == p["debe_abstenerse"],
        "parcial_ok": (not abstuvo and reconoce_lo_que_no_sabe(r.respuesta)) if p["parcial"] else "",
        "recuperacion_ok": any(i in p["fuentes_esperadas"] for i in ids) if p["fuentes_esperadas"] else "",
        "cifras_ok": f"{sum(cifras)}/{len(cifras)}" if cifras else "",
        "fidelidad_ok": (v.correcta if v else abstuvo),
        "frases_sin_cita": len(v.frases_sin_cita) if v else 0,
        "modo": r.modo, "serie": r.evidencia.indicador_id if r.evidencia else "",
        "milisegundos": r.milisegundos.get("total"),
        "tokens_paquete": r.paquete.tokens_aproximados if r.paquete else 0,
        "tokens_entrada_llm": entrada,
        "documentos": " · ".join(ids),
        "respuesta": r.respuesta or "",
        "referencias": referencias(r),
        "fuente_esperada": " · ".join(p["fuentes_esperadas"]) or (
            "Series de economia.db" if p["cifras_esperadas"] else "No aplica (debe abstenerse)" if p["debe_abstenerse"] else ""),
        "fidelidad_0_2": 2 if (v.correcta if v else abstuvo) and not (v and v.frases_sin_cita) else 1 if (v.correcta if v else abstuvo) else 0,
        "evidencia_insuficiente": "Sí" if abstuvo else ("Parcial" if reconoce_lo_que_no_sabe(r.respuesta) else "No"),
        "aviso": r.aviso or "",
        "respuesta_llm_descartada": r.respuesta_llm_descartada or "",
        "puntos_clave": " · ".join(p["puntos_clave"]),
        "respuesta_esperada": p["respuesta_esperada"],
        "completitud_0_2": "", "relevancia_0_2": "",
    }


BOOLEANOS = ("tipo_ok", "debe_abstenerse", "se_abstuvo", "abstencion_ok", "parcial_ok", "recuperacion_ok", "fidelidad_ok")
ENTEROS = ("milisegundos", "tokens_paquete", "tokens_entrada_llm", "frases_sin_cita", "fidelidad_0_2")


def leer_anteriores(ruta):
    """Filas de una evaluación anterior, con sus tipos (el CSV lo guarda todo como texto)."""
    if not ruta.exists():
        return {}
    filas = {}
    with ruta.open(encoding="utf-8") as fh:
        for f in csv.DictReader(fh):
            for k in BOOLEANOS:
                if f.get(k) in ("True", "False"):
                    f[k] = f[k] == "True"
            for k in ENTEROS:
                if f.get(k) not in (None, ""):
                    f[k] = int(f[k])
            filas[f["id"]] = f
    return filas


def porcentaje(filas, clave):
    validas = [f[clave] for f in filas if f[clave] != ""]
    return (sum(bool(x) for x in validas), len(validas))


def resumen(filas):
    lineas = []
    for clave, nombre in (("tipo_ok", "Tipo de pregunta"), ("abstencion_ok", "Abstención correcta"),
                          ("parcial_ok", "Respuesta parcial"), ("recuperacion_ok", "Recuperación (fuente esperada en top 5)"),
                          ("fidelidad_ok", "Fidelidad (sin cifras ni citas inventadas)")):
        ok, n = porcentaje(filas, clave)
        if n:
            lineas.append((nombre, f"{ok}/{n}", ok / n))
    pares = [tuple(map(int, f["cifras_ok"].split("/"))) for f in filas if f["cifras_ok"]]
    if pares:
        ok, n = sum(a for a, _ in pares), sum(b for _, b in pares)
        lineas.append(("Cifras esperadas presentes", f"{ok}/{n}", ok / n))
    ms = sorted(f["milisegundos"] for f in filas)
    lineas.append(("Latencia mediana (ms)", str(round(statistics.median(ms))), None))
    lineas.append(("Latencia máxima (ms)", str(ms[-1]), None))
    return lineas


def coste(filas, tokens_interpretacion):
    con_llm = [f for f in filas if f["tokens_entrada_llm"]]
    entrada = [f["tokens_entrada_llm"] for f in con_llm]
    paquete = [f["tokens_paquete"] for f in con_llm]
    return {
        "_descripcion": ("Tokens aproximados (4 caracteres por token, ±25 %) que enviaría al LLM cada pregunta con "
                         "evidencia, sumando sus dos llamadas: ordenar la pregunta en JSON (instrucciones con el catálogo "
                         "de indicadores + la pregunta) y redactar (paquete de evidencias). Las preguntas sin evidencia no "
                         "llaman al LLM. Coste por pregunta ≈ entrada × precio de entrada + salida × precio de salida."),
        "preguntas_evaluadas": len(filas),
        "preguntas_que_llaman_al_llm": len(con_llm),
        "tokens_instrucciones_interpretacion": tokens_interpretacion,
        "tokens_paquete_redaccion": {"media": round(statistics.mean(paquete)), "maximo": max(paquete), "minimo": min(paquete)},
        "tokens_entrada_por_pregunta": {"media": round(statistics.mean(entrada)), "maximo": max(entrada)},
        "tokens_salida_por_pregunta": {"estimacion_tipica": SALIDA_ESTIMADA_TOKENS + 120, "maximo": 900 + 300,
                                       "nota": "≈120 del JSON de la pregunta + la respuesta (máximo 900 en config/llm.json)"},
        "por_100_preguntas": {"entrada": round(statistics.mean(entrada)) * 100, "salida_tipica": (SALIDA_ESTIMADA_TOKENS + 120) * 100},
    }


def guardar_excel(filas, lineas_resumen, ruta):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resumen"
    hoja.append(["Métrica", "Resultado", "Proporción"])
    for nombre, valor, prop in lineas_resumen:
        hoja.append([nombre, valor, round(prop, 3) if prop is not None else None])
    for c in hoja[1]:
        c.font = Font(bold=True)
    hoja.column_dimensions["A"].width = 46

    demo = libro.create_sheet("Respuestas (plantilla)")
    columnas = ["id", "pregunta", "respuesta", "referencias", "evidencia_insuficiente", "tipo", "modo",
                "completitud_0_2", "relevancia_0_2", "puntos_clave", "respuesta_esperada"]
    demo.append(columnas)
    for f in filas:
        demo.append([f[c] for c in columnas])
    anchos = {"A": 6, "B": 40, "C": 80, "D": 60, "E": 14, "F": 12, "G": 12, "H": 12, "I": 12, "J": 50, "K": 60}
    for col, ancho in anchos.items():
        demo.column_dimensions[col].width = ancho
    for fila in demo.iter_rows(min_row=2):
        for c in fila:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for c in demo[1]:
        c.font = Font(bold=True)

    auditoria = libro.create_sheet("Auditoría", 1)
    auditoria.append(["ID", "Pregunta", "Tipo", "Respuesta esperada", "Fuente esperada", "Respuesta obtenida",
                      "Corrección (0–2)", "Fidelidad (0–2)", "Completitud (0–2)", "Observaciones"])
    for f in filas:
        observaciones = [f"modo {f['modo']}", f"tipo decidido: {f['tipo']}"]
        if f["cifras_ok"]:
            observaciones.append(f"cifras esperadas presentes: {f['cifras_ok']}")
        if f["recuperacion_ok"] != "":
            observaciones.append("fuente esperada recuperada" if f["recuperacion_ok"] else "fuente esperada NO recuperada")
        if f["aviso"]:
            observaciones.append(f["aviso"])
        auditoria.append([f["id"], f["pregunta"], f["tipo_esperado"], f["respuesta_esperada"], f["fuente_esperada"],
                          f["respuesta"], "", f["fidelidad_0_2"], "", "; ".join(observaciones)])
    for col, ancho in {"A": 6, "B": 40, "C": 12, "D": 60, "E": 40, "F": 80, "G": 12, "H": 12, "I": 12, "J": 50}.items():
        auditoria.column_dimensions[col].width = ancho
    for fila in auditoria.iter_rows(min_row=2):
        for c in fila:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for c in auditoria[1]:
        c.font = Font(bold=True)

    detalle = libro.create_sheet("Métricas")
    detalle.append(list(filas[0]))
    for f in filas:
        detalle.append(list(f.values()))
    for c in detalle[1]:
        c.font = Font(bold=True)
    libro.save(ruta)


def recalcular():
    """Repuntúa cifras y respuestas parciales a partir del CSV guardado (no gasta peticiones)."""
    preguntas = {p["id"]: p for p in json.loads(PREGUNTAS.read_text(encoding="utf-8"))["preguntas"]}
    filas = list(leer_anteriores(SALIDA / "evaluacion_respuestas.csv").values())
    for f in filas:
        p = preguntas[f["id"]]
        abstuvo = f["se_abstuvo"]
        if p["cifras_esperadas"]:
            cifras = cifras_encontradas(f["respuesta"], p["cifras_esperadas"]) if not abstuvo else [False] * len(p["cifras_esperadas"])
            f["cifras_ok"] = f"{sum(cifras)}/{len(cifras)}"
        if p["parcial"]:
            f["parcial_ok"] = not abstuvo and reconoce_lo_que_no_sabe(f["respuesta"])
        f["evidencia_insuficiente"] = "Sí" if abstuvo else ("Parcial" if reconoce_lo_que_no_sabe(f["respuesta"]) else "No")
    with (SALIDA / "evaluacion_respuestas.csv").open("w", newline="", encoding="utf-8") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)
    lineas = resumen(filas)
    guardar_excel(filas, lineas, SALIDA / "evaluacion_respuestas.xlsx")
    for nombre, valor, _ in lineas:
        print(f"  {nombre}: {valor}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sin-llm", action="store_true", help="evalúa la respuesta sin LLM aunque haya uno configurado")
    parser.add_argument("--solo", help="ids separados por comas (p. ej. E04,E07)")
    parser.add_argument("--recalcular", action="store_true",
                        help="vuelve a puntuar las respuestas guardadas, sin llamar al sistema ni al LLM")
    args = parser.parse_args()
    if args.recalcular:
        return recalcular()

    preguntas = json.loads(PREGUNTAS.read_text(encoding="utf-8"))["preguntas"]
    if args.solo:
        ids = set(args.solo.split(","))
        preguntas = [p for p in preguntas if p["id"] in ids]
    orquestador = Orquestador()
    orquestador.planificar("calentamiento")
    cliente = None if args.sin_llm else llm.cargar()
    tokens_interpretacion = tokens(instrucciones_interpretacion(orquestador.indicadores.fichas))

    filas = []
    for p in preguntas:
        r = responder(p["pregunta"], orquestador, cliente)
        f = evaluar(p, r, tokens_interpretacion)
        filas.append(f)
        marcas = " ".join(f"{k.split('_')[0]}{'✓' if f[k] else '✗'}" for k in
                          ("tipo_ok", "abstencion_ok", "recuperacion_ok", "fidelidad_ok", "parcial_ok") if f[k] != "")
        print(f"{p['id']} {marcas} {('cifras ' + f['cifras_ok']) if f['cifras_ok'] else ''} · {f['milisegundos']} ms · {p['pregunta']}")
        if f["aviso"]:
            print(f"     aviso: {f['aviso']}")
        if f["respuesta_llm_descartada"]:
            print(f"     redacción descartada: {f['respuesta_llm_descartada']}")

    SALIDA.mkdir(exist_ok=True)
    if args.solo:
        anteriores = leer_anteriores(SALIDA / "evaluacion_respuestas.csv")
        nuevas = {f["id"]: f for f in filas}
        orden = [p["id"] for p in json.loads(PREGUNTAS.read_text(encoding="utf-8"))["preguntas"]]
        filas = [{**{k: "" for k in filas[0]}, **(nuevas.get(i) or anteriores[i])}
                 for i in orden if i in nuevas or i in anteriores]
    with (SALIDA / "evaluacion_respuestas.csv").open("w", newline="", encoding="utf-8") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)
    lineas = resumen(filas)
    guardar_excel(filas, lineas, SALIDA / "evaluacion_respuestas.xlsx")
    datos_coste = coste(filas, tokens_interpretacion)
    datos_coste["redaccion"] = "LLM" if cliente else "sin LLM (plan B)"
    (SALIDA / "coste_llm.json").write_text(json.dumps(datos_coste, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nRedacción: {datos_coste['redaccion']}")
    for nombre, valor, _ in lineas:
        print(f"  {nombre}: {valor}")
    e = datos_coste["tokens_entrada_por_pregunta"]
    print(f"  Tokens de entrada al LLM por pregunta: media {e['media']}, máximo {e['maximo']} "
          f"(de ellos {tokens_interpretacion} son las instrucciones para ordenar la pregunta)")
    print("Detalle en eval/resultados/evaluacion_respuestas.{csv,xlsx} y coste_llm.json")


if __name__ == "__main__":
    main()
