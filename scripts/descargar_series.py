"""Descarga las series de fuentes/series.json y registra su procedencia.

Los ficheros se guardan tal como los sirve cada organismo en
data/raw/series/<fuente>/ y cada descarga se anota en fuentes/inventario.csv
con su URL, fecha, licencia y huella SHA-256. La normalización se hace
después, en otro paso, sin tocar estos originales.

Este script pertenece a la fase de ingesta. La aplicación nunca llama a
estas APIs al responder una pregunta: solo lee los ficheros guardados.

Uso:
    python scripts/descargar_series.py --listar          # muestra las URL, no descarga
    python scripts/descargar_series.py                   # descarga lo que falte
    python scripts/descargar_series.py --fuente fmi      # solo una fuente
    python scripts/descargar_series.py --forzar          # vuelve a descargar todo
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import date
from urllib.parse import urlencode

from inventario import RAIZ, bajar, guardar_inventario, leer_inventario

CONFIG = RAIZ / "fuentes" / "series.json"
DESTINO = RAIZ / "data" / "raw" / "series"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
FMI = "https://www.imf.org/external/datamapper/api/v1/"


def descargas(config):
    """Produce un diccionario por fichero que hay que descargar."""
    wb = config["worldbank"]
    for s in wb["series"]:
        base = {
            "fuente": "worldbank", "codigo": s["codigo"], "institucion": wb["institucion"],
            "licencia": wb["licencia"], "periodo": wb["periodo"].replace(":", "–"),
            "unidad": s["unidad"], "formato": "json",
        }
        consulta = urlencode({"format": "json", "per_page": 20000, "date": wb["periodo"]})
        yield {
            **base, "titulo": s["nombre"], "notas": f'Unidad: {s["unidad"]}. {wb["notas"]}',
            "url": f'https://api.worldbank.org/v2/country/all/indicator/{s["codigo"]}?{consulta}',
        }
        yield {
            **base, "codigo": f'{s["codigo"]}_meta', "titulo": f'{s["nombre"]} · metadatos',
            "notas": "Definición, fuente original y año base del indicador.", "periodo": "",
            "url": f'https://api.worldbank.org/v2/indicator/{s["codigo"]}?format=json',
        }

    fred = config["fred"]
    for s in fred["series"]:
        yield {
            "fuente": "fred", "codigo": s["codigo"], "institucion": fred["institucion"],
            "licencia": fred["licencia"], "periodo": s["periodo"], "titulo": s["nombre"],
            "unidad": s["unidad"], "formato": "csv",
            "notas": f'Unidad: {s["unidad"]}. Ficha: https://fred.stlouisfed.org/series/{s["codigo"]}',
            "url": "https://fred.stlouisfed.org/graph/fredgraph.csv?" + urlencode({"id": s["codigo"]}),
        }

    eu = config["eurostat"]
    for s in eu["series"]:
        parametros = [("format", "JSON"), ("lang", "EN")]
        parametros += [(clave, valor) for clave, valor in s["filtros"].items()]
        parametros += [("geo", geo) for geo in eu["geo"]]
        yield {
            "fuente": "eurostat", "codigo": s["codigo"], "institucion": eu["institucion"],
            "licencia": eu["licencia"], "periodo": "", "titulo": s["nombre"],
            "unidad": s["unidad"], "formato": "json",
            "notas": f'JSON-stat 2.0. Filtros: {s["filtros"]}. Territorios: {", ".join(eu["geo"])}. {eu["notas"]}',
            "url": EUROSTAT + s["codigo"] + "?" + urlencode(parametros),
        }

    fmi = config["fmi"]
    for s in fmi["series"]:
        yield {
            "fuente": "fmi", "codigo": s["codigo"], "institucion": fmi["institucion"],
            "licencia": fmi["licencia"], "periodo": s["periodo"], "titulo": s["nombre"],
            "unidad": s["unidad"], "formato": "json",
            "notas": f'Unidad: {s["unidad"]}. Base de datos: {s["dataset"]}. {s["notas"]} {fmi["notas"]}',
            "url": FMI + s["codigo"],
        }

    for s in config["directas"]["series"]:
        yield {
            "fuente": "directas", "codigo": s["codigo"], "institucion": s["institucion"],
            "licencia": s["licencia"], "periodo": "", "titulo": s["nombre"],
            "unidad": s["unidad"], "formato": s["formato"], "url": s["url"],
            "notas": f'Unidad: {s["unidad"]}. {s["notas"]}',
        }


def bajar_por_paginas(url, por_pagina=2000):
    """Banco Mundial en páginas pequeñas, unidas en el mismo formato [metadatos, datos].

    La API a veces devuelve 502 con páginas de 20.000 registros; con páginas de 2.000 responde.
    """
    url = re.sub(r"per_page=\d+", f"per_page={por_pagina}", url)
    primera = json.loads(bajar(f"{url}&page=1"))
    meta, datos = primera[0], list(primera[1] or [])
    for pagina in range(2, int(meta.get("pages", 1)) + 1):
        datos += json.loads(bajar(f"{url}&page={pagina}"))[1] or []
    meta = {**meta, "page": 1, "pages": 1, "per_page": len(datos), "total": len(datos)}
    return json.dumps([meta, datos], ensure_ascii=False).encode("utf-8")


def nombre_fichero(item):
    seguro = re.sub(r"[^A-Za-z0-9_.-]", "_", item["codigo"])
    return DESTINO / item["fuente"] / f'{seguro}.{item["formato"]}'


def validar(item, contenido):
    """Rechaza respuestas vacías o mensajes de error servidos con código 200."""
    if not contenido:
        raise ValueError("respuesta vacía")
    if item["formato"] == "json":
        datos = json.loads(contenido)
        if item["fuente"] == "worldbank":
            if not isinstance(datos, list) or len(datos) < 2 or not datos[1]:
                raise ValueError(f"el Banco Mundial no devolvió datos: {str(datos)[:200]}")
            if datos[0].get("pages", 1) > 1:
                raise ValueError("la respuesta tiene varias páginas; aumenta per_page")
        if item["fuente"] == "eurostat" and "value" not in datos:
            raise ValueError(f"Eurostat no devolvió valores: {str(datos)[:200]}")
        if item["fuente"] == "fmi" and not datos.get("values", {}).get(item["codigo"]):
            raise ValueError(f"el FMI no devolvió valores: {str(datos)[:200]}")
    elif item["formato"] == "csv":
        cabecera = contenido[:200].decode("utf-8", "replace").lower()
        if "<html" in cabecera:
            raise ValueError("se recibió una página HTML en lugar de un CSV")
    elif item["formato"] == "xlsx" and not contenido.startswith(b"PK"):
        raise ValueError("el fichero no es un XLSX válido")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fuente", choices=("worldbank", "fred", "eurostat", "fmi", "directas"))
    parser.add_argument("--forzar", action="store_true", help="Vuelve a descargar aunque el fichero exista")
    parser.add_argument("--listar", action="store_true", help="Muestra las URL sin descargar nada")
    args = parser.parse_args()

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    items = [i for i in descargas(config) if args.fuente in (None, i["fuente"])]

    if args.listar:
        for item in items:
            print(f'{nombre_fichero(item).relative_to(RAIZ)}\n    {item["url"]}')
        print(f"\n{len(items)} ficheros")
        return

    inventario = leer_inventario()
    errores = []
    for item in items:
        ruta = nombre_fichero(item)
        relativa = ruta.relative_to(RAIZ).as_posix()
        identificador = f'{item["fuente"]}_{item["codigo"]}'
        if ruta.exists() and not args.forzar:
            print(f"· ya existe  {relativa}")
            continue
        try:
            try:
                contenido = bajar(item["url"])
            except Exception:
                if item["fuente"] != "worldbank" or item["codigo"].endswith("_meta"):
                    raise
                contenido = bajar_por_paginas(item["url"])      # 502 con la página grande: en páginas pequeñas
            validar(item, contenido)
        except Exception as error:  # se informa y se sigue con el resto
            errores.append((relativa, error))
            print(f"✗ error      {relativa}: {error}")
            continue
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(contenido)
        inventario[identificador] = {
            "id": identificador,
            "titulo": item["titulo"],
            "autor_institucion": item["institucion"],
            "tipo": "serie" if not item["codigo"].endswith("_meta") else "metadatos",
            "formato": item["formato"],
            "periodo": item["periodo"],
            "url": item["url"],
            "fecha_descarga": date.today().isoformat(),
            "licencia": item["licencia"],
            "ruta": relativa,
            "sha256": hashlib.sha256(contenido).hexdigest(),
            "notas": item["notas"],
        }
        guardar_inventario(inventario)
        print(f"✓ descargado {relativa} ({len(contenido) / 1024:,.0f} KB)")

    if errores:
        print(f"\n{len(errores)} descargas fallidas. Revisa los códigos en fuentes/series.json.")
        sys.exit(1)


if __name__ == "__main__":
    main()
