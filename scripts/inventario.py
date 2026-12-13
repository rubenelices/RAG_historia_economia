"""Lectura y escritura del inventario de fuentes (fuentes/inventario.csv), común a los scripts de descarga."""

import csv
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]
INVENTARIO = RAIZ / "fuentes" / "inventario.csv"
AGENTE = "memoria-economica-rag/0.1 (proyecto docente)"
CAMPOS = [
    "id", "titulo", "autor_institucion", "tipo", "formato", "periodo", "url",
    "fecha_descarga", "licencia", "ruta", "sha256", "notas",
]


def leer_inventario():
    if not INVENTARIO.exists():
        return {}
    with INVENTARIO.open(encoding="utf-8", newline="") as archivo:
        return {fila["id"]: fila for fila in csv.DictReader(archivo)}


def guardar_inventario(filas):
    with INVENTARIO.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=CAMPOS, extrasaction="ignore")
        escritor.writeheader()
        for fila in sorted(filas.values(), key=lambda f: f["id"]):
            escritor.writerow({campo: fila.get(campo, "") for campo in CAMPOS})


def bajar(url, intentos=5):
    """Descarga una URL con reintentos ante errores de red, del servidor o límite de peticiones (429)."""
    for intento in range(1, intentos + 1):
        try:
            with urlopen(Request(url, headers={"User-Agent": AGENTE}), timeout=120) as respuesta:
                return respuesta.read()
        except (HTTPError, URLError, TimeoutError) as error:
            limitado = isinstance(error, HTTPError) and error.code == 429
            if isinstance(error, HTTPError) and 400 <= error.code < 500 and not limitado:
                raise
            if intento == intentos:
                raise
            espera = 2 * intento
            if limitado:
                cabecera = error.headers.get("Retry-After", "")
                espera = min(int(cabecera), 60) if cabecera.isdigit() else 10 * intento
            time.sleep(espera)
