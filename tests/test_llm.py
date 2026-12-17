"""Conector del LLM con un servidor falso: se comprueba sin gastar créditos ni usar la clave real."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica import llm  # noqa: E402

CONFIG = llm.ConfigLLM(proveedor="prueba", modelo="modelo-x", variable_clave="CLAVE_DE_PRUEBA",
                       url_base="https://api.ejemplo/v1/", opciones_extra={"chat_template_kwargs": {"enable_thinking": False}})


class Respuesta:
    def __init__(self, estado, datos=None, texto=""):
        self.status_code, self._datos, self.text = estado, datos, texto

    def json(self):
        return self._datos


def ok(texto, uso=None):
    return Respuesta(200, {"choices": [{"message": {"content": texto}}], "usage": uso or {}})


class SesionFalsa:
    def __init__(self, *respuestas):
        self.respuestas, self.llamadas = list(respuestas), []

    def post(self, url, headers, json, timeout):
        self.llamadas.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return self.respuestas.pop(0)


@pytest.fixture(autouse=True)
def clave(monkeypatch):
    monkeypatch.setenv("CLAVE_DE_PRUEBA", "secreta")


def test_la_peticion_lleva_instrucciones_mensaje_y_opciones_y_la_clave_solo_en_la_cabecera():
    sesion = SesionFalsa(ok("Hola [1].", {"prompt_tokens": 50, "completion_tokens": 5}))
    cliente = llm.ClienteLLM(CONFIG, sesion)
    assert cliente.completar("reglas", "pregunta") == "Hola [1]."
    llamada = sesion.llamadas[0]
    assert llamada["url"] == "https://api.ejemplo/v1/chat/completions"
    assert llamada["headers"]["Authorization"] == "Bearer secreta"
    cuerpo = llamada["json"]
    assert cuerpo["model"] == "modelo-x" and cuerpo["temperature"] == 0
    assert [m["role"] for m in cuerpo["messages"]] == ["system", "user"]
    assert cuerpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert "secreta" not in str(cuerpo)
    assert cliente.ultimo_uso["prompt_tokens"] == 50


def test_reintenta_una_vez_si_hay_limite_de_peticiones(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    sesion = SesionFalsa(Respuesta(429, texto="demasiadas"), ok("Bien."))
    assert llm.ClienteLLM(CONFIG, sesion).completar("r", "m") == "Bien." and len(sesion.llamadas) == 2


def test_si_el_proveedor_no_admite_el_esquema_repite_sin_el():
    sesion = SesionFalsa(Respuesta(400, texto="response_format no admitido"), ok('{"tipo": "texto"}'))
    texto = llm.ClienteLLM(CONFIG, sesion).completar("r", "m", esquema={"type": "object"})
    assert texto == '{"tipo": "texto"}'
    assert "response_format" in sesion.llamadas[0]["json"] and "response_format" not in sesion.llamadas[1]["json"]


def test_un_error_del_servidor_se_convierte_en_ErrorLLM():
    with pytest.raises(llm.ErrorLLM, match="HTTP 401"):
        llm.ClienteLLM(CONFIG, SesionFalsa(Respuesta(401, texto="clave no válida"))).completar("r", "m")


def test_sin_clave_no_hay_cliente_y_la_aplicacion_usa_el_plan_b(monkeypatch, tmp_path):
    monkeypatch.delenv("CLAVE_DE_PRUEBA")
    monkeypatch.setattr(llm, "ENV", tmp_path / ".env")
    (tmp_path / ".env").write_text("CLAVE_DE_PRUEBA=PEGA_AQUI_TU_CLAVE\n")
    assert not CONFIG.conectado and CONFIG.configurado


def test_cada_llamada_se_apunta_sin_la_clave_ni_el_texto(tmp_path):
    import json
    registro = tmp_path / "uso.jsonl"
    sesion = SesionFalsa(Respuesta(503, texto="no JetStream ack"),
                         ok("Respuesta secreta.", {"prompt_tokens": 120, "completion_tokens": 30}))
    cliente = llm.ClienteLLM(CONFIG, sesion, registro=registro)
    with pytest.raises(llm.ErrorLLM):
        cliente.completar("r", "m")
    assert cliente.completar("r", "m") == "Respuesta secreta."
    lineas = [json.loads(l) for l in registro.read_text(encoding="utf-8").splitlines()]
    assert [l["estado"] for l in lineas] == [503, 200]
    assert (lineas[1]["tokens_entrada"], lineas[1]["tokens_salida"]) == (120, 30)
    assert all(l["modelo"] == "modelo-x" for l in lineas)
    texto = registro.read_text(encoding="utf-8")
    assert "secreta" not in texto and "Respuesta" not in texto


def test_sin_respuesta_del_proveedor_tambien_se_apunta(tmp_path):
    class SesionCaida:
        def post(self, *a, **k):
            raise TimeoutError("tarda demasiado")
    registro = tmp_path / "uso.jsonl"
    with pytest.raises(llm.ErrorLLM):
        llm.ClienteLLM(CONFIG, SesionCaida(), registro=registro).completar("r", "m")
    assert '"error": "TimeoutError"' in registro.read_text(encoding="utf-8")


def test_si_el_principal_no_contesta_responde_el_de_respaldo(tmp_path):
    import dataclasses
    config = dataclasses.replace(CONFIG, modelos_respaldo=["modelo-b"])
    sesion = SesionFalsa(Respuesta(503, texto="ocupado"), ok("Respuesta de B."), ok("Otra de B."))
    cliente = llm.ClienteLLM(config, sesion, registro=tmp_path / "uso.jsonl")
    assert cliente.completar("r", "m") == "Respuesta de B." and cliente.ultimo_modelo == "modelo-b"
    assert [l["json"]["model"] for l in sesion.llamadas] == ["modelo-x", "modelo-b"]
    # recién caído, el principal se salta: la siguiente pregunta va directa al respaldo
    assert cliente.completar("r", "m") == "Otra de B." and len(sesion.llamadas) == 3
    assert '"modelo": "modelo-x", "estado": 503' in (tmp_path / "uso.jsonl").read_text(encoding="utf-8")


def test_un_error_de_la_peticion_no_pasa_al_respaldo():
    import dataclasses
    config = dataclasses.replace(CONFIG, modelos_respaldo=["modelo-b"])
    sesion = SesionFalsa(Respuesta(401, texto="clave no válida"))
    with pytest.raises(llm.ErrorLLM):
        llm.ClienteLLM(config, sesion).completar("r", "m")
    assert len(sesion.llamadas) == 1


def test_si_ninguno_contesta_se_lanza_el_error_y_la_web_usa_el_plan_b():
    import dataclasses
    config = dataclasses.replace(CONFIG, modelos_respaldo=["modelo-b"])
    sesion = SesionFalsa(Respuesta(503, texto="a"), Respuesta(504, texto="b"))
    with pytest.raises(llm.ErrorLLM, match="modelo-x.*modelo-b"):
        llm.ClienteLLM(config, sesion).completar("r", "m")


def test_la_lista_de_modelos_hereda_lo_comun_y_marca_los_que_no_tienen_clave(tmp_path, monkeypatch):
    import json
    monkeypatch.delenv("OTRA_CLAVE", raising=False)
    ruta = tmp_path / "llm.json"
    ruta.write_text(json.dumps({
        "proveedor": "nvidia", "modelo": "m-a", "url_base": "https://a/v1", "variable_clave": "CLAVE_DE_PRUEBA",
        "temperatura": 0, "tiempo_maximo_segundos": 15, "modelo_por_defecto": "a",
        "modelos": [
            {"id": "a", "nombre": "Modelo A", "proveedor": "nvidia", "url_base": "https://a/v1",
             "variable_clave": "CLAVE_DE_PRUEBA", "modelo": "m-a"},
            {"id": "b", "nombre": "Modelo B", "proveedor": "openrouter", "url_base": "https://b/v1",
             "variable_clave": "OTRA_CLAVE", "modelo": "m-b:free"}]}), encoding="utf-8")
    opciones, defecto = llm.leer_modelos(ruta)
    assert defecto == "a" and [o.id for o in opciones] == ["a", "b"]
    assert opciones[0].disponible and not opciones[1].disponible           # sin OTRA_CLAVE
    assert opciones[1].config.tiempo_maximo_segundos == 15                 # heredado
    assert llm.leer_config(ruta).modelo == "m-a"                            # la configuración general sigue igual
    assert llm.nombre_de_modelo("m-b:free", opciones) == "Modelo B"
