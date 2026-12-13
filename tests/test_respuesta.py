"""Recorrido completo con un LLM falso: el texto del LLM solo se muestra si supera la comprobación."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_calculo import base, obs  # noqa: E402

from memoria_economica.calculo import calcular  # noqa: E402
from memoria_economica.generacion import ABSTENCION  # noqa: E402
from memoria_economica.respuesta import responder  # noqa: E402
from memoria_economica.sin_llm import parrafos_cifras  # noqa: E402

FRAGMENTOS = [
    {"documento_id": "bde", "titulo": "Informe sobre la crisis", "url": "u1", "fecha": "2017", "idioma": "es",
     "texto": "del año anterior. La tasa de paro pasó del 8,2 % en 2007 al 26,1 % en 2013. Además, la", "pagina_inicio": 30, "pagina_fin": 31},
    {"documento_id": "wiki", "titulo": "Gran Recesión", "url": "u2", "fecha": None, "idioma": "es",
     "texto": "La crisis financiera comenzó en 2007 en Estados Unidos con las hipotecas de alto riesgo.", "seccion": "Origen"},
]


class OrquestadorFalso:
    def __init__(self, tipo):
        self.tipo = tipo

    def planificar(self, pregunta):
        return SimpleNamespace(tipo=self.tipo, serie=None, notas_territorio=[],
                               documentos=SimpleNamespace(fragmentos=FRAGMENTOS))


class LLMFalso:
    def __init__(self, texto=None, error=None):
        self.texto, self.error, self.llamadas = texto, error, 0

    def completar(self, instrucciones, mensaje, esquema=None):
        self.llamadas += 1
        if self.error:
            raise self.error
        return self.texto


def test_sin_evidencia_se_abstiene_sin_llamar_al_llm():
    llm = LLMFalso("Algo inventado.")
    r = responder("¿Quién pintó la Gioconda?", OrquestadorFalso("sin_evidencia"), llm)
    assert r.respuesta == ABSTENCION and r.modo == "abstencion" and llm.llamadas == 0 and r.paquete is None


def test_la_redaccion_del_llm_se_muestra_si_sus_citas_y_cifras_se_comprueban():
    texto = "La crisis comenzó en 2007 en Estados Unidos [2] y el paro llegó al 26,1 % en 2013 [1]."
    r = responder("¿Qué pasó en la crisis?", OrquestadorFalso("texto"), LLMFalso(texto))
    assert r.modo == "llm" and r.respuesta == texto and r.verificacion.correcta


def test_una_cifra_inventada_hace_que_se_descarte_y_responda_el_plan_b():
    r = responder("¿Qué pasó en la crisis?", OrquestadorFalso("texto"), LLMFalso("El paro llegó al 27,5 % [3]."))
    assert r.modo == "sin_llm" and r.respuesta_llm_descartada == "El paro llegó al 27,5 % [3]."
    assert "27,5" in r.aviso and r.verificacion.correcta
    assert "[1]" in r.respuesta and "26,1 %" in r.respuesta      # frase literal de la fuente, con su cita


def test_si_el_llm_falla_la_demo_sigue_con_el_plan_b():
    r = responder("¿Qué pasó en la crisis?", OrquestadorFalso("texto"), LLMFalso(error=TimeoutError("30 s")))
    assert r.modo == "sin_llm" and "TimeoutError" in r.aviso and r.respuesta


def test_el_plan_b_de_cifras_cita_C_y_separa_lo_que_no_sabe():
    con = base([("paro", "Tasa de paro", "% de la población activa", "ratio", None, "anual")],
               obs("paro", "ESP", {2008: 11.3, 2013: 26.1, 2015: 22.1}))
    e = calcular("paro", ["ESP"], [(2008, 2015)], con)
    parrafos = parrafos_cifras(e)
    assert parrafos[0].startswith("Según Instituto (Tasa de paro")
    assert "pasó de 11,3 % en 2008 a 22,1 % en 2015 (10,8 puntos porcentuales), con un máximo de 26,1 % en 2013 [C]." in parrafos[0]
    assert parrafos[-1] == ("No dispongo de evidencia suficiente sobre España en 2009–2012, 2014: "
                            "la serie no tiene dato para esos años.")
