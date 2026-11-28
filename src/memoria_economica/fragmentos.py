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
