import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.entidades import territorios  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402

ALIAS = {"espana": ["ESP"], "es": ["ESP"], "al": ["ALB"], "ue": ["EU27_2020", "EUU"],
         "zona euro": ["EA20", "EMU"], "estados unidos": ["USA"], "ee uu": ["USA"]}


# ── territorios ────────────────────────────────────────────────────────────
def test_alias_cortos_solo_en_mayusculas():
    assert territorios("¿Qué es la estanflación? Al principio…", ALIAS) == []
    assert territorios("Deuda de la UE en 2012", ALIAS) == [["EU27_2020", "EUU"]]


def test_varios_territorios_en_orden_y_sin_repetir():
    q = "PIB de España frente a la zona euro y otra vez España"
    assert territorios(q, ALIAS) == [["ESP"], ["EA20", "EMU"]]


def test_gentilicios_y_regiones():
    assert territorios("la economía alemana", ALIAS) == [["DEU"]]
    assert territorios("crecimiento en Europa y Asia", ALIAS) == [["EU27_2020", "EUU"], ["EAS"], ["SAS"]]
    assert territorios("el PIB de EE. UU.", ALIAS) == [["USA"]]


def test_nombres_comunes_de_pais_llevan_al_codigo_de_la_base(tmp_path):
    """«Corea del Sur» no está en la base (allí es «Corea, República de»): antes caía en el mundo."""
    from memoria_economica.entidades import NOMBRES_COMUNES, cargar_alias
    ruta = tmp_path / "series.db"
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE territorios (territorio_id TEXT)")
    con.execute("CREATE TABLE territorio_alias (alias TEXT, territorio_id TEXT)")
    con.executemany("INSERT INTO territorios VALUES (?)", [(t,) for t in set(NOMBRES_COMUNES.values())])
    con.execute("INSERT INTO territorio_alias VALUES ('corea republica de', 'KOR')")
    con.commit()
    con.close()
    alias = cargar_alias(ruta)
    casos = {"Corea del Sur": "KOR", "Corea del Norte": "PRK", "Rusia": "RUS", "Irán": "IRN",
             "Egipto": "EGY", "Siria": "SYR", "Hong Kong": "HKG", "Vietnam": "VNM", "Laos": "LAO",
             "Eslovaquia": "SVK", "Chequia": "CZE", "Macedonia": "MKD", "Micronesia": "FSM",
             "Holanda": "NLD", "Nueva Zelanda": "NZL", "Zimbabue": "ZWE", "Costa de Marfil": "CIV",
             "Arabia Saudí": "SAU", "URSS": "SUN", "Unión Soviética": "SUN", "Taiwán": "TWN", "Corea": "KOR"}
    for nombre, codigo in casos.items():
        assert territorios(f"¿Cuál fue el PIB de {nombre} en 1998?", alias) == [[codigo]], nombre
    assert territorios("la crisis rusa de 1998", alias) == [["RUS"]]


# ── orquestador sin modelo: se construye a mano con una base en memoria ────
def ficha(id_, puntuacion, sinonimos, territorios=None, n=258):
    return {"indicador_id": id_, "puntuacion": puntuacion, "sinonimos": sinonimos,
            "territorios": territorios, "n_territorios": n}


class Fichas:
    def __init__(self, fichas):
        self.fichas = fichas


def orquestador(datos, fichas=()):
    o = Orquestador.__new__(Orquestador)
    o.parametros = {"umbral_ficha": 0.5, "margen_ficha": 0.08}
    o.indicadores = Fichas(list(fichas))
    o.con = sqlite3.connect(":memory:")
    o.con.execute("CREATE TABLE observaciones (indicador_id, territorio_id, anio)")
    o.con.executemany("INSERT INTO observaciones VALUES (?,?,?)", datos)
    return o


PARO = ["paro", "desempleo"]
PARO_EUROSTAT = ficha("eurostat:paro", 0.62, PARO, n=8)
PARO_BM = ficha("wb:paro", 0.45, PARO)
PIB = ficha("eurostat:pib", 0.52, ["crecimiento"], n=9)


def test_relevantes_incluye_hermanos_y_no_salta_de_concepto():
    o = orquestador([], fichas=[PARO_EUROSTAT, PARO_BM, PIB])
    elegidos = o.relevantes([PARO_EUROSTAT, PIB, PARO_BM])
    ids = [c["indicador_id"] for c in elegidos]
    assert ids == ["eurostat:paro", "wb:paro"]          # el PIB queda fuera por el margen
    assert elegidos[1]["puntuacion"] == 0.62             # el hermano hereda la puntuación


def test_relevantes_vacio_si_el_mejor_no_pasa_el_umbral():
    o = orquestador([])
    assert o.relevantes([ficha("x", 0.49, ["a"])]) == []


def test_resolver_elige_la_alternativa_con_mas_anios():
    datos = [("pib", "EA20", a) for a in range(2000, 2024)] + [("pib", "EMU", a) for a in range(2010, 2024)]
    datos += [("pib", "ESP", a) for a in range(2000, 2024)]
    o = orquestador(datos)
    serie = o.resolver(ficha("pib", 0.8, []), [["ESP"], ["EMU", "EA20"]], [(2000, 2023)])
    assert serie.territorios == ["ESP", "EA20"]
    assert serie.cobertura == 1


def test_resolver_sin_datos_devuelve_none_y_cobertura_parcial():
    datos = [("paro", "ESP", a) for a in range(2009, 2016)]
    o = orquestador(datos)
    assert o.resolver(ficha("paro", 0.6, []), [["ESP"]], [(1933, 1933)]) is None
    parcial = o.resolver(ficha("paro", 0.6, []), [["ESP"]], [(2008, 2015)])
    assert parcial.cobertura == 7 / 8


def test_resolver_sin_pais_usa_el_unico_territorio_o_el_mundo():
    o = orquestador([("wti", "USA", 1973), ("ipc", "WLD", 1975)])
    wti = ficha("wti", 0.6, [], territorios=[{"id": "USA"}], n=1)
    assert o.resolver(wti, [], [(1973, 1973)]).territorios == ["USA"]
    assert o.resolver(ficha("ipc", 0.6, []), [], [(1970, 1979)]).territorios == ["WLD"]


# ── decisión del tipo de respuesta ─────────────────────────────────────────
class RecuperadorFalso:
    def __init__(self, puntuacion):
        self.puntuacion = puntuacion

    def recuperar(self, pregunta):
        from memoria_economica.recuperacion import Recuperacion
        return Recuperacion(pregunta, fragmentos=[], mejor_puntuacion=self.puntuacion, umbral=0.5)


class BuscadorFichasFalso(Fichas):
    def buscar(self, pregunta, k):
        return self.fichas


def planificador(puntuacion_documentos, datos=()):
    o = orquestador(list(datos), fichas=[ficha("deuda", 0.7, ["deuda"])])
    o.indicadores = BuscadorFichasFalso(o.indicadores.fichas)
    o.parametros.update({"candidatos_ficha": 8, "umbral_evidencia": 0.5})
    o.recuperador = RecuperadorFalso(puntuacion_documentos)
    o.alias = {}
    return o


def test_periodo_sin_serie_pero_pregunta_explicativa_responde_con_documentos():
    plan = planificador(0.9).planificar("¿Cómo se gestionó la crisis de la deuda en los años ochenta?")
    assert plan.tipo == "texto"


def test_pide_cifras_que_no_hay_se_abstiene():
    plan = planificador(0.9).planificar("¿Cuál fue la deuda en 1937?")
    assert plan.tipo == "sin_evidencia"


def test_preguntas_sobre_el_futuro_se_abstienen():
    plan = planificador(0.9, [("deuda", "WLD", a) for a in range(2000, 2026)]).planificar("¿Qué deuda habrá en 2030?")
    assert plan.tipo == "sin_evidencia"
    assert any("futuro" in m for m in plan.motivos)


def test_nombre_corto_desde_el_oficial(tmp_path):
    """«República Federal de Somalia» y «Yemen, Rep. del» se reconocen por su nombre corriente."""
    from memoria_economica.entidades import cargar_alias
    ruta = tmp_path / "series.db"
    con = sqlite3.connect(ruta)
    con.execute("CREATE TABLE territorios (territorio_id TEXT, nombre TEXT)")
    con.execute("CREATE TABLE territorio_alias (alias TEXT, territorio_id TEXT)")
    con.executemany("INSERT INTO territorios VALUES (?, ?)", [
        ("SOM", "República Federal de Somalia"), ("YEM", "Yemen, Rep. del"),
        ("COD", "Congo, República Democrática del"), ("COG", "Congo, República del"), ("KAZ", "Kazajstán")])
    con.commit()
    con.close()
    alias = cargar_alias(ruta)
    assert territorios("¿Cuál es el PIB de Somalia?", alias) == [["SOM"]]
    assert territorios("PIB de Yemen en 2010", alias) == [["YEM"]]
    assert territorios("PIB de Kazajistán", alias) == [["KAZ"]]
    assert territorios("PIB del Congo", alias) == [["COG"]]          # el ambiguo va a la tabla a mano


def test_el_anio_del_acontecimiento_sale_de_los_documentos():
    """Primer salto: «el año en que China entró en la OMC» es 2001 (no 1995, cuando se fundó la OMC)."""
    from types import SimpleNamespace
    fragmentos = [
        {"fragmento_id": 1, "titulo": "OMC", "puntuacion": 0.7,
         "texto": "La Organización Mundial del Comercio se fundó en 1995. Tiene 164 miembros."},
        {"fragmento_id": 2, "titulo": "Economía de China", "puntuacion": 0.66,
         "texto": "China entró en la Organización Mundial del Comercio en 2001, tras quince años de negociación."},
        {"fragmento_id": 3, "titulo": "Reforma china", "puntuacion": 0.6,
         "texto": "Con la entrada de China en la Organización Mundial del Comercio en 2001 crecieron las exportaciones."},
        {"fragmento_id": 4, "titulo": "Otra cosa", "puntuacion": 0.8, "texto": "El Plan Marshall empezó en 1948."},
    ]
    o = orquestador([])
    o.recuperador = SimpleNamespace(buscador=SimpleNamespace(buscar=lambda consulta, k: fragmentos))
    anio, apoyos = o.anio_de_acontecimiento("entró en la Organización Mundial del Comercio", ["China"])
    assert anio == 2001 and [f["fragmento_id"] for f in apoyos] == [2, 3]
    # sin ningún fragmento que nombre el acontecimiento, no se inventa un año
    assert o.anio_de_acontecimiento("Chernóbil", ["Former USSR"]) == (None, [])


def test_resolver_se_queda_con_los_paises_que_tienen_datos():
    """«Cuba y Estados Unidos en 1962»: la serie no tiene Cuba, pero da las cifras de Estados Unidos."""
    datos = [("pib", "USA", a) for a in range(1961, 1966)]
    o = orquestador(datos)
    serie = o.resolver(ficha("pib", 0.6, []), [["CUB"], ["USA"]], [(1961, 1965)])
    assert serie.territorios == ["USA"] and serie.faltan == [["CUB"]] and serie.cobertura == 1
    assert o.resolver(ficha("pib", 0.6, []), [["CUB"]], [(1961, 1965)]) is None


def test_el_anio_que_da_el_llm_se_comprueba_en_el_fragmento():
    """Interpretación con el LLM: el año vale solo si está escrito en el fragmento que señala."""
    from types import SimpleNamespace
    trozos = [{"fragmento_id": 1, "titulo": "Crisis de los misiles", "puntuacion": 0.8,
               "texto": "La crisis de los misiles duró del 16 al 28 de octubre de 1962."},
              {"fragmento_id": 2, "titulo": "Misiles Jupiter", "puntuacion": 0.7,
               "texto": "En 1961, Estados Unidos colocó misiles Jupiter en Turquía."}]
    o = orquestador([])
    bueno = SimpleNamespace(completar=lambda i, m: '{"desde": 1962, "hasta": 1962, "fragmento": 1}')
    assert o.anio_segun_llm("crisis de los misiles", trozos, bueno) == (1962, [trozos[0]])
    inventado = SimpleNamespace(completar=lambda i, m: '{"desde": 1963, "hasta": 1963, "fragmento": 1}')
    assert o.anio_segun_llm("crisis de los misiles", trozos, inventado) == (None, [])     # 1963 no está escrito
    largo = SimpleNamespace(completar=lambda i, m: '{"desde": 1961, "hasta": 1962, "fragmento": 2}')
    assert o.anio_segun_llm("misiles", trozos, largo)[0] == 1961 and o.fin_acontecimiento == 1962
