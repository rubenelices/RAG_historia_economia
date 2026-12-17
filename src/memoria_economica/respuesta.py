"""Recorrido completo de una pregunta: plan → cifras → paquete → redacción → comprobación.

Lo usan la web (app/servidor.py) y los scripts de evaluación, para que todos
midan exactamente lo mismo:

    1. El orquestador decide el tipo de pregunta y qué evidencias hacen falta.
    2. El código calcula las cifras (y agregados y contrastes entre fuentes).
    3. Sin evidencia suficiente → abstención literal, sin llamar al LLM.
    4. Con evidencia → se construye el paquete y el LLM redacta (si hay LLM).
    5. La redacción se comprueba. Si tiene cifras sin respaldo o citas que no
       existen, se le devuelve al LLM una vez diciéndole qué quitar (segundo
       intento). Si tampoco pasa, no se muestra y se usa la respuesta sin LLM
       (plan B). El segundo intento solo puede quitar información, nunca
       añadirla: vuelve a pasar la misma comprobación.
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
    correccion: str | None = None         # si el LLM tuvo que reescribir su primera redacción, por qué
    milisegundos: dict = field(default_factory=dict)


def mensaje_de_correccion(mensaje, texto, comprobacion):
    """El mismo paquete de evidencias, más la redacción rechazada y qué hay que quitar.

    >>> from types import SimpleNamespace as N
    >>> m = mensaje_de_correccion("EVIDENCIAS", "Fue en 1930 [1].", N(cifras_sin_respaldo=["1930"], citas_invalidas=[]))
    >>> "1930" in m and m.startswith("EVIDENCIAS")
    True
    """
    problemas = []
    if comprobacion.cifras_sin_respaldo:
        problemas.append("cifras o años que no aparecen en las evidencias: " + ", ".join(comprobacion.cifras_sin_respaldo))
    if comprobacion.citas_invalidas:
        problemas.append("citas que no existen: " + ", ".join(comprobacion.citas_invalidas))
    return (f"{mensaje}\n\nTu respuesta anterior fue:\n«{texto}»\n\n"
            f"No se puede mostrar porque contiene {'; '.join(problemas)}. Reescríbela quitando esos datos "
            "o sustituyéndolos por lo que sí digan las evidencias. No añadas nada que no esté en las evidencias; "
            "si sin esos datos no puedes responder alguna parte, dilo.")


AVISO_CIFRAS = ("\n\nEn el bloque CIFRAS hay datos para años del periodo de la pregunta. Responde con ellos aunque "
                "cubran solo una parte del periodo, y di qué años no tienen dato.")


def hay_cifras_del_periodo(plan, evidencia):
    """¿La pregunta trae años y el bloque [C] tiene algún dato de esos años? Entonces abstenerse del todo está mal."""
    return bool(getattr(plan, "tipo", None) == "numeros" and getattr(plan, "intervalos", None) and evidencia
                and any(r.observaciones for r in evidencia.resumenes))


def responder(pregunta, orquestador, cliente=None):
    """Responde a `pregunta`. `cliente` es el LLM (llm.cargar()); con None se usa el plan B."""
    inicio = time.perf_counter()
    try:
        plan = orquestador.planificar(pregunta, cliente=cliente)   # el LLM también interpreta (fecha acontecimientos)
    except TypeError:                                                # orquestadores de prueba sin ese parámetro
        plan = orquestador.planificar(pregunta)
    evidencia = evidencia_de_plan(plan)
    r = Resultado(pregunta, plan, evidencia, a_texto(evidencia) if evidencia else None)
    r.milisegundos["evidencias"] = round((time.perf_counter() - inicio) * 1000)

    if plan.tipo == "sin_evidencia":
        r.respuesta = generacion.ABSTENCION
        r.milisegundos["total"] = r.milisegundos["evidencias"]
        return r

    apoyos = list(getattr(plan, "apoyos_periodo", []))
    fragmentos = plan.documentos.fragmentos if plan.tipo != "numeros" else apoyos
    r.paquete = generacion.construir(pregunta, fragmentos, r.cifras_texto, plan.tipo,
                                     nota_periodo=getattr(plan, "nota_periodo", None))

    redaccion = time.perf_counter()
    if cliente is not None:
        try:
            texto = cliente.completar(r.paquete.instrucciones, r.paquete.mensaje).strip()
            comprobacion = verificar(texto, r.paquete, pregunta)
            if not comprobacion.correcta:        # segundo intento: se le dice qué quitar
                primera = comprobacion.resumen()
                mensaje = mensaje_de_correccion(r.paquete.mensaje, texto, comprobacion)
                texto = cliente.completar(r.paquete.instrucciones, mensaje).strip()
                comprobacion = verificar(texto, r.paquete, pregunta)
                r.correccion = (f"La primera redacción del LLM no superó la comprobación automática ({primera}); "
                                "se le pidió que la corrigiera sin esos datos.")
            if comprobacion.abstencion and hay_cifras_del_periodo(plan, evidencia):
                # «¿Paro en España entre 1930 y 1940?»: [C] trae 1933-35 y 1939-40, pero el LLM a veces se
                # abstiene del todo. Se le recuerda una vez; si insiste, responde el plan B con las cifras.
                otra = cliente.completar(r.paquete.instrucciones, r.paquete.mensaje + AVISO_CIFRAS).strip()
                otra_comprobacion = verificar(otra, r.paquete, pregunta)
                if otra_comprobacion.correcta and not otra_comprobacion.abstencion:
                    texto, comprobacion = otra, otra_comprobacion
                    r.correccion = "La primera redacción se abstenía aunque había cifras del periodo; se le recordó que las usara."
                else:
                    comprobacion = None          # sin respuesta del LLM: responde el plan B con las cifras
                    r.aviso = "El LLM se abstuvo aunque había cifras del periodo; se muestran esas cifras sin LLM."
            if comprobacion is not None and comprobacion.correcta:
                r.respuesta, r.modo = texto, "llm"
            elif comprobacion is not None:
                r.respuesta_llm_descartada = texto
                r.aviso = (f"La redacción del LLM no superó la comprobación automática ni tras pedirle que la corrigiera "
                           f"({comprobacion.resumen()}) y se muestra la respuesta sin LLM.")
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
