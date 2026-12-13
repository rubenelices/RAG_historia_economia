"""Incorpora documentos candidatos al catálogo fuentes/documentos.json.

Los candidatos llegan como ficheros JSON (listas de documentos con el mismo
formato que el catálogo, más «origen» y «tema»), salidos de búsquedas manuales
o de scripts/cosechar_apis.py. Este script:

  1. valida cada candidato (campos, hito, tipo, idioma, formato);
  2. descarta licencias que no permiten reutilizar (-NC, -ND) y duplicados
     (misma URL normalizada, mismo título o ya presentes en el catálogo);
  3. añade las licencias nuevas que declaren los ficheros;
  4. sin --aplicar solo informa; con --aplicar escribe el catálogo.

    python scripts/incorporar_candidatos.py carpeta_candidatos/
    python scripts/incorporar_candidatos.py carpeta_candidatos/ --aplicar
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from memoria_economica.texto import clave  # noqa: E402

CATALOGO = RAIZ / "fuentes" / "documentos.json"
WIKIPEDIA = RAIZ / "fuentes" / "wikipedia.json"
HITOS = {
    "patron_oro_entreguerras", "gran_depresion", "bretton_woods_posguerra",
    "petroleo_estanflacion_deuda_latam", "globalizacion_integracion_euro",
    "crisis_2008", "deuda_europea", "covid", "reciente",
    "pensamiento_economico", "conceptos_basicos",       # sin época: ideas y conceptos
}
TIPOS = {"academico", "institucional", "primario"}
OBLIGATORIOS = ("id", "hito", "tipo", "idioma", "fecha", "licencia", "titulo", "autor", "url")
CAMPOS = OBLIGATORIOS + ("formato", "paginas", "origen", "tema", "region", "licencia_original")
LICENCIA_RESTRICTIVA = re.compile(r"\b(nc|nd)\b|non.?commercial|no.?deriv", re.IGNORECASE)


def url_normalizada(url):
    """>>> url_normalizada("https://www.BIS.org/publ/work64.pdf/")
    'bis.org/publ/work64.pdf'
    """
    url = re.sub(r"^https?://(www\.)?", "", url.strip(), flags=re.IGNORECASE)
    dominio, _, resto = url.partition("/")
    return (dominio.lower() + "/" + resto).rstrip("/").replace("//", "/")


def id_valido(texto):
    """>>> id_valido("BdE 2019 Plan-Estabilización")
    'bde_2019_plan_estabilizacion'
    """
    return re.sub(r"[^a-z0-9]+", "_", clave(texto)).strip("_")[:80]


def leer_candidatos(carpeta):
    """Devuelve (candidatos con su fichero de origen, licencias nuevas, artículos de Wikipedia por hito)."""
    candidatos, licencias, wikipedia = [], {}, {}
    for fichero in sorted(Path(carpeta).glob("*.json")):
        datos = json.loads(fichero.read_text(encoding="utf-8"))
        for elemento in datos if isinstance(datos, list) else datos.get("documentos", []):
            if "_licencias_nuevas" in elemento:
                licencias.update(elemento["_licencias_nuevas"])
            elif "_wikipedia" in elemento:
                for hito, titulos in elemento["_wikipedia"].items():
                    wikipedia.setdefault(hito, []).extend(titulos)
            elif any(k.startswith("_") for k in elemento) and "url" not in elemento:
                continue   # notas de los buscadores (_no_verificados…), no son documentos
            else:
                candidatos.append((fichero.name, elemento))
        if isinstance(datos, dict):
            licencias.update(datos.get("_licencias_nuevas", {}))
    return candidatos, licencias, wikipedia


def problema(doc, licencias):
    """Motivo por el que un candidato no entra, o None si es válido."""
    if doc.get("sin_verificar_red") or "sin_verificar" in str(doc.get("origen", "")):
        return "URL sin verificar"
    faltan = [c for c in OBLIGATORIOS if not str(doc.get(c, "")).strip()]
    if faltan:
        return "faltan campos: " + ", ".join(faltan)
    if doc["hito"] not in HITOS:
        return f'hito desconocido: {doc["hito"]}'
    if doc["tipo"] not in TIPOS:
        return f'tipo desconocido: {doc["tipo"]}'
    if doc["idioma"] not in ("es", "en"):
        return f'idioma: {doc["idioma"]}'
    if doc.get("formato", "pdf") not in ("pdf", "html", "txt"):
        return f'formato: {doc["formato"]}'
    if doc["licencia"] not in licencias:
        return f'licencia sin declarar: {doc["licencia"]}'
    if LICENCIA_RESTRICTIVA.search(str(doc.get("licencia_original", ""))):
        return f'licencia restrictiva: {doc["licencia_original"]}'
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("carpeta", help="carpeta con los ficheros JSON de candidatos")
    parser.add_argument("--aplicar", action="store_true", help="escribe fuentes/documentos.json")
    args = parser.parse_args()

    catalogo = json.loads(CATALOGO.read_text(encoding="utf-8"))
    candidatos, licencias_nuevas, wikipedia = leer_candidatos(args.carpeta)
    licencias = dict(catalogo["licencias"])
    for k, v in licencias_nuevas.items():
        licencias.setdefault(k, v)

    ids = {d["id"] for d in catalogo["documentos"]}
    urls = {url_normalizada(d["url"]) for d in catalogo["documentos"]}
    titulos = {clave(d["titulo"]) for d in catalogo["documentos"]}

    nuevos, rechazos = [], Counter()
    for fichero, doc in candidatos:
        motivo = problema(doc, licencias)
        if not motivo and url_normalizada(doc["url"]) in urls:
            motivo = "URL repetida"
        if not motivo and clave(doc["titulo"]) in titulos:
            motivo = "título repetido"
        if motivo:
            rechazos[motivo.split(":")[0]] += 1
            continue
        doc = {c: doc[c] for c in CAMPOS if c in doc}
        doc["id"] = base = id_valido(doc["id"])
        n = 2
        while doc["id"] in ids:
            doc["id"], n = f"{base}_{n}", n + 1
        doc.setdefault("origen", Path(fichero).stem)
        ids.add(doc["id"])
        urls.add(url_normalizada(doc["url"]))
        titulos.add(clave(doc["titulo"]))
        nuevos.append(doc)

    print(f"Candidatos leídos: {len(candidatos)} · aceptados: {len(nuevos)} · rechazados: {sum(rechazos.values())}")
    for motivo, n in rechazos.most_common():
        print(f"   rechazo · {motivo}: {n}")
    for nombre, campo in (("hito", "hito"), ("tipo", "tipo"), ("idioma", "idioma"), ("origen", "origen")):
        print(f"Por {nombre}: " + ", ".join(f"{k} {v}" for k, v in Counter(d[campo] for d in nuevos).most_common()))
    usadas = {d["licencia"] for d in nuevos} - set(catalogo["licencias"])
    if usadas:
        print("Licencias nuevas: " + ", ".join(sorted(usadas)))

    if args.aplicar and nuevos:
        catalogo["licencias"] = {k: licencias[k] for k in sorted(set(catalogo["licencias"]) | usadas)}
        catalogo["documentos"].extend(nuevos)
        CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Escrito {CATALOGO.relative_to(RAIZ)}: {len(catalogo['documentos'])} documentos")

    # artículos de Wikipedia propuestos: solo los que no estén ya en algún hito
    lista = json.loads(WIKIPEDIA.read_text(encoding="utf-8"))
    ya = {clave(t) for titulos in lista["hitos"].values() for t in titulos}
    nuevos_wiki = 0
    for hito, titulos in wikipedia.items():
        if hito not in HITOS:
            continue
        for titulo in titulos:
            if clave(titulo) not in ya:
                lista["hitos"].setdefault(hito, []).append(titulo)
                ya.add(clave(titulo))
                nuevos_wiki += 1
    print(f"Artículos de Wikipedia nuevos: {nuevos_wiki}")
    if args.aplicar and nuevos_wiki:
        WIKIPEDIA.write_text(json.dumps(lista, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
