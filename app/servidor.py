"""Servidor de la aplicación: API del RAG y la web del chat.

    GET  /api/estado     cifras del corpus, épocas y estado del LLM
    POST /api/consulta   {"pregunta": "...", "modelo": "ultra"} → plan, evidencias, cifras y respuesta
    GET  /api/proyecto   datos de la página del proyecto (corpus, parámetros, evaluaciones)
    POST /api/valoracion valoración 👍/👎 de una respuesta → eval/resultados/valoraciones.jsonl
    GET  /api/conversaciones  historial de chats guardado en data/conversaciones.json
    PUT  /api/conversaciones  guarda el historial (lo envía la web tras cada pregunta)
    GET  /               la web (app/web/); /proyecto.html es la página del proyecto

El recorrido de cada pregunta está en src/memoria_economica/respuesta.py. Sin
evidencia suficiente, la respuesta es la abstención literal. Con evidencia,
redacta el LLM si está configurado (config/llm.json); si no lo está, si falla
o si su texto no supera la comprobación automática, responde el plan B sin
LLM (src/memoria_economica/sin_llm.py): cifras calculadas por código y frases
literales de las fuentes, todo con cita. Cada respuesta incluye el paquete
exacto que se envía (o enviaría) al LLM y la comprobación de citas y cifras.

Uso:
    python app/servidor.py            # abre http://localhost:8000
    PORT=8001 python app/servidor.py  # en otro puerto, si el 8000 está ocupado
"""

import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica import llm  # noqa: E402
from memoria_economica.calculo import en_palabras  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402
from memoria_economica.respuesta import responder  # noqa: E402

sys.path.insert(0, str(RAIZ / "app"))
import datos_proyecto  # noqa: E402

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
    {"id": "reciente", "nombre": "Economía reciente", "desde": 2016, "hasta": 2025,
     "pregunta": "¿Qué efectos económicos tuvo la guerra comercial entre China y Estados Unidos?"},
]

app = FastAPI(title="La memoria económica")
orquestador = None
config_llm = llm.leer_config()
# Un cliente por cada modelo que se puede elegir en la web (None si falta su clave). Cada pregunta
# la redacta uno solo: el que se eligió para ese chat.
opciones_llm, modelo_por_defecto = llm.leer_modelos()
clientes_llm = {o.id: (llm.ClienteLLM(o.config, registro=llm.REGISTRO) if o.disponible else None) for o in opciones_llm}
cliente_llm = clientes_llm.get(modelo_por_defecto)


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
    modelo: str | None = None      # id de config/llm.json → «modelos»; sin él, el de por defecto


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


CONVERSACIONES = RAIZ / "data" / "conversaciones.json"


@app.get("/api/conversaciones")
def leer_conversaciones():
    """El historial vive en el servidor, no solo en el navegador: así no se pierde al cambiar de puerto o de navegador.

    Guarda también los identificadores de los chats borrados, para que otro navegador
    que aún los tenga no los vuelva a subir.
    """
    vacio = {"conversaciones": [], "borradas": []}
    if not CONVERSACIONES.exists():
        return vacio
    try:
        datos = json.loads(CONVERSACIONES.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return vacio
    return datos if isinstance(datos, dict) else {"conversaciones": datos, "borradas": []}


class Historial(BaseModel):
    conversaciones: list[dict]
    borradas: list[str] = []


@app.put("/api/conversaciones")
def guardar_conversaciones(h: Historial):
    temporal = CONVERSACIONES.with_suffix(".tmp")    # se escribe aparte y se sustituye: nunca queda a medias
    temporal.write_text(json.dumps(h.model_dump(), ensure_ascii=False), encoding="utf-8")
    temporal.replace(CONVERSACIONES)
    return {"guardadas": len(h.conversaciones)}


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
        "llm": {"conectado": cliente_llm is not None, "modelo": config_llm.modelo,
                "respaldo": config_llm.modelos_respaldo, "por_defecto": modelo_por_defecto,
                "modelos": [{"id": o.id, "nombre": o.nombre, "proveedor": o.proveedor, "disponible": o.disponible}
                            for o in opciones_llm]},
    }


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


ANIOS_CONTEXTO = 5   # con un solo año, la gráfica enseña 5 años antes y 5 después


def contexto(con, indicador_id, r):
    """Años de alrededor de un dato anual suelto, solo para dibujarlos: no van al LLM ni a la respuesta."""
    if len(r.observaciones) != 1 or not r.observaciones[0].periodo.isdigit():
        return []
    anio = r.observaciones[0].anio
    filas = con.execute(
        "SELECT periodo, valor FROM observaciones WHERE indicador_id = ? AND territorio_id = ? "
        "AND anio BETWEEN ? AND ? ORDER BY anio",
        (indicador_id, r.territorio_id, anio - ANIOS_CONTEXTO, anio + ANIOS_CONTEXTO)).fetchall()
    serie = [{"periodo": p, "valor": v} for p, v in filas if p.isdigit()]
    return serie if len(serie) > 1 else []


def evidencia_json(e, con=None):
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
            "variacion": {**{k: list(v) if isinstance(v, tuple) else v for k, v in r.variacion.items()},
                          **({"factor_texto": en_palabras(r.variacion["factor"])} if "factor" in r.variacion else {}),
                          **({"factor_anual_texto": en_palabras(r.variacion["factores_anuales"][-1][1])}
                             if r.variacion.get("factores_anuales") else {})},
            "anios_sin_dato": r.anios_sin_dato,
            "contexto": contexto(con, e.indicador_id, r) if con else [],
        } for r in e.resumenes],
        "agregados": e.agregados,
        "contrastes": e.contrastes,
        "institucion": e.institucion,
    }


def aviso_de_modelo(nombre, aviso):
    """El error técnico del proveedor, dicho para quien usa la web: qué modelo falló y qué hacer.

    >>> aviso_de_modelo("Gemma 4 31B", "El LLM no respondió (SinRespuesta: …HTTP 429…)")
    'Gemma 4 31B está saturado ahora mismo en su servicio gratuito; se muestra la respuesta sin LLM. Puedes elegir otro modelo en el desplegable.'
    """
    if "429" in aviso:
        motivo = "está saturado ahora mismo en su servicio gratuito"
    elif "Timeout" in aviso or "sin respuesta" in aviso:
        motivo = "no ha contestado a tiempo"
    else:
        motivo = "ha dado un error"
    return f"{nombre} {motivo}; se muestra la respuesta sin LLM. Puedes elegir otro modelo en el desplegable."


@app.post("/api/consulta")
def consulta(c: Consulta):
    pregunta = c.pregunta.strip()
    if not pregunta:
        raise HTTPException(400, "Escribe una pregunta.")
    if len(pregunta) > 600:
        raise HTTPException(400, "La pregunta es demasiado larga: máximo 600 caracteres.")
    id_modelo = c.modelo if c.modelo in clientes_llm else modelo_por_defecto
    opcion = next(o for o in opciones_llm if o.id == id_modelo)
    cliente = clientes_llm[id_modelo]
    if cliente is None:
        raise HTTPException(400, f"{opcion.nombre} no está disponible: falta la clave {opcion.config.variable_clave} en .env.")
    r = responder(pregunta, obtener_orquestador(), cliente)
    usado = llm.nombre_de_modelo(cliente.ultimo_modelo, opciones_llm) if r.modo == "llm" and cliente.ultimo_modelo else None
    if r.aviso and r.aviso.startswith("El LLM no respondió"):
        r.aviso = aviso_de_modelo(opcion.nombre, r.aviso)
    plan, evidencia, paquete, v = r.plan, r.evidencia, r.paquete, r.verificacion
    return {
        "pregunta": pregunta,
        "tipo": plan.tipo,
        "respuesta": r.respuesta,
        "modo": r.modo,
        "modelo": {"id": id_modelo, "nombre": opcion.nombre,
                   "usado": usado and (usado if usado == opcion.nombre else f"{usado} (respaldo)")},
        "aviso": r.aviso,
        "respuesta_llm_descartada": r.respuesta_llm_descartada,
        "periodo": plan.intervalos,
        "origen_periodo": plan.origen_periodo,
        "territorios": plan.grupos_territorio,
        "territorios_nombres": nombres_territorios(plan, evidencia),
        "motivos": plan.motivos,
        "documentos": [fragmento_json(f) for f in plan.documentos.fragmentos],
        "mejor_puntuacion": plan.documentos.mejor_puntuacion,
        "cifras": evidencia_json(evidencia, obtener_orquestador().con) if evidencia else None,
        "cifras_texto": r.cifras_texto,
        "paquete_llm": paquete and {"instrucciones": paquete.instrucciones, "mensaje": paquete.mensaje,
                                    "caracteres": paquete.caracteres, "tokens_aproximados": paquete.tokens_aproximados},
        "verificacion": v and {"correcta": v.correcta, "resumen": v.resumen(), "cifras_comprobadas": v.cifras_comprobadas,
                               "cifras_sin_respaldo": v.cifras_sin_respaldo, "citas_invalidas": v.citas_invalidas},
        "milisegundos": r.milisegundos["total"],
        "tiempos": r.milisegundos,
    }


app.mount("/", StaticFiles(directory=RAIZ / "app" / "web", html=True), name="web")

if __name__ == "__main__":
    obtener_orquestador()
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
