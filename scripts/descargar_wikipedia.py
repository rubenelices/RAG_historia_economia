"""Descarga como TXT los artículos de fuentes/wikipedia.json y registra su revisión exacta.

Cada artículo se guarda en data/raw/documentos/wikipedia/<hito>/<titulo>.txt
con el texto plano que devuelve la API de MediaWiki (extensión TextExtracts).
En fuentes/inventario.csv se anota el enlace permanente a la revisión descargada
(…/index.php?oldid=N), de modo que la cita apunte siempre al mismo texto
aunque el artículo cambie después.

Solo se usa en la fase de ingesta: la aplicación no consulta Wikipedia al responder.

Uso:
    python scripts/descargar_wikipedia.py            # descarga lo que falte
    python scripts/descargar_wikipedia.py --forzar   # vuelve a descargar todo
    python scripts/descargar_wikipedia.py --buscar "crisis del petróleo"   # ayuda a encontrar títulos
"""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import date
from urllib.parse import quote, urlencode

from inventario import RAIZ, bajar, guardar_inventario, leer_inventario

CONFIG = RAIZ / "fuentes" / "wikipedia.json"
DESTINO = RAIZ / "data" / "raw" / "documentos" / "wikipedia"
MIN_PALABRAS = 150


def api(idioma, **parametros):
    url = f"https://{idioma}.wikipedia.org/w/api.php?" + urlencode(
        {"format": "json", "formatversion": 2, **parametros}
    )
    return json.loads(bajar(url))


def articulo(idioma, titulo):
    """Devuelve (título final, id de revisión, fecha de revisión, texto) o None si no existe."""
    datos = api(
        idioma, action="query", titles=titulo, redirects=1,
        prop="extracts|revisions", explaintext=1, rvprop="ids|timestamp",
    )
    pagina = datos["query"]["pages"][0]
    if pagina.get("missing") or "extract" not in pagina:
        return None
    revision = pagina["revisions"][0]
    return pagina["title"], revision["revid"], revision["timestamp"], pagina["extract"]


def nombre_seguro(titulo):
    return re.sub(r"[^\w.-]+", "_", titulo, flags=re.UNICODE).strip("_")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forzar", action="store_true")
    parser.add_argument("--buscar", help="Busca títulos de artículos y termina")
    args = parser.parse_args()

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    idioma = config["idioma"]

    if args.buscar:
        resultados = api(idioma, action="query", list="search", srsearch=args.buscar, srlimit=8)
        for r in resultados["query"]["search"]:
            print(r["title"])
        return

    inventario = leer_inventario()
    fallos = []
    for hito, titulos in config["hitos"].items():
        for titulo in titulos:
            ruta = DESTINO / hito / f"{nombre_seguro(titulo)}.txt"
            relativa = ruta.relative_to(RAIZ).as_posix()
            if ruta.exists() and not args.forzar:
                print(f"· ya existe  {relativa}")
                continue
            try:
                resultado = articulo(idioma, titulo)
            except Exception as error:
                fallos.append((titulo, str(error)))
                print(f"✗ error      {titulo}: {error}")
                continue
            if resultado is None:
                fallos.append((titulo, "no existe"))
                print(f"✗ no existe  {titulo}")
                continue
            titulo_final, revid, marca, texto = resultado
            palabras = len(texto.split())
            if palabras < MIN_PALABRAS:
                fallos.append((titulo, f"solo {palabras} palabras"))
                print(f"✗ muy corto  {titulo} ({palabras} palabras)")
                continue
            contenido = texto.encode("utf-8")
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(contenido)
            enlace = f"https://{idioma}.wikipedia.org/w/index.php?title={quote(titulo_final.replace(' ', '_'))}&oldid={revid}"
            identificador = f"wikipedia_{nombre_seguro(titulo_final)}"
            inventario[identificador] = {
                "id": identificador,
                "titulo": titulo_final,
                "autor_institucion": f"Wikipedia en {idioma} (colaboradores)",
                "tipo": "enciclopedico",
                "formato": "txt",
                "periodo": "",
                "url": enlace,
                "fecha_descarga": date.today().isoformat(),
                "licencia": config["licencia"],
                "ruta": relativa,
                "sha256": hashlib.sha256(contenido).hexdigest(),
                "notas": f"Hito: {hito}. Revisión {revid} del {marca[:10]}. {palabras} palabras.",
            }
            guardar_inventario(inventario)
            redirigido = f" (→ {titulo_final})" if titulo_final != titulo else ""
            print(f"✓ descargado {relativa}{redirigido} · {palabras} palabras")
            time.sleep(1.5)  # cortesía con la API (evita el error 429)

    if fallos:
        print(f"\n{len(fallos)} artículos sin descargar. Usa --buscar para encontrar el título correcto.")
        sys.exit(1)


if __name__ == "__main__":
    main()
