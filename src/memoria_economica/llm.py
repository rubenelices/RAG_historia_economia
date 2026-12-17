"""Punto único de acceso al LLM.

El resto del sistema solo conoce esta interfaz:

    cliente.completar(instrucciones, mensaje, esquema=None) -> str

Así el modelo se puede cambiar sin tocar la recuperación, el cálculo ni la
web: en un RAG el LLM no se entrena, solo recibe evidencias, y cambiarlo es
cambiar config/llm.json.

Conector: el formato «chat completions» de OpenAI, que también hablan NVIDIA
(build.nvidia.com), OpenRouter, DeepInfra y otros. Basta con cambiar
`url_base`, `modelo` y `variable_clave` en config/llm.json.

La clave de API nunca está en el código ni en la configuración: se lee de la
variable de entorno que indica `variable_clave`, o del fichero .env de la raíz
del repositorio (fuera de git). Sin clave, `cargar()` devuelve None y la
aplicación responde sin LLM (plan B).

Modelo de respaldo: la API gratuita de NVIDIA a veces deja un modelo sin
responder durante horas (Ultra devolvió HTTP 503 la tarde del 15 de diciembre y
Super se quedó colgado esa noche). Si el modelo principal no contesta (tiempo
agotado, error 5xx o 429 repetido), la misma petición se envía al de respaldo.
Cada respuesta la escribe un solo modelo: el respaldo solo entra si el principal
no ha respondido.

Cada llamada a la API se apunta en data/uso_llm.jsonl (fuera de git): fecha,
modelo, código HTTP, segundos y tokens. Nunca la clave ni el texto. Sirve para
ver cuánto se usa la API y cuántas veces falla.
"""

import json
import os
import time
from dataclasses import dataclass, field

from .embeddings import RAIZ

CONFIG = RAIZ / "config" / "llm.json"
PAUSA_TRAS_FALLO = 300   # segundos: tras un fallo, el modelo se salta durante este tiempo
ENV = RAIZ / ".env"
REGISTRO = RAIZ / "data" / "uso_llm.jsonl"


@dataclass
class ConfigLLM:
    proveedor: str | None
    modelo: str | None
    variable_clave: str | None
    temperatura: float = 0
    max_tokens_respuesta: int = 900
    tiempo_maximo_segundos: int = 30
    url_base: str | None = None
    opciones_extra: dict = field(default_factory=dict)   # parámetros propios del proveedor
    modelos_respaldo: list = field(default_factory=list) # se prueban en orden si el principal no contesta

    @property
    def clave(self):
        return clave_de_api(self.variable_clave) if self.variable_clave else None

    @property
    def configurado(self):
        return bool(self.proveedor and self.modelo and self.url_base and self.variable_clave)

    @property
    def conectado(self):
        """Configurado y con clave disponible: se usará el LLM."""
        return self.configurado and bool(self.clave)


def leer_config(ruta=CONFIG):
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return ConfigLLM(**{k: v for k, v in datos.items()
                        if not k.startswith("_") and k not in ("modelos", "modelo_por_defecto")})


def leer_env(ruta=ENV):
    """Variables de un fichero .env sencillo (NOMBRE=valor por línea; # para comentarios).

    >>> import tempfile, pathlib
    >>> p = pathlib.Path(tempfile.mkdtemp()) / ".env"
    >>> _ = p.write_text('# comentario\\nNVIDIA_API_KEY="nvapi-abc"\\nVACIA=\\n')
    >>> leer_env(p)
    {'NVIDIA_API_KEY': 'nvapi-abc', 'VACIA': ''}
    """
    if not ruta.exists():
        return {}
    variables = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        nombre, valor = linea.split("=", 1)
        variables[nombre.strip()] = valor.strip().strip('"').strip("'")
    return variables


def clave_de_api(nombre):
    """La clave: primero la variable de entorno y, si no está, el fichero .env. Nunca se imprime."""
    valor = os.environ.get(nombre) or leer_env().get(nombre, "")
    return valor if valor and not valor.startswith("PEGA_AQUI") else None


class ErrorLLM(RuntimeError):
    pass


class SinRespuesta(ErrorLLM):
    """El modelo no contestó (tiempo agotado, 5xx, 429): tiene sentido probar con el de respaldo."""


class ClienteLLM:
    """Cliente para cualquier API compatible con «chat completions» de OpenAI."""

    def __init__(self, config, sesion=None, registro=None):
        import requests

        self.config = config
        self.sesion = sesion or requests.Session()
        self.registro = registro    # fichero donde se apunta cada llamada; None: no se apunta
        self.ultimo_uso = {}        # tokens de la última llamada, si el proveedor los devuelve
        self.ultimo_modelo = None   # el modelo que escribió la última respuesta
        self.caido_hasta = {}       # modelo → hora hasta la que no se le pregunta (acaba de fallar)

    @property
    def modelos(self):
        return [self.config.modelo, *self.config.modelos_respaldo]

    def peticion(self, instrucciones, mensaje, esquema=None, modelo=None):
        cuerpo = {
            "model": modelo or self.config.modelo,
            "messages": [{"role": "system", "content": instrucciones},
                         {"role": "user", "content": mensaje}],
            "temperature": self.config.temperatura,
            "max_tokens": self.config.max_tokens_respuesta,
            **self.config.opciones_extra,
        }
        if esquema:
            cuerpo["response_format"] = {"type": "json_schema",
                                         "json_schema": {"name": "respuesta", "schema": esquema}}
        return cuerpo

    def enviar(self, cuerpo):
        inicio = time.time()
        try:
            respuesta = self.sesion.post(
                f"{self.config.url_base.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.config.clave}", "Content-Type": "application/json"},
                json=cuerpo, timeout=self.config.tiempo_maximo_segundos)
        except Exception as error:                       # sin respuesta: tiempo agotado, sin red...
            self.apuntar(inicio, None, {}, type(error).__name__, cuerpo["model"])
            raise SinRespuesta(f"sin respuesta del proveedor ({type(error).__name__})") from error
        uso = {}
        if respuesta.status_code == 200:
            try:
                uso = respuesta.json().get("usage") or {}
            except ValueError:
                pass
        self.apuntar(inicio, respuesta.status_code, uso, modelo=cuerpo["model"])
        return respuesta

    def apuntar(self, inicio, estado, uso, error=None, modelo=None):
        """Una línea por llamada en el registro de uso. Si no se puede escribir, no se para nada."""
        if not self.registro:
            return
        linea = {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(inicio)),
                 "modelo": modelo or self.config.modelo, "estado": estado,
                 "segundos": round(time.time() - inicio, 2),
                 "tokens_entrada": uso.get("prompt_tokens", 0),
                 "tokens_salida": uso.get("completion_tokens", 0)}
        if error:
            linea["error"] = error
        try:
            self.registro.parent.mkdir(parents=True, exist_ok=True)
            with open(self.registro, "a", encoding="utf-8") as f:
                f.write(json.dumps(linea, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def completar(self, instrucciones, mensaje, esquema=None):
        """Devuelve el texto del modelo. Con `esquema`, se pide un JSON que lo cumpla.

        Si el modelo principal no contesta, se prueba con los de respaldo, en orden.
        """
        fallos = []
        for i, modelo in enumerate(self.modelos):
            ultimo = i == len(self.modelos) - 1
            if not ultimo and time.time() < self.caido_hasta.get(modelo, 0):
                continue                    # falló hace poco: directamente al siguiente
            try:
                texto = self.completar_con(modelo, instrucciones, mensaje, esquema)
                self.ultimo_modelo = modelo
                return texto
            except SinRespuesta as error:
                self.caido_hasta[modelo] = time.time() + PAUSA_TRAS_FALLO
                fallos.append(f"{modelo}: {error}")
        raise SinRespuesta("; ".join(fallos))

    def completar_con(self, modelo, instrucciones, mensaje, esquema=None):
        cuerpo = self.peticion(instrucciones, mensaje, esquema, modelo)
        respuesta = self.enviar(cuerpo)
        if respuesta.status_code == 429:                       # límite de peticiones: un reintento
            time.sleep(2)
            respuesta = self.enviar(cuerpo)
        if respuesta.status_code == 400 and esquema:           # el proveedor no admite el esquema
            cuerpo = {k: v for k, v in cuerpo.items() if k != "response_format"}
            respuesta = self.enviar(cuerpo)
        if respuesta.status_code != 200:
            clase = SinRespuesta if respuesta.status_code == 429 or respuesta.status_code >= 500 else ErrorLLM
            raise clase(f"HTTP {respuesta.status_code}: {respuesta.text[:300]}")
        datos = respuesta.json()
        self.ultimo_uso = datos.get("usage") or {}
        texto = (datos["choices"][0]["message"].get("content") or "").strip()
        if not texto:
            raise ErrorLLM("el modelo devolvió una respuesta vacía")
        return texto


@dataclass
class OpcionModelo:
    """Un modelo que se puede elegir en la web."""
    id: str
    nombre: str
    proveedor: str
    config: ConfigLLM

    @property
    def disponible(self):
        return self.config.conectado


COMUNES = ("temperatura", "max_tokens_respuesta", "tiempo_maximo_segundos")


def leer_modelos(ruta=CONFIG):
    """(opciones, id por defecto). Cada opción hereda temperatura, tokens y tiempo de la configuración general.

    Sin lista «modelos», la única opción es el modelo de siempre.
    """
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    base = leer_config(ruta)
    if not datos.get("modelos"):
        return [OpcionModelo("principal", base.modelo or "LLM", base.proveedor or "", base)], "principal"
    comunes = {k: datos[k] for k in COMUNES if k in datos}
    opciones = []
    for m in datos["modelos"]:
        campos = {k: v for k, v in m.items() if k not in ("id", "nombre")}
        opciones.append(OpcionModelo(m["id"], m["nombre"], m.get("proveedor", ""), ConfigLLM(**{**comunes, **campos})))
    return opciones, datos.get("modelo_por_defecto", opciones[0].id)


def nombre_de_modelo(modelo, opciones):
    """Nombre legible de un identificador de modelo («nvidia/nemotron-3-ultra-550b-a55b» → «Nemotron 3 Ultra»)."""
    for o in opciones:
        if o.config.modelo == modelo:
            return o.nombre
    return modelo


def cargar(ruta=CONFIG):
    """Cliente del proveedor configurado, o None si no hay LLM configurado o falta la clave."""
    config = leer_config(ruta)
    return ClienteLLM(config, registro=REGISTRO) if config.conectado else None
