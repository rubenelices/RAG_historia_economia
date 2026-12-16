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


class LLMQueCorrige(LLMFalso):
    """Primero inventa una cifra; al pedirle la corrección, la quita."""
    def __init__(self, textos):
        super().__init__()
        self.textos, self.mensajes = textos, []

    def completar(self, instrucciones, mensaje, esquema=None):
        self.mensajes.append(mensaje)
        self.llamadas += 1
        return self.textos[self.llamadas - 1]


def test_si_el_llm_corrige_su_cifra_inventada_se_muestra_su_segunda_redaccion():
    llm = LLMQueCorrige(["La crisis empezó en 2007 [2] y el paro llegó al 27,5 % [1].",
                         "La crisis empezó en 2007 [2] y el paro llegó al 26,1 % en 2013 [1]."])
    r = responder("¿Qué pasó en la crisis?", OrquestadorFalso("texto"), llm)
    assert llm.llamadas == 2 and "27,5" in llm.mensajes[1]          # se le dijo qué cifra quitar
    assert r.modo == "llm" and "26,1 %" in r.respuesta and r.verificacion.correcta
    assert "27,5" in r.correccion and r.aviso is None


def test_si_la_redaccion_es_correcta_no_hay_segundo_intento():
    llm = LLMFalso("La crisis comenzó en 2007 en Estados Unidos [2].")
    r = responder("¿Qué pasó en la crisis?", OrquestadorFalso("texto"), llm)
    assert llm.llamadas == 1 and r.modo == "llm" and r.correccion is None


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


class LLMSecuencia(LLMFalso):
    """Devuelve una respuesta distinta en cada llamada."""
    def __init__(self, *textos):
        super().__init__()
        self.textos = list(textos)

    def completar(self, instrucciones, mensaje, esquema=None):
        self.llamadas += 1
        self.ultimo_mensaje = mensaje
        return self.textos.pop(0)


def test_si_se_abstiene_con_cifras_del_periodo_se_le_recuerda_y_si_insiste_responde_el_plan_b(monkeypatch):
    """«¿Paro en España entre 1930 y 1940?»: hay datos de 1933 en [C] y el LLM se abstiene del todo."""
    from memoria_economica import respuesta
    con = base([("jst:paro", "Tasa de paro", "%", "ratio", None, "anual")], obs("jst:paro", "ESP", {1933: 6.21}))
    evidencia = calcular("jst:paro", ["ESP"], [(1930, 1940)], con=con, con_agregados=False)
    monkeypatch.setattr(respuesta, "evidencia_de_plan", lambda plan: evidencia)

    class Orq:
        def planificar(self, pregunta):
            return SimpleNamespace(tipo="numeros", serie=None, notas_territorio=[], intervalos=[(1930, 1940)],
                                   documentos=SimpleNamespace(fragmentos=[]))
    buena = "La tasa de paro de España fue del 6,21 % en 1933 [C]; no hay dato para el resto de años."
    llm = LLMSecuencia(ABSTENCION, buena)
    r = responder("¿Paro en España entre 1930 y 1940?", Orq(), llm)
    assert r.respuesta == buena and r.modo == "llm" and "En el bloque CIFRAS hay datos" in llm.ultimo_mensaje
    r = responder("¿Paro en España entre 1930 y 1940?", Orq(), LLMSecuencia(ABSTENCION, ABSTENCION))
    assert r.modo == "sin_llm" and "6,21" in r.respuesta and "se abstuvo" in r.aviso
