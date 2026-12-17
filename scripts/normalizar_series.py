"""Une las series descargadas en una base de datos SQLite normalizada.

Lee los ficheros originales de data/raw/series (JSON del Banco Mundial,
JSON-stat de Eurostat, CSV de FRED y Excel de Maddison y de Jordà-Schularick-Taylor) y los carga en
data/processed/economia.db con este modelo:

    fuentes(fuente_id PK, titulo, institucion, url, fecha_descarga, licencia, ruta, sha256)
    indicadores(indicador_id PK, nombre, unidad, medida, anio_base, frecuencia,
                definicion, codigo_original, fuente_id → fuentes)
    territorios(territorio_id PK, nombre, nombre_en, tipo, region, notas)
    territorio_alias(alias, territorio_id → territorios)
    observaciones(observacion_id PK, indicador_id → indicadores,
                  territorio_id → territorios, periodo, anio, valor, estado, ubicacion)
        UNIQUE(indicador_id, territorio_id, periodo)

«medida» distingue niveles, tasas de variación, ratios e índices, para que
la capa de cálculo no sume tasas ni compare magnitudes incompatibles.
«ubicacion» señala el registro exacto del fichero original de cada cifra.

La base se reconstruye entera en cada ejecución; los originales no se tocan.

Uso:
    python scripts/normalizar_series.py           # crea data/processed/economia.db
    python scripts/normalizar_series.py --csv     # además exporta las observaciones a CSV
"""

import argparse
import csv
import json
import re
import sqlite3
import sys

from openpyxl import load_workbook

from inventario import RAIZ, leer_inventario

sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.texto import clave  # noqa: E402

CONFIG = RAIZ / "fuentes" / "series.json"
SERIES = RAIZ / "data" / "raw" / "series"
BASE = RAIZ / "data" / "processed" / "economia.db"

ESQUEMA = """
CREATE TABLE fuentes (
    fuente_id TEXT PRIMARY KEY, titulo TEXT, institucion TEXT, url TEXT,
    fecha_descarga TEXT, licencia TEXT, ruta TEXT, sha256 TEXT
);
CREATE TABLE indicadores (
    indicador_id TEXT PRIMARY KEY, nombre TEXT NOT NULL, unidad TEXT NOT NULL,
    medida TEXT NOT NULL CHECK (medida IN ('nivel', 'tasa', 'ratio', 'indice')),
    anio_base TEXT, frecuencia TEXT NOT NULL, definicion TEXT, codigo_original TEXT,
    fuente_id TEXT NOT NULL REFERENCES fuentes(fuente_id)
);
CREATE TABLE territorios (
    territorio_id TEXT PRIMARY KEY, nombre TEXT NOT NULL, nombre_en TEXT,
    tipo TEXT NOT NULL CHECK (tipo IN ('pais', 'agregado', 'historico')), region TEXT, notas TEXT
);
CREATE TABLE territorio_alias (
    alias TEXT NOT NULL, territorio_id TEXT NOT NULL REFERENCES territorios(territorio_id),
    PRIMARY KEY (alias, territorio_id)
);
CREATE TABLE observaciones (
    observacion_id INTEGER PRIMARY KEY,
    indicador_id TEXT NOT NULL REFERENCES indicadores(indicador_id),
    territorio_id TEXT NOT NULL REFERENCES territorios(territorio_id),
    periodo TEXT NOT NULL, anio INTEGER NOT NULL, valor REAL NOT NULL,
    estado TEXT, ubicacion TEXT NOT NULL,
    UNIQUE (indicador_id, territorio_id, periodo)
);
CREATE INDEX obs_busqueda ON observaciones (indicador_id, territorio_id, anio);
"""

# Códigos geográficos de Eurostat → identificador de territorio común.
EUROSTAT_GEO = {"ES": "ESP", "DE": "DEU", "IE": "IRL", "EL": "GRC", "FR": "FRA", "IT": "ITA", "PT": "PRT"}
AGREGADOS_EUROSTAT = {
    "EA20": ("Zona euro (20 países, Eurostat)", "Euro area – 20 countries (from 2023)",
             "Composición fija de los 20 países que usan el euro desde 2023, aplicada a toda la serie."),
    "EU27_2020": ("Unión Europea (27 países, Eurostat)", "European Union – 27 countries (from 2020)",
                  "Composición fija de los 27 Estados miembros tras la salida del Reino Unido, aplicada a toda la serie."),
}
# Alias adicionales en español (los nombres oficiales y códigos ISO se añaden automáticamente).
ALIAS_EXTRA = {
    "USA": ["estados unidos", "ee uu", "eeuu", "eua", "usa", "norteamerica"],
    "GBR": ["reino unido", "gran bretana", "inglaterra"],
    "WLD": ["mundo", "mundial", "global", "economia mundial"],
    "EA20": ["zona euro", "eurozona", "zona del euro", "area del euro"],
    "EMU": ["zona euro", "eurozona", "zona del euro", "area del euro"],
    "EU27_2020": ["union europea", "ue", "ue27", "ue 27"],
    "EUU": ["union europea", "ue"],
    "DEU": ["alemania occidental", "rfa"],
    "EAS": ["asia oriental", "asia oriental y el pacifico", "asia este"],
    "SAS": ["asia meridional", "asia del sur", "sur de asia"],
    "ECS": ["europa y asia central"],
    "LCN": ["america latina", "latinoamerica", "america latina y el caribe", "iberoamerica"],
    "SSF": ["africa subsahariana"],
    "MEA": ["oriente medio y norte de africa", "oriente proximo"],
    "NAC": ["america del norte", "norteamerica"],
}


class Cargador:
    def __init__(self, conexion, inventario):
        self.db = conexion
        self.inventario = inventario
        self.territorios = {}
        self.n_obs = 0

    def fuente(self, fuente_id):
        fila = self.inventario[fuente_id]
        self.db.execute(
            "INSERT OR IGNORE INTO fuentes VALUES (?,?,?,?,?,?,?,?)",
            (fuente_id, fila["titulo"], fila["autor_institucion"], fila["url"], fila["fecha_descarga"],
             fila["licencia"], fila["ruta"], fila["sha256"]),
        )

    def indicador(self, indicador_id, nombre, unidad, medida, anio_base, frecuencia, definicion, codigo, fuente_id):
        self.db.execute(
            "INSERT INTO indicadores VALUES (?,?,?,?,?,?,?,?,?)",
            (indicador_id, nombre, unidad, medida, anio_base or None, frecuencia, definicion, codigo, fuente_id),
        )

    def territorio(self, territorio_id, nombre, nombre_en=None, tipo="pais", region=None, notas=None, alias=()):
        if territorio_id not in self.territorios:
            self.territorios[territorio_id] = {"nombre": nombre, "nombre_en": nombre_en, "tipo": tipo,
                                               "region": region, "notas": notas, "alias": set()}
        t = self.territorios[territorio_id]
        t["alias"].update(clave(a) for a in (nombre, nombre_en, territorio_id, *alias) if a)

    def observaciones(self, filas):
        cursor = self.db.executemany("INSERT INTO observaciones VALUES (NULL,?,?,?,?,?,?,?)", filas)
        self.n_obs += cursor.rowcount

    def guardar_territorios(self):
        for tid, extra in ALIAS_EXTRA.items():
            if tid in self.territorios:
                self.territorios[tid]["alias"].update(clave(a) for a in extra)
        for tid, t in self.territorios.items():
            self.db.execute("INSERT INTO territorios VALUES (?,?,?,?,?,?)",
                            (tid, t["nombre"], t["nombre_en"], t["tipo"], t["region"], t["notas"]))
            self.db.executemany("INSERT INTO territorio_alias VALUES (?,?)", [(a, tid) for a in sorted(t["alias"])])


def periodo_fred(fecha, frecuencia):
    anio, mes, _ = fecha.split("-")
    if frecuencia == "anual":
        return anio
    if frecuencia == "trimestral":
        return f"{anio}-T{(int(mes) - 1) // 3 + 1}"
    return f"{anio}-{mes}"


def cargar_territorios_bm(c):
    datos = json.loads((SERIES / "directas" / "worldbank_paises_es.json").read_text(encoding="utf-8"))[1]
    for t in datos:
        agregado = t["region"]["id"] == "NA"
        c.territorio(t["id"], t["name"].strip(), tipo="agregado" if agregado else "pais",
                     region=None if agregado else t["region"]["value"].strip(),
                     notas="Agregado del Banco Mundial" if agregado else None, alias=[t["iso2Code"]])


def cargar_banco_mundial(c, config):
    for s in config["worldbank"]["series"]:
        codigo = s["codigo"]
        fuente_id = f"worldbank_{codigo}"
        c.fuente(fuente_id)
        meta = json.loads((SERIES / "worldbank" / f"{codigo}_meta.json").read_text(encoding="utf-8"))[1][0]
        base = re.search(r"constant (\d{4})", meta["name"])
        c.indicador(f"wb:{codigo}", s["nombre"],
                    s["unidad"].replace("(año base en metadatos)", f"de {base.group(1)}") if base else s["unidad"],
                    s["medida"], base.group(1) if base else None, "anual",
                    f'{meta["name"]}. {meta.get("sourceNote", "")}'.strip(), codigo, fuente_id)
        registros = json.loads((SERIES / "worldbank" / f"{codigo}.json").read_text(encoding="utf-8"))[1]
        filas = []
        for numero, r in enumerate(registros, 1):
            if r["value"] is None or not r["countryiso3code"]:
                continue
            tid = r["countryiso3code"]
            c.territorio(tid, r["country"]["value"], nombre_en=r["country"]["value"])
            filas.append((f"wb:{codigo}", tid, r["date"], int(r["date"]), float(r["value"]),
                          r["obs_status"] or None, f"registro {numero}"))
        c.observaciones(filas)


def cargar_eurostat(c, config):
    for s in config["eurostat"]["series"]:
        codigo = s["codigo"]
        fuente_id = f"eurostat_{codigo}"
        c.fuente(fuente_id)
        d = json.loads((SERIES / "eurostat" / f"{codigo}.json").read_text(encoding="utf-8"))
        dims, tamanos = d["id"], d["size"]
        indices = {dim: {pos: cod for cod, pos in d["dimension"][dim]["category"]["index"].items()} for dim in dims}
        etiquetas_unidad = d["dimension"]["unit"]["category"]["label"]
        for unidad, u in s["unidades"].items():
            c.indicador(f"eurostat:{codigo}:{unidad}", u["nombre"], u["unidad"], u["medida"], u["anio_base"],
                        s["frecuencia"], f'{d.get("label", s["nombre"])}. {etiquetas_unidad.get(unidad, unidad)}.',
                        f"{codigo} · unit={unidad}", fuente_id)
        filas = []
        for clave_valor, valor in d["value"].items():
            if valor is None:
                continue
            posicion, coords = int(clave_valor), {}
            for dim, tamano in zip(reversed(dims), reversed(tamanos)):
                coords[dim] = indices[dim][posicion % tamano]
                posicion //= tamano
            if coords["unit"] not in s["unidades"]:
                continue
            geo = coords["geo"]
            if geo in AGREGADOS_EUROSTAT:
                nombre, nombre_en, notas = AGREGADOS_EUROSTAT[geo]
                c.territorio(geo, nombre, nombre_en, tipo="agregado", notas=notas)
                tid = geo
            else:
                tid = EUROSTAT_GEO[geo]
                c.territorio(tid, tid, alias=[geo])
            periodo = coords["time"].replace("-Q", "-T")
            filas.append((f'eurostat:{codigo}:{coords["unit"]}', tid, periodo, int(periodo[:4]), float(valor),
                          d.get("status", {}).get(clave_valor), f"valor {clave_valor}"))
        c.observaciones(filas)


def cargar_fred(c, config):
    for s in config["fred"]["series"]:
        codigo = s["codigo"]
        fuente_id = f"fred_{codigo}"
        c.fuente(fuente_id)
        c.indicador(f"fred:{codigo}", s["nombre"], s["unidad"], s["medida"], s["anio_base"], s["frecuencia"],
                    f'{s["nombre"]}. Ficha: https://fred.stlouisfed.org/series/{codigo}', codigo, fuente_id)
        c.territorio("USA", "Estados Unidos", "United States")
        filas = []
        with (SERIES / "fred" / f"{codigo}.csv").open(encoding="utf-8") as archivo:
            lector = csv.reader(archivo)
            next(lector)
            for numero, (fecha, valor) in enumerate(lector, 2):
                if valor.strip() in ("", "."):
                    continue
                filas.append((f"fred:{codigo}", "USA", periodo_fred(fecha, s["frecuencia"]), int(fecha[:4]),
                              float(valor), None, f"fila {numero}"))
        c.observaciones(filas)


def cargar_maddison(c, config):
    s = next(x for x in config["directas"]["series"] if x["codigo"] == "maddison_2023")
    fuente_id = "directas_maddison_2023"
    c.fuente(fuente_id)
    nota = "Maddison Project Database 2023 (Bolt y van Zanden, 2024)."
    c.indicador("maddison:gdppc", "PIB real por habitante (Maddison)", "USD internacionales de 2011 por habitante",
                "nivel", "2011", "anual", f"{nota} PIB por habitante en paridad de poder adquisitivo de 2011.",
                "Full data · gdppc", fuente_id)
    c.indicador("maddison:pop", "Población (Maddison)", "Miles de habitantes", "nivel", None, "anual",
                f"{nota} Población a mitad de año.", "Full data · pop", fuente_id)
    libro = load_workbook(SERIES / "directas" / "maddison_2023.xlsx", read_only=True, data_only=True)
    filas = libro["Full data"].iter_rows(values_only=True)
    cabecera = next(filas)
    posicion = {nombre: i for i, nombre in enumerate(cabecera)}
    lote = []
    for numero, fila in enumerate(filas, 2):
        tid, pais, region, anio = (fila[posicion[k]] for k in ("countrycode", "country", "region", "year"))
        if not tid or anio is None:
            continue
        if tid not in c.territorios:
            c.territorio(tid, pais, pais, tipo="historico", region=region,
                         notas="Territorio solo presente en Maddison (puede ser una entidad histórica).")
        else:
            c.territorios[tid]["alias"].add(clave(pais))
        for variable in ("gdppc", "pop"):
            valor = fila[posicion[variable]]
            if valor is not None:
                lote.append((f"maddison:{variable}", tid, str(int(anio)), int(anio), float(valor), None,
                             f"hoja Full data, fila {numero}"))
    libro.close()
    c.observaciones(lote)


def cargar_jst(c, config):
    """Jordà-Schularick-Taylor: solo las variables declaradas en fuentes/series.json."""
    s = next(x for x in config["directas"]["series"] if x["codigo"] == "jst_macrohistory_r6")
    fuente_id = "directas_jst_macrohistory_r6"
    c.fuente(fuente_id)
    nota = "Jordà-Schularick-Taylor Macrohistory Database, R6."
    for variable, v in s["variables"].items():
        c.indicador(f"jst:{variable}", v["nombre"], v["unidad"], v["medida"], v["anio_base"], "anual",
                    f'{nota} {v["definicion"]}', f"Sheet1 · {variable}", fuente_id)
    libro = load_workbook(SERIES / "directas" / "jst_macrohistory_r6.xlsx", read_only=True, data_only=True)
    filas = libro["Sheet1"].iter_rows(values_only=True)
    posicion = {nombre: i for i, nombre in enumerate(next(filas))}
    lote = []
    for numero, fila in enumerate(filas, 2):
        tid, pais, anio = (fila[posicion[k]] for k in ("iso", "country", "year"))
        if not tid or anio is None:
            continue
        if tid not in c.territorios:  # los 18 países de JST ya vienen del catálogo del Banco Mundial
            c.territorio(tid, pais, pais)
        for variable, v in s["variables"].items():
            valor = fila[posicion[variable]]
            if valor is None:
                continue
            ubicacion = f"hoja Sheet1, fila {numero}, columna {variable}"
            if v.get("dividir_por"):
                # exportaciones, cuenta corriente, crédito… vienen en moneda local: se expresan sobre el PIB
                base = fila[posicion[v["dividir_por"]]]
                if not base:
                    continue
                valor = float(valor) / float(base)
                ubicacion += f" ÷ columna {v['dividir_por']}"
            lote.append((f"jst:{variable}", tid, str(int(anio)), int(anio), float(valor) * v["factor"], None, ubicacion))
    libro.close()
    c.observaciones(lote)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", action="store_true", help="Exporta también data/processed/observaciones.csv")
    args = parser.parse_args()

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    BASE.parent.mkdir(parents=True, exist_ok=True)
    temporal = BASE.with_suffix(".tmp")
    temporal.unlink(missing_ok=True)
    db = sqlite3.connect(temporal)
    db.executescript(ESQUEMA)
    c = Cargador(db, leer_inventario())

    cargar_territorios_bm(c)
    for nombre, funcion in (("Banco Mundial", cargar_banco_mundial), ("Eurostat", cargar_eurostat),
                            ("FRED", cargar_fred), ("Maddison", cargar_maddison), ("JST", cargar_jst)):
        antes = c.n_obs
        funcion(c, config)
        print(f"✓ {nombre:14s} {c.n_obs - antes:>8,} observaciones")
    c.guardar_territorios()
    db.commit()

    resumen = db.execute("SELECT (SELECT COUNT(*) FROM indicadores), (SELECT COUNT(*) FROM territorios), "
                         "(SELECT COUNT(*) FROM territorio_alias), MIN(anio), MAX(anio) FROM observaciones").fetchone()
    print(f"\n{c.n_obs:,} observaciones · {resumen[0]} indicadores · {resumen[1]} territorios · "
          f"{resumen[2]} alias · años {resumen[3]}–{resumen[4]}")

    if args.csv:
        salida = BASE.parent / "observaciones.csv"
        consulta = """SELECT o.indicador_id, i.nombre, o.territorio_id, t.nombre, o.periodo, o.valor, i.unidad,
                             i.anio_base, o.estado, f.institucion, f.url, f.fecha_descarga, o.ubicacion
                      FROM observaciones o JOIN indicadores i USING (indicador_id)
                      JOIN territorios t USING (territorio_id) JOIN fuentes f ON f.fuente_id = i.fuente_id
                      ORDER BY o.indicador_id, o.territorio_id, o.periodo"""
        with salida.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo)
            escritor.writerow(["indicador_id", "indicador", "territorio_id", "territorio", "periodo", "valor",
                               "unidad", "anio_base", "estado", "fuente", "url", "fecha_descarga", "ubicacion"])
            escritor.writerows(db.execute(consulta))
        print(f"Exportado {salida.relative_to(RAIZ)}")

    db.close()
    temporal.replace(BASE)
    print(f"Base de datos: {BASE.relative_to(RAIZ)} ({BASE.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
