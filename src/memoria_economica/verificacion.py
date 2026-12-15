"""Comprobación automática de una respuesta frente a las evidencias que se enviaron.

El enunciado exige que «toda afirmación presentada como respuesta pueda
verificarse en las fuentes citadas». El LLM puede equivocarse, así que antes
de mostrar su texto se comprueba con código:

- citas: cada [n] corresponde a una evidencia enviada; [C] solo si había cifras;
- cifras: cada número de la respuesta aparece en las evidencias, en el bloque
  de cifras o en la propia pregunta (admitiendo el redondeo: 26,1 vale si la
  evidencia dice 26,094);
- frases sin ninguna cita;
- abstención: si el texto es la abstención, que sea la frase literal.

Los documentos pueden estar en inglés, así que sus números se leen en los dos
formatos. La respuesta y el bloque de cifras [C] están en español: «2,948» es
dos coma nueve y no dos mil novecientos cuarenta y ocho. Por eso se leen solo
en español, y un número de la respuesta escrito a la inglesa («26.1») no se da
por comprobado.

Una caída se puede escribir en positivo («cayó un 10,9 %» con el dato −10,9),
así que se compara el valor absoluto. Los años que caen dentro del periodo de la
pregunta («entre 1930 y 1940» → 1931, 1937) se aceptan: nombrarlos, por ejemplo
para decir que no hay dato, no es inventar una cifra.

Los enteros pequeños (≤ 10) no se comprueban: suelen ser cardinales («dos
crisis», «3 países») y darían falsas alarmas. Tampoco lo que no se puede leer
como cantidad, como los números de sección («4.3.1»).
"""

import re
from dataclasses import dataclass, field

from .generacion import ABSTENCION

NUMERO = re.compile(r"(?<![\w.,])[-−]?\d+(?:[.,]\d+)*")
CITA = re.compile(r"\[(\d+|C)\]")


@dataclass
class Verificacion:
    citas_invalidas: list = field(default_factory=list)
    cifras_comprobadas: list = field(default_factory=list)
    cifras_sin_respaldo: list = field(default_factory=list)
    frases_sin_cita: list = field(default_factory=list)
    abstencion: bool = False

    @property
    def correcta(self):
        return not (self.citas_invalidas or self.cifras_sin_respaldo)

    def resumen(self):
        if self.abstencion:
            return "Abstención con la frase literal."
        partes = [f"{len(self.cifras_comprobadas)} cifras comprobadas en las evidencias"]
        if self.cifras_sin_respaldo:
            partes.append(f"{len(self.cifras_sin_respaldo)} sin respaldo: {', '.join(self.cifras_sin_respaldo)}")
        if self.citas_invalidas:
            partes.append(f"citas que no existen: {', '.join(self.citas_invalidas)}")
        if self.frases_sin_cita:
            partes.append(f"{len(self.frases_sin_cita)} frases sin cita")
        return "; ".join(partes) + "."


def lecturas(token, solo_espanol=False):
    """Valores posibles de un número escrito en formato español o inglés, con sus decimales.

    >>> sorted(lecturas("1.234,5"))
    [(1234.5, 1)]
    >>> sorted(lecturas("1.234"))     # 1234 en español o 1,234 en inglés
    [(1.234, 3), (1234.0, 0)]
    >>> sorted(lecturas("26,1"))      # en inglés «,1» no es un grupo de miles válido
    [(26.1, 1)]
    >>> sorted(lecturas("2,948", solo_espanol=True))
    [(2.948, 3)]
    >>> lecturas("26.1", solo_espanol=True)
    set()
    """
    t = token.replace("−", "-")
    opciones = set()
    for miles, decimal in ((".", ","),) if solo_espanol else ((".", ","), (",", ".")):
        partes = t.split(decimal)
        if len(partes) > 2:
            continue
        entera = partes[0]
        bloques = entera.lstrip("-").split(miles)
        if len(bloques) > 1 and not all(len(b) == 3 for b in bloques[1:]):
            continue
        texto = entera.replace(miles, "") + ("." + partes[1] if len(partes) == 2 else "")
        try:
            opciones.add((float(texto), len(partes[1]) if len(partes) == 2 else 0))
        except ValueError:
            pass
    return opciones


def numeros_de(texto, solo_espanol=False):
    """Todos los valores numéricos que aparecen en un texto (sin las citas [n])."""
    valores = set()
    for token in NUMERO.findall(CITA.sub(" ", texto)):
        valores.update(v for v, _ in lecturas(token, solo_espanol))
    return valores


def respaldada(token, disponibles):
    """¿Algún valor de las evidencias coincide con el número, admitiendo su redondeo y el signo?

    >>> respaldada("10,9", {-10.9})    # «cayó un 10,9 %»
    True
    >>> respaldada("11,9", {-10.9})
    False
    >>> respaldada("2,948", {2947.7})   # «2,948 %» en español es casi un 3 %, no casi un 3.000 %
    False
    """
    for valor, decimales in lecturas(token, solo_espanol=True):
        tolerancia = 0.5 * 10 ** -decimales + 1e-9
        if any(abs(abs(v) - abs(valor)) <= tolerancia for v in disponibles):
            return True
    return False


def anios_de_la_pregunta(pregunta):
    """Rango de años que abarca la pregunta («entre 1930 y 1940» → 1930…1940), o un conjunto vacío.

    >>> sorted(anios_de_la_pregunta("¿Paro en España entre 1930 y 1940?"))[:3]
    [1930, 1931, 1932]
    """
    anios = [int(a) for a in re.findall(r"\b(1[89]\d\d|20\d\d)\b", pregunta or "")]
    return set(range(min(anios), max(anios) + 1)) if len(anios) >= 2 else set(anios)


def verificar(respuesta, paquete, pregunta=""):
    """Comprueba `respuesta` contra el `paquete` (generacion.Paquete) que se envió al LLM.

    >>> from memoria_economica.generacion import construir
    >>> p = construir("¿Paro?", [{"documento_id": "d", "titulo": "T", "texto": "El paro llegó al 26,094 % en 2013."}])
    >>> v = verificar("El paro alcanzó el 26,1 % en 2013 [1].", p)
    >>> v.correcta, v.cifras_comprobadas
    (True, ['26,1', '2013'])
    >>> verificar("El paro alcanzó el 31 % [2].", p).resumen()
    '0 cifras comprobadas en las evidencias; 1 sin respaldo: 31; citas que no existen: [2].'
    >>> verificar("Lo explica la sección 4.3.1 [1].", p).cifras_sin_respaldo
    []
    """
    v = Verificacion()
    texto = respuesta.strip()
    if texto.rstrip(".") == ABSTENCION.rstrip("."):
        v.abstencion = True
        return v

    for cita in CITA.findall(texto):
        valida = (cita == "C" and paquete.con_cifras) or (cita.isdigit() and 1 <= int(cita) <= len(paquete.fuentes))
        if not valida and f"[{cita}]" not in v.citas_invalidas:
            v.citas_invalidas.append(f"[{cita}]")

    documentos = paquete.mensaje.split("CIFRAS [C]")[0]     # el bloque [C] (y su nota de formato) va aparte
    disponibles = numeros_de(documentos) | numeros_de(paquete.cifras, solo_espanol=True) | numeros_de(pregunta)
    periodo = anios_de_la_pregunta(pregunta)
    for token in NUMERO.findall(CITA.sub(" ", texto)):
        if re.fullmatch(r"-?\d+", token) and abs(int(token)) <= 10:
            continue
        if re.fullmatch(r"\d{4}", token) and int(token) in periodo:
            v.cifras_comprobadas.append(token)
            continue
        if not lecturas(token):     # «4.3.1»: número de sección, no una cifra
            continue
        if not lecturas(token, solo_espanol=True):    # «26.1»: cifra escrita a la inglesa
            v.cifras_sin_respaldo.append(token)
            continue
        (v.cifras_comprobadas if respaldada(token, disponibles) else v.cifras_sin_respaldo).append(token)

    for frase in re.split(r"(?<=[.!?])\s+", texto):
        if len(frase.split()) >= 6 and not CITA.search(frase) and "No dispongo de evidencia" not in frase:
            v.frases_sin_cita.append(frase)
    return v
