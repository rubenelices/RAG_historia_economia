"""Troceado de documentos en fragmentos (chunking).

Cada documento se convierte en una lista de palabras que recuerdan en qué
sección y página estaban. Después se cortan ventanas solapadas dentro de cada
sección, de modo que cada fragmento se puede citar («Crac del 29, sección
Causas» o «Informe BdE, páginas 12-13»).
"""

import re
from collections import Counter
from dataclasses import dataclass

from .texto import clave

# Secciones de Wikipedia que no aportan contenido: listas de enlaces y bibliografía.
SECCIONES_DESCARTADAS = {
    "vease tambien", "referencias", "enlaces externos", "bibliografia", "notas",
    "libros", "fuentes", "lecturas adicionales", "otras lecturas", "notas y referencias",
}

RE_SECCION = re.compile(r"^(=+)\s*(.+?)\s*\1$")   # == Causas ==, === Estados Unidos ===
RE_PAGINA = re.compile(r"^\[página (\d+)\]$")      # marcas que ponemos al extraer PDF


# Encabezados que abren la bibliografía de un paper o informe (línea sola, quizá numerada).
RE_BIBLIOGRAFIA = re.compile(
    r"^\s*(\d+\.?\s*)?(references|bibliography|works cited|literature cited|"
    r"referencias( bibliogr[aá]ficas)?|bibliograf[ií]a)\s*$",
    re.IGNORECASE,
)


def quitar_bibliografia(texto, desde=0.5):
    """Corta el texto en el primer encabezado de bibliografía de su segunda mitad.

    Solo se mira la segunda mitad para no cortar un índice que mencione
    «Referencias» al principio. Lo que va detrás (anexos) también se descarta.

    >>> quitar_bibliografia("Intro\\n" + "texto " * 20 + "\\nReferences\\nSmith (1999)").split()[-1]
    'texto'
    >>> quitar_bibliografia("References\\nuno\\n" + "texto " * 20)[:10]
    'References'
    """
    posicion, total = 0, len(texto)
    for linea in texto.split("\n"):
        if posicion >= total * desde and RE_BIBLIOGRAFIA.match(linea):
            return texto[:posicion]
        posicion += len(linea) + 1
    return texto


def quitar_paginas_ilegibles(texto, minimo_letras=0.6, minimo_palabras=40):
    """Quita las páginas de un PDF que son casi solo cifras (tablas) o están casi vacías.

    Las páginas van marcadas con «[página n]». Una página se queda si tiene al
    menos `minimo_palabras` palabras y al menos `minimo_letras` de sus
    caracteres (sin espacios) son letras.

    >>> t = "[página 1]\\n" + "texto normal " * 30 + "\\n[página 2]\\n" + "1.2 3.4 5,6 7 8 9 " * 30
    >>> quitar_paginas_ilegibles(t).count("[página")
    1
    """
    if "[página" not in texto:
        return texto
    paginas = re.split(r"(?m)^(?=\[página \d+\]$)", texto)
    buenas = []
    for pagina in paginas:
        sin_espacios = re.sub(r"\s", "", RE_PAGINA.sub("", pagina.split("\n", 1)[0]) + pagina.split("\n", 1)[-1])
        letras = sum(c.isalpha() for c in sin_espacios)
        if len(pagina.split()) >= minimo_palabras and sin_espacios and letras / len(sin_espacios) >= minimo_letras:
            buenas.append(pagina)
    return "".join(buenas)


@dataclass
class Palabra:
    texto: str
    seccion: str | None
    pagina: int | None


@dataclass
class Fragmento:
    orden: int
    texto: str
    seccion: str | None
    pagina_inicio: int | None
    pagina_fin: int | None
    palabra_inicio: int
    n_palabras: int


def palabras_con_posicion(texto):
    """Recorre el texto línea a línea y anota a cada palabra su sección y página.

    Las líneas de cabecera y de página no se convierten en palabras: solo
    cambian el estado. Si una sección está en SECCIONES_DESCARTADAS, se saltan
    ella y sus subsecciones.
    """
    palabras = []
    pila = []            # secciones abiertas: [(nivel, nombre), ...]
    pagina = None
    descartando_desde = None   # nivel de la sección descartada, si la hay

    for linea in texto.splitlines():
        linea = linea.strip()
        if m := RE_PAGINA.match(linea):
            pagina = int(m.group(1))
            continue
        if m := RE_SECCION.match(linea):
            nivel, nombre = len(m.group(1)), m.group(2)
            if descartando_desde is not None and nivel > descartando_desde:
                continue   # subsección de una sección descartada
            descartando_desde = nivel if clave(nombre) in SECCIONES_DESCARTADAS else None
            pila = [(n, s) for n, s in pila if n < nivel] + [(nivel, nombre)]
            continue
        if descartando_desde is not None:
            continue
        seccion = " > ".join(s for _, s in pila) or None
        palabras += [Palabra(p, seccion, pagina) for p in linea.split()]
    return palabras


def inicios_de_ventana(n, ventana, paso):
    """Posiciones donde empieza cada ventana; la última se ajusta al final.

    >>> inicios_de_ventana(200, 75, 60)
    [0, 60, 120, 125]
    >>> inicios_de_ventana(50, 75, 60)
    [0]
    """
    if n <= ventana:
        return [0]
    inicios = list(range(0, n - ventana + 1, paso))
    if inicios[-1] + ventana < n:
        inicios.append(n - ventana)
    return inicios


def agrupar_por_seccion(palabras, minimo):
    """Tramos consecutivos de la misma sección; los tramos cortos se unen al siguiente."""
    tramos, actual = [], []
    for i, p in enumerate(palabras):
        if actual and p.seccion != palabras[actual[-1]].seccion and len(actual) >= minimo:
            tramos.append(actual)
            actual = []
        actual.append(i)
    if actual:
        if tramos and len(actual) < minimo:
            tramos[-1] += actual
        else:
            tramos.append(actual)
    return tramos


def trocear(palabras, ventana=75, paso=60, minimo=25):
    """Corta ventanas de `ventana` palabras que avanzan `paso` dentro de cada sección."""
    fragmentos = []
    for tramo in agrupar_por_seccion(palabras, minimo):
        for inicio in inicios_de_ventana(len(tramo), ventana, paso):
            indices = tramo[inicio:inicio + ventana]
            trozo = [palabras[i] for i in indices]
            paginas = [p.pagina for p in trozo if p.pagina is not None]
            fragmentos.append(Fragmento(
                orden=len(fragmentos),
                texto=" ".join(p.texto for p in trozo),
                # si se unió una sección corta, manda la que ocupa más palabras
                seccion=Counter(p.seccion for p in trozo).most_common(1)[0][0],
                pagina_inicio=min(paginas) if paginas else None,
                pagina_fin=max(paginas) if paginas else None,
                palabra_inicio=indices[0],
                n_palabras=len(trozo),
            ))
    return fragmentos


def texto_para_indexar(titulo, fragmento):
    """Lo que se vectoriza: el fragmento precedido de su título y sección.

    Un fragmento suelto puede no decir de qué habla («la tasa subió al 26 %»);
    la cabecera le da el contexto. Al LLM se le pasa el texto sin cabecera.
    """
    cabecera = titulo if not fragmento.seccion else f"{titulo} · {fragmento.seccion}"
    return f"{cabecera}: {fragmento.texto}"
