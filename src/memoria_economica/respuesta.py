"""Recorrido completo de una pregunta: plan → cifras → paquete → redacción → comprobación.

Lo usan la web (app/servidor.py) y los scripts de evaluación, para que todos
midan exactamente lo mismo:

    1. El orquestador decide el tipo de pregunta y qué evidencias hacen falta.
    2. El código calcula las cifras (y agregados y contrastes entre fuentes).
    3. Sin evidencia suficiente → abstención literal, sin llamar al LLM.
    4. Con evidencia → se construye el paquete y el LLM redacta (si hay LLM).
    5. La redacción se comprueba: si tiene cifras sin respaldo o citas que no
       existen, no se muestra y se usa la respuesta sin LLM (plan B).
"""

import time
from dataclasses import dataclass, field

from . import generacion, sin_llm
from .calculo import a_texto, evidencia_de_plan
from .verificacion import verificar


@dataclass
class Resultado:
    pregunta: str
    plan: object
    evidencia: object = None
    cifras_texto: str | None = None
    paquete: object = None
    respuesta: str | None = None
    modo: str = "abstencion"              # abstencion | llm | sin_llm | solo_fuentes
    verificacion: object = None
    aviso: str | None = None              # por qué no se usó el LLM, si lo había
    respuesta_llm_descartada: str | None = None
    milisegundos: dict = field(default_factory=dict)


def responder(pregunta, orquestador, cliente=None):
    """Responde a `pregunta`. `cliente` es el LLM (llm.cargar()); con None se usa el plan B."""
    inicio = time.perf_counter()
    plan = orquestador.planificar(pregunta)
    evidencia = evidencia_de_plan(plan)
    r = Resultado(pregunta, plan, evidencia, a_texto(evidencia) if evidencia else None)
    r.milisegundos["evidencias"] = round((time.perf_counter() - inicio) * 1000)

    if plan.tipo == "sin_evidencia":
        r.respuesta = generacion.ABSTENCION
        r.milisegundos["total"] = r.milisegundos["evidencias"]
        return r

    fragmentos = plan.documentos.fragmentos if plan.tipo != "numeros" else []
    r.paquete = generacion.construir(pregunta, fragmentos, r.cifras_texto, plan.tipo)

    redaccion = time.perf_counter()
    if cliente is not None:
        try:
            texto = cliente.completar(r.paquete.instrucciones, r.paquete.mensaje).strip()
            comprobacion = verificar(texto, r.paquete, pregunta)
            if comprobacion.correcta:
                r.respuesta, r.modo = texto, "llm"
            else:
                r.respuesta_llm_descartada = texto
                r.aviso = (f"La redacción del LLM no superó la comprobación automática ({comprobacion.resumen()}) "
                           "y se muestra la respuesta sin LLM.")
        except Exception as error:   # API caída, sin saldo, tiempo agotado…: la demo no se para
            r.aviso = f"El LLM no respondió ({type(error).__name__}: {error}); se muestra la respuesta sin LLM."
    if r.respuesta is None:
        r.respuesta = sin_llm.redactar(pregunta, plan.tipo, evidencia, fragmentos, plan.notas_territorio)
        r.modo = "sin_llm" if r.respuesta else "solo_fuentes"
    r.milisegundos["redaccion"] = round((time.perf_counter() - redaccion) * 1000)

    if r.respuesta:
        r.verificacion = verificar(r.respuesta, r.paquete, pregunta)
    r.milisegundos["total"] = round((time.perf_counter() - inicio) * 1000)
    return r
