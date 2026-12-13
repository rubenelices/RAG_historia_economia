"""Cosecha candidatos de documentos a partir de APIs públicas sin clave.

El script NO descarga los documentos: solo consulta metadatos y escribe una
lista de candidatos (JSON) que se revisará después. Fuentes:

    1. OpenAlex: artículos y informes en abierto con licencia CC BY/CC0.
    2. Banco Mundial (Documents & Reports): informes con PDF.
    3. BCE: discursos (CSV oficial de la web del BCE).
    4. BIS: discursos de banqueros centrales (feed RSS, solo los recientes).

Uso:
    python scripts/cosechar_apis.py --salida candidatos/apis.json
    python scripts/cosechar_apis.py --salida apis.json --urls-existentes urls_existentes.txt
"""

import argparse
import csv
import html
import io
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

UA = {"User-Agent": "MemoriaEconomicaRAG/0.1 (proyecto academico)"}
PAUSA = 1.1  # segundos entre peticiones

# Hitos: (nombre, año inicial, año final)
HITOS = [
    ("patron_oro_entreguerras", 1900, 1928),
    ("gran_depresion", 1929, 1944),
    ("bretton_woods_posguerra", 1945, 1972),
    ("petroleo_estanflacion_deuda_latam", 1973, 1989),
    ("globalizacion_integracion_euro", 1990, 2006),
    ("crisis_2008", 2007, 2009),
    ("deuda_europea", 2010, 2019),
    ("covid", 2020, 2021),
    ("reciente", 2022, 2100),
]

# Consultas de OpenAlex: (texto, hito, tema)
CONSULTAS_OA = [
    ("Great Depression gold standard", "gran_depresion", "Gran Depresión y patrón oro"),
    ("interwar gold standard collapse", "patron_oro_entreguerras", "Patrón oro y entreguerras"),
    ("German reparations hyperinflation 1923", "patron_oro_entreguerras", "Reparaciones e hiperinflación alemana"),
    ("Spanish Civil War economy", "gran_depresion", "Economía de la Guerra Civil española"),
    ("Marshall Plan postwar reconstruction", "bretton_woods_posguerra", "Plan Marshall y reconstrucción"),
    ("Bretton Woods collapse", "bretton_woods_posguerra", "Fin de Bretton Woods"),
    ("Spanish economy Franco stabilization plan 1959", "bretton_woods_posguerra", "Plan de Estabilización de 1959"),
    ("oil shock 1973 stagflation", "petroleo_estanflacion_deuda_latam", "Crisis del petróleo y estanflación"),
    ("Volcker disinflation", "petroleo_estanflacion_deuda_latam", "Desinflación de Volcker"),
    ("Latin American debt crisis 1980s", "petroleo_estanflacion_deuda_latam", "Crisis de la deuda latinoamericana"),
    ("Spanish transition economy industrial restructuring", "petroleo_estanflacion_deuda_latam", "Transición y reconversión en España"),
    ("Plaza Accord exchange rates", "petroleo_estanflacion_deuda_latam", "Acuerdo del Plaza"),
    ("European exchange rate mechanism crisis 1992", "globalizacion_integracion_euro", "Crisis del SME de 1992"),
    ("Asian financial crisis 1997", "globalizacion_integracion_euro", "Crisis asiática de 1997"),
    ("dot-com bubble", "globalizacion_integracion_euro", "Burbuja puntocom"),
    ("Enron Sarbanes-Oxley consequences", "globalizacion_integracion_euro", "Enron y Sarbanes-Oxley"),
    ("China WTO accession trade", "globalizacion_integracion_euro", "Adhesión de China a la OMC"),
    ("euro introduction monetary union", "globalizacion_integracion_euro", "Creación del euro"),
    ("Spanish housing bubble", "globalizacion_integracion_euro", "Burbuja inmobiliaria española"),
    ("historia económica de España", "bretton_woods_posguerra", "Historia económica de España"),
    ("Great Recession transmission", "crisis_2008", "Transmisión de la Gran Recesión"),
    ("Lehman Brothers global financial crisis", "crisis_2008", "Quiebra de Lehman y crisis financiera"),
    ("subprime mortgage crisis causes", "crisis_2008", "Hipotecas subprime"),
    ("euro area sovereign debt crisis", "deuda_europea", "Crisis de deuda soberana en el euro"),
    ("Greek crisis bailout", "deuda_europea", "Rescate de Grecia"),
    ("ECB quantitative easing", "deuda_europea", "QE del BCE"),
    ("Spain banking crisis bailout 2012", "deuda_europea", "Rescate bancario de España"),
    ("Brexit economic impact", "deuda_europea", "Brexit"),
    ("COVID-19 economic impact", "covid", "Impacto económico del COVID-19"),
    ("inflation 2022 energy Ukraine", "reciente", "Inflación 2022 y guerra de Ucrania"),
]

# Consultas del Banco Mundial: (texto, hito, tema)
CONSULTAS_BM = [
    ("debt crisis developing countries", "petroleo_estanflacion_deuda_latam", "Crisis de deuda de los países en desarrollo"),
    ("Latin America lost decade", "petroleo_estanflacion_deuda_latam", "Década perdida de América Latina"),
    ("East Asian crisis", "globalizacion_integracion_euro", "Crisis del Este Asiático"),
    ("global financial crisis", "crisis_2008", "Crisis financiera global"),
    ("financial crisis transmission developing countries", "crisis_2008", "Transmisión de la crisis a países emergentes"),
    ("euro area crisis spillovers", "deuda_europea", "Contagio de la crisis del euro"),
    ("commodity prices", "deuda_europea", "Precios de las materias primas"),
    ("COVID-19 economic impact", "covid", "Impacto económico del COVID-19"),
    ("inflation energy prices war Ukraine", "reciente", "Inflación y guerra de Ucrania"),
    ("oil price shock", "petroleo_estanflacion_deuda_latam", "Shocks del petróleo"),
]

# Palabras clave para los discursos (BCE y BIS)
CLAVES = [
    "crisis", "euro", "greece", "greek", "inflation", "energy", "pandemic", "covid", "2008",
    "lehman", "sovereign", "debt", "spain", "spanish", "banking union", "financial stability",
    "quantitative easing", "asset purchase", "monetary union", "ukraine", "recession",
]

LICENCIAS_OA = "cc-by|cc-by-sa|cc0|public-domain"
LICENCIAS_NUEVAS = {
    "openalex_cc_by": "Documento en acceso abierto con licencia Creative Commons (CC BY, CC BY-SA, CC0 o dominio público); "
                      "la licencia concreta figura en el campo licencia_original",
}


def hito_de(anio):
    """Devuelve el hito que corresponde a un año."""
    for nombre, ini, fin in HITOS:
        if ini <= anio <= fin:
            return nombre
    return None


def slug(texto, n=5):
    """Convierte un texto en snake_case ascii con las n primeras palabras."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    palabras = re.findall(r"[a-z0-9]+", t.lower())
    return "_".join(palabras[:n]) or "doc"


def pedir(url, params=None):
    """GET con pausa, User-Agent honesto y un solo reintento ante errores de red."""
    for intento in range(4):
        time.sleep(PAUSA)
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            if r.status_code == 200:
                return r
            print(f"  aviso: {r.status_code} en {url}", file=sys.stderr)
            if r.status_code == 429:  # límite de uso: esperamos lo que pide el servidor
                time.sleep(min(int(r.headers.get("Retry-After", 30)), 90) + 1)
                continue
            if r.status_code == 403:
                return None  # no sorteamos bloqueos
        except requests.RequestException as e:
            print(f"  aviso: {e}", file=sys.stderr)
    return None


# ---------------------------------------------------------------- OpenAlex
def cosechar_openalex(tope=150, por_consulta=5):
    """Busca obras en abierto con licencia permisiva y PDF directo."""
    salida = []
    for texto, hito, tema in CONSULTAS_OA:
        if len(salida) >= tope:
            break
        params = {
            "search": texto,
            "filter": ("open_access.is_oa:true,best_oa_location.license:" + LICENCIAS_OA +
                       ",language:en|es,type:article|preprint|report"),
            "sort": "cited_by_count:desc",
            "per-page": 25,
            "select": "id,title,publication_year,authorships,best_oa_location,language,type,cited_by_count",
        }
        r = pedir("https://api.openalex.org/works", params)
        if r is None:
            continue
        n = 0
        for w in r.json().get("results", []):
            loc = w.get("best_oa_location") or {}
            pdf = loc.get("pdf_url")
            lic = (loc.get("license") or "").lower()
            if not pdf or not w.get("title") or lic not in LICENCIAS_OA.split("|"):
                continue
            if w.get("language") not in ("en", "es"):
                continue
            autores = [a["author"]["display_name"] for a in w.get("authorships", [])[:3]
                       if a.get("author")]
            fuente = (loc.get("source") or {}).get("display_name") or ""
            anio = w.get("publication_year") or 0
            salida.append({
                "id": f"oa_{anio}_{slug(w['title'])}",
                "hito": hito,
                "tipo": "academico",
                "idioma": w["language"],
                "fecha": str(anio),
                "licencia": "openalex_cc_by",
                "licencia_original": lic,
                "titulo": w["title"],
                "autor": ", ".join(autores) + (f" ({fuente})" if fuente else ""),
                "url": pdf,
                "formato": "pdf",
                "tema": tema,
                "origen": "openalex",
            })
            n += 1
            if n >= por_consulta or len(salida) >= tope:
                break
        print(f"  OpenAlex '{texto}': {n}")
    return salida


# ------------------------------------------------------------- Banco Mundial
def cosechar_banco_mundial(tope=60, por_consulta=6):
    """Consulta la API de documentos del Banco Mundial (solo con pdfurl)."""
    salida = []
    for texto, hito, tema in CONSULTAS_BM:
        if len(salida) >= tope:
            break
        params = {
            "format": "json", "qterm": texto, "rows": 40, "os": 0,
            "fl": "docdt,display_title,pdfurl,lang_exact,docty,authors,repnb,count",
            "lang_exact": "English",
        }
        r = pedir("https://search.worldbank.org/api/v3/wds", params)
        if r is None:
            continue
        n = 0
        for clave, d in r.json().get("documents", {}).items():
            pdf = d.get("pdfurl")
            if not pdf or not d.get("display_title"):
                continue
            idioma = "english"  # la consulta ya filtra por lang_exact=English
            anio = (d.get("docdt") or "")[:4]
            if not anio.isdigit():
                continue
            salida.append({
                "id": f"bm_{anio}_{slug(d['display_title'])}",
                "hito": hito,
                "tipo": "institucional",
                "idioma": "en",
                "fecha": anio,
                "licencia": "banco_mundial",
                "titulo": d["display_title"],
                "autor": f"Banco Mundial ({d.get('docty', 'documento')}"
                         + (f", {d['repnb']}" if d.get("repnb") else "") + ")",
                "url": pdf.replace("http://", "https://"),
                "formato": "pdf",
                "tema": tema,
                "origen": "banco_mundial_api",
            })
            n += 1
            if n >= por_consulta:
                break
        print(f"  Banco Mundial '{texto}': {n}")
    return salida[:tope]


# ---------------------------------------------------------------------- BCE
def puntuar(titulo, texto):
    """Puntúa un discurso por cuántas palabras clave aparecen (título pesa más)."""
    t = (titulo or "").lower()
    c = (texto or "")[:6000].lower()
    return sum(3 * (k in t) + min(c.count(k), 5) for k in CLAVES)


def cosechar_bce(tope=60, max_por_hito=12):
    """Elige los discursos del BCE más relevantes y localiza su página."""
    print("  Descargando CSV de discursos del BCE (solo metadatos y texto para puntuar)...")
    r = pedir("https://www.ecb.europa.eu/press/key/shared/data/all_ECB_speeches.csv")
    if r is None:
        return []
    csv.field_size_limit(10**9)
    filas = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline=""), delimiter="|"))
    puntuados = []
    for f in filas:
        anio = int((f["date"] or "0")[:4] or 0)
        hito = hito_de(anio)
        if hito in (None, "patron_oro_entreguerras", "gran_depresion", "bretton_woods_posguerra",
                    "petroleo_estanflacion_deuda_latam"):
            continue
        puntuados.append((puntuar(f["title"], f["contents"]), hito, f))
    puntuados.sort(key=lambda x: -x[0])
    elegidos, cuenta = [], {}
    for p, hito, f in puntuados:
        if p < 8 or cuenta.get(hito, 0) >= max_por_hito or len(elegidos) >= tope:
            continue
        cuenta[hito] = cuenta.get(hito, 0) + 1
        elegidos.append((hito, f))

    # El CSV no trae la URL: se saca de la lista anual de la web del BCE.
    enlaces = {}
    for anio in sorted({f["date"][:4] for _, f in elegidos}):
        rr = pedir(f"https://www.ecb.europa.eu/press/key/date/{anio}/html/index_include.en.html")
        if rr is None:
            continue
        for m in re.finditer(r'<dt isoDate="([\d-]+)">.*?<a href="([^"]+\.en\.html)"[^>]*>(.*?)</a>',
                             rr.text, re.S):
            enlaces[(m.group(1), clave_titulo(m.group(3)))] = m.group(2)
    salida = []
    for hito, f in elegidos:
        url = enlaces.get((f["date"], clave_titulo(f["speakers"] + " " + f["title"])))
        if url is None:  # a veces el título de la lista no lleva el nombre del orador
            url = next((u for (d, t), u in enlaces.items()
                        if d == f["date"] and clave_titulo(f["title"]) in t), None)
        if url is None:
            continue
        anio = f["date"][:4]
        salida.append({
            "id": f"bce_{anio}_{slug(f['title'])}",
            "hito": hito,
            "tipo": "primario",
            "idioma": "en",
            "fecha": anio,
            "licencia": "bce",
            "titulo": f["title"],
            "autor": f"{f['speakers']} (BCE, discurso del {f['date']})",
            "url": "https://www.ecb.europa.eu" + url,
            "formato": "html",
            "tema": f["subtitle"][:100] or f["title"],
            "origen": "bce_discursos",
        })
    print(f"  BCE: {len(salida)} discursos")
    return salida


def clave_titulo(t):
    """Normaliza un título para compararlo (sin etiquetas, sin acentos, en minúsculas)."""
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


# ---------------------------------------------------------------------- BIS
def cosechar_bis(tope=60):
    """Lee el feed RSS de discursos del BIS (solo trae los más recientes).

    El listado completo está tras una protección anti-bots y el zip de todos
    los discursos es demasiado grande, así que solo se usa el feed.
    """
    r = pedir("https://www.bis.org/doclist/cbspeeches.rss")
    if r is None:
        return []
    salida = []
    for it in re.findall(r"<item .*?</item>", r.text, re.S):
        url = re.search(r'<item rdf:about="([^"]+)"', it).group(1)
        titulo = html.unescape(re.search(r"<title>(.*?)</title>", it, re.S).group(1)).strip()
        fecha = re.search(r"<dc:date>(\d{4})-(\d\d)-(\d\d)", it)
        desc = re.search(r"<description>(.*?)</description>", it, re.S)
        desc = html.unescape(desc.group(1)) if desc else ""
        if not fecha or puntuar(titulo, desc) < 3:
            continue
        anio = int(fecha.group(1))
        salida.append({
            "id": f"bis_{anio}_{slug(titulo)}",
            "hito": hito_de(anio),
            "tipo": "primario",
            "idioma": "en",
            "fecha": str(anio),
            "licencia": "bis",
            "titulo": titulo,
            "autor": f"Discurso de banquero central (BIS, central bankers' speeches, {fecha.group(0)[-10:]})",
            "url": url,
            "formato": "html",
            "tema": titulo[:100],
            "origen": "bis_discursos",
        })
    print(f"  BIS: {len(salida)} discursos")
    return salida[:tope]


# ------------------------------------------------------------------- común
def limpiar(candidatos, ruta_urls):
    """Quita duplicados y URLs que ya están en el corpus."""
    existentes = set()
    if ruta_urls and Path(ruta_urls).exists():
        existentes = {l.strip().rstrip("/") for l in open(ruta_urls, encoding="utf-8") if l.strip()}
    vistos_url, vistos_id, limpios = set(), set(), []
    for c in candidatos:
        u = c["url"].rstrip("/")
        if u in existentes or u in vistos_url:
            continue
        base, k = c["id"], 2
        while c["id"] in vistos_id:
            c["id"] = f"{base}_{k}"
            k += 1
        vistos_url.add(u)
        vistos_id.add(c["id"])
        limpios.append(c)
    return limpios


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", required=True, help="ruta del JSON de candidatos")
    ap.add_argument("--urls-existentes", default=None, help="fichero con URLs ya presentes en el corpus")
    args = ap.parse_args()

    candidatos = []
    for nombre, funcion in [("OpenAlex", cosechar_openalex), ("Banco Mundial", cosechar_banco_mundial),
                            ("BCE", cosechar_bce), ("BIS", cosechar_bis)]:
        print(f"== {nombre}")
        try:
            candidatos += funcion()
        except Exception as e:  # una fuente caída no debe tumbar las demás
            print(f"  fallo en {nombre}: {e}", file=sys.stderr)

    candidatos = limpiar(candidatos, args.urls_existentes)
    candidatos.append({"_licencias_nuevas": LICENCIAS_NUEVAS})
    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    Path(args.salida).write_text(json.dumps(candidatos, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\nResumen por fuente y hito:")
    resumen = {}
    for c in candidatos[:-1]:
        resumen.setdefault(c["origen"], {}).setdefault(c["hito"], 0)
        resumen[c["origen"]][c["hito"]] += 1
    for o, d in resumen.items():
        print(f"  {o}: {sum(d.values())}  {d}")


if __name__ == "__main__":
    main()
