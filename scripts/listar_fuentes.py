"""Escribe fuentes/lista_fuentes.txt: el inventario de fuentes/inventario.csv en texto legible.

Los documentos se agrupan por hito histórico, en orden cronológico; las series y
sus metadatos van al final, agrupados por institución. El CSV sigue siendo la
fuente de verdad: este fichero se regenera con `python scripts/listar_fuentes.py`.
"""

import csv
import re
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CSV = RAIZ / "fuentes" / "inventario.csv"
SALIDA = RAIZ / "fuentes" / "lista_fuentes.txt"

HITOS = {
    "patron_oro_entreguerras": "Patrón oro y entreguerras",
    "gran_depresion": "Gran Depresión",
    "bretton_woods_posguerra": "Bretton Woods y posguerra",
    "petroleo_estanflacion_deuda_latam": "Crisis del petróleo, estanflación y deuda latinoamericana",
    "globalizacion_integracion_euro": "Globalización, integración europea y euro",
    "crisis_2008": "Crisis financiera de 2008",
    "deuda_europea": "Crisis de la deuda europea",
    "covid": "Pandemia de COVID-19",
    "reciente": "Economía reciente (Brexit, guerra comercial, criptomonedas, desigualdad)",
    "espana": "España",
    "pensamiento_economico": "Pensamiento económico e ideologías (Marx, Smith, Keynes…)",
    "conceptos_basicos": "Conceptos económicos básicos",
}
TIPOS = {
    "enciclopedico": "Wikipedia",
    "institucional": "Institucional",
    "primario": "Fuente primaria",
    "academico": "Académico",
    "serie": "Serie",
    "metadatos": "Metadatos",
}


def hito(fila):
    m = re.search(r"Hito: (\w+)", fila["notas"])
    return m.group(1) if m else None


def revision(fila):
    m = re.search(r"Revisión \d+ del [\d-]+", fila["notas"])
    return m.group(0) if m else None


def ficha(n, f):
    detalles = [f["autor_institucion"], TIPOS.get(f["tipo"], f["tipo"]), f["formato"]]
    if f["periodo"]:
        detalles.append(f["periodo"])
    lineas = [
        f"[{n}] {f['titulo']}",
        "     " + " · ".join(detalles),
        f"     {f['url']}",
        f"     Descargado el {f['fecha_descarga']}. Licencia: {f['licencia']}",
    ]
    if rev := revision(f):
        lineas.append(f"     {rev}")
    lineas.append(f"     Fichero: {f['ruta']}")
    return "\n".join(lineas)


def main():
    filas = list(csv.DictReader(CSV.open(encoding="utf-8")))
    documentos = defaultdict(list)
    series = defaultdict(list)
    for f in filas:
        if f["tipo"] in ("serie", "metadatos"):
            series[f["autor_institucion"].split(" · ")[0]].append(f)
        else:
            documentos[hito(f)].append(f)

    n_docs = sum(len(v) for v in documentos.values())
    n_series = sum(1 for f in filas if f["tipo"] == "serie")
    n_meta = sum(1 for f in filas if f["tipo"] == "metadatos")
    wiki = sum(1 for f in filas if f["tipo"] == "enciclopedico")

    salida = [
        "LA MEMORIA ECONÓMICA · INVENTARIO DE FUENTES",
        "=" * 46,
        "",
        f"{len(filas)} ficheros: {n_docs} documentos ({wiki} artículos de Wikipedia y "
        f"{n_docs - wiki} institucionales, académicos y primarios),",
        f"{n_series} series de datos y {n_meta} ficheros de metadatos.",
        "Todo se descargó en la fase de ingesta; al responder no se consulta internet.",
        "Generado a partir de fuentes/inventario.csv (allí están también las huellas SHA-256).",
        "",
    ]

    n = 0
    salida += ["", "DOCUMENTOS POR HITO", "-" * 19]
    for clave in [*HITOS, None]:
        grupo = documentos.get(clave)
        if not grupo:
            continue
        titulo = HITOS.get(clave, "Sin hito asignado")
        salida += ["", f"## {titulo} ({len(grupo)})", ""]
        grupo.sort(key=lambda f: (f["tipo"] == "enciclopedico", f["titulo"].lower()))
        for f in grupo:
            n += 1
            salida += [ficha(n, f), ""]

    salida += ["", "SERIES DE DATOS Y METADATOS", "-" * 27]
    for institucion, grupo in sorted(series.items(), key=lambda kv: -len(kv[1])):
        salida += ["", f"## {institucion} ({len(grupo)})", ""]
        grupo.sort(key=lambda f: (f["tipo"] == "metadatos", f["titulo"].lower()))
        for f in grupo:
            n += 1
            salida += [ficha(n, f), ""]

    SALIDA.write_text("\n".join(salida).rstrip() + "\n", encoding="utf-8")
    print(f"{n} fuentes escritas en {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
