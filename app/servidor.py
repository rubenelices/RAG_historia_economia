"""Servidor de la aplicación: API del RAG y la web del chat.

    GET  /api/estado     cifras del corpus, épocas y estado del LLM
    POST /api/consulta   {"pregunta": "..."} → plan, evidencias, cifras y respuesta
    GET  /api/proyecto   datos de la página del proyecto (corpus, parámetros, evaluaciones)
    POST /api/valoracion valoración 👍/👎 de una respuesta → eval/resultados/valoraciones.jsonl
    GET  /               la web (app/web/); /proyecto.html es la página del proyecto

Mientras no haya LLM conectado, la respuesta es la abstención literal cuando
no hay evidencia, un resumen automático de las cifras cuando las hay, y en
todo caso las evidencias que recibiría el modelo.

Uso:
    python app/servidor.py            # abre http://localhost:8000
"""

import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.calculo import a_texto, evidencia_de_plan, numero  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402

sys.path.insert(0, str(RAIZ / "app"))
import datos_proyecto  # noqa: E402

ABSTENCION = "No dispongo de evidencia suficiente para responder."

EPOCAS = [
    {"id": "patron_oro_entreguerras", "nombre": "Patrón oro y entreguerras", "desde": 1900, "hasta": 1929,
     "pregunta": "¿Cómo funcionaba el patrón oro antes de 1914?"},
    {"id": "gran_depresion", "nombre": "Gran Depresión", "desde": 1929, "hasta": 1939,
     "pregunta": "¿Qué factores contribuyeron a la Gran Depresión y qué políticas se adoptaron para combatirla?"},
    {"id": "bretton_woods_posguerra", "nombre": "Bretton Woods", "desde": 1944, "hasta": 1971,
     "pregunta": "¿Cómo cambió el sistema monetario internacional tras Bretton Woods?"},
    {"id": "petroleo_estanflacion_deuda_latam", "nombre": "Petróleo y estanflación", "desde": 1973, "hasta": 1989,
     "pregunta": "¿Qué relación existió entre las crisis del petróleo y la inflación de los años setenta?"},
    {"id": "globalizacion_integracion_euro", "nombre": "Globalización y euro", "desde": 1990, "hasta": 2007,
     "pregunta": "¿Qué establecía el Tratado de Maastricht?"},
    {"id": "crisis_2008", "nombre": "Crisis de 2008", "desde": 2007, "hasta": 2014,
     "pregunta": "¿Cómo evolucionó el desempleo en España entre 2008 y 2015?"},
    {"id": "deuda_europea", "nombre": "Deuda europea", "desde": 2010, "hasta": 2015,
     "pregunta": "¿Qué significó el «whatever it takes» de Draghi?"},
    {"id": "covid", "nombre": "Pandemia", "desde": 2020, "hasta": 2023,
     "pregunta": "¿Cómo evolucionó el PIB real de España durante la pandemia y la recuperación posterior?"},
]

app = FastAPI(title="La memoria económica")
orquestador = None


@app.middleware("http")
async def sin_cache(peticion, siguiente):
    """La web cambia a menudo mientras se desarrolla: que el navegador no guarde copias viejas."""
    respuesta = await siguiente(peticion)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


def obtener_orquestador():
    global orquestador
    if orquestador is None:
        orquestador = Orquestador()
        orquestador.planificar("calentamiento")   # carga el modelo antes de la primera pregunta real
    return orquestador


class Consulta(BaseModel):
    pregunta: str


class Valoracion(BaseModel):
    pregunta: str
    valoracion: int          # 1 útil, -1 no útil
    tipo: str | None = None
    comentario: str | None = None


@app.get("/api/proyecto")
def proyecto():
    return datos_proyecto.datos()


@app.post("/api/valoracion")
def valorar(v: Valoracion):
    """Guarda la valoración para el registro de errores de la evaluación."""
    if v.valoracion not in (1, -1):
        raise HTTPException(400, "La valoración debe ser 1 o -1.")
    registro = {"fecha": datetime.now().isoformat(timespec="seconds"), **v.model_dump()}
    with (RAIZ / "eval" / "resultados" / "valoraciones.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return {"guardada": True}


@app.get("/api/estado")
def estado():
    corpus = sqlite3.connect(f"file:{RAIZ / 'data/processed/corpus.db'}?mode=ro", uri=True)
    series = sqlite3.connect(f"file:{RAIZ / 'data/processed/economia.db'}?mode=ro", uri=True)
    return {
        "documentos": corpus.execute("SELECT COUNT(*) FROM documentos").fetchone()[0],
        "fragmentos": corpus.execute("SELECT COUNT(*) FROM fragmentos").fetchone()[0],
        "indicadores": series.execute("SELECT COUNT(*) FROM indicadores").fetchone()[0],
        "observaciones": series.execute("SELECT COUNT(*) FROM observaciones").fetchone()[0],
        "epocas": EPOCAS,
        "llm": {"conectado": False, "modelo": None},
    }


def resumen_automatico(evidencia):
    """Frase con las cifras principales, sin LLM (plantilla fija)."""
    frases = []
    for r in evidencia.resumenes:
        if not r.observaciones:
            continue
        if evidencia.medida == "tasa":
            v = r.variacion
            frase = f"{r.nombre}: "
            if "acumulado_pct" in v:
                frase += f"crecimiento acumulado de {numero(v['acumulado_pct'])} % entre {r.inicio.periodo} y {r.fin.periodo}, "
            frase += (f"con un mínimo de {numero(r.minimo.valor)} % en {r.minimo.periodo} "
                      f"y un máximo de {numero(r.maximo.valor)} % en {r.maximo.periodo}")
        else:
            frase = (f"{r.nombre}: pasó de {numero(r.inicio.valor)} ({r.inicio.periodo}) a "
                     f"{numero(r.fin.valor)} ({r.fin.periodo})")
            if "hasta_maximo" in r.variacion:
                periodo, cambio = r.variacion["hasta_maximo"]
                frase += f", con un máximo de {numero(r.maximo.valor)} en {periodo}"
        frases.append(frase + ".")
    return " ".join(frases)


def nombres_territorios(plan, evidencia):
    """Nombres legibles: los de la serie elegida o, si no hay, el primero de cada grupo."""
    if evidencia:
        return [r.nombre for r in evidencia.resumenes]
    con = obtener_orquestador().con
    nombres = []
    for grupo in plan.grupos_territorio:
        fila = con.execute("SELECT nombre FROM territorios WHERE territorio_id = ?", (grupo[0],)).fetchone()
        nombres.append(fila[0] if fila else grupo[0])
    return nombres


def fragmento_json(f):
    return {k: f[k] for k in ("fragmento_id", "documento_id", "titulo", "tipo", "idioma", "hito", "fecha",
                               "url", "seccion", "pagina_inicio", "pagina_fin", "texto", "puntuacion")}


def evidencia_json(e):
    return {
        "indicador_id": e.indicador_id, "nombre": e.nombre, "unidad": e.unidad, "medida": e.medida,
        "anio_base": e.anio_base, "frecuencia": e.frecuencia, "fuente": e.fuente, "url": e.url,
        "fecha_descarga": e.fecha_descarga, "sql": e.sql, "comparaciones": e.comparaciones, "notas": e.notas,
        "territorios": [{
            "id": r.territorio_id, "nombre": r.nombre,
            "serie": [{"periodo": o.periodo, "valor": o.valor} for o in r.observaciones],
            "inicio": r.inicio and {"periodo": r.inicio.periodo, "valor": r.inicio.valor},
            "fin": r.fin and {"periodo": r.fin.periodo, "valor": r.fin.valor},
            "maximo": r.maximo and {"periodo": r.maximo.periodo, "valor": r.maximo.valor},
            "minimo": r.minimo and {"periodo": r.minimo.periodo, "valor": r.minimo.valor},
            "variacion": {k: list(v) if isinstance(v, tuple) else v for k, v in r.variacion.items()},
            "anios_sin_dato": r.anios_sin_dato,
        } for r in e.resumenes],
    }


@app.post("/api/consulta")
def consulta(c: Consulta):
    pregunta = c.pregunta.strip()
    if not pregunta:
        raise HTTPException(400, "Escribe una pregunta.")
    if len(pregunta) > 600:
        raise HTTPException(400, "La pregunta es demasiado larga: máximo 600 caracteres.")
    inicio = time.perf_counter()
    plan = obtener_orquestador().planificar(pregunta)
    evidencia = evidencia_de_plan(plan)
    ms = round((time.perf_counter() - inicio) * 1000)

    if plan.tipo == "sin_evidencia":
        respuesta, modo = ABSTENCION, "abstencion"
    elif evidencia:
        respuesta, modo = resumen_automatico(evidencia), "cifras_sin_llm"
    else:
        respuesta, modo = None, "pendiente_llm"

    return {
        "pregunta": pregunta,
        "tipo": plan.tipo,
        "respuesta": respuesta,
        "modo": modo,
        "periodo": plan.intervalos,
        "origen_periodo": plan.origen_periodo,
        "territorios": plan.grupos_territorio,
        "territorios_nombres": nombres_territorios(plan, evidencia),
        "motivos": plan.motivos,
        "documentos": [fragmento_json(f) for f in plan.documentos.fragmentos],
        "mejor_puntuacion": plan.documentos.mejor_puntuacion,
        "cifras": evidencia_json(evidencia) if evidencia else None,
        "cifras_texto": a_texto(evidencia) if evidencia else None,
        "milisegundos": ms,
    }


app.mount("/", StaticFiles(directory=RAIZ / "app" / "web", html=True), name="web")

if __name__ == "__main__":
    obtener_orquestador()
    uvicorn.run(app, host="127.0.0.1", port=8000)
