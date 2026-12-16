import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.calculo import a_texto, calcular, contrastar, crecimiento_acumulado  # noqa: E402


def base(indicadores, observaciones):
    """Base en memoria con el mismo esquema que economia.db (solo las columnas que se usan)."""
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE fuentes (fuente_id, titulo, url, fecha_descarga, ruta, institucion);
        CREATE TABLE indicadores (indicador_id, nombre, unidad, medida, anio_base, frecuencia, fuente_id);
        CREATE TABLE territorios (territorio_id, nombre);
        CREATE TABLE observaciones (indicador_id, territorio_id, periodo, anio, valor, estado, ubicacion);
        INSERT INTO fuentes VALUES ('f', 'Fuente de prueba', 'https://ejemplo', '2026-11-25', 'data/raw/x.json', 'Instituto · Base');
        INSERT INTO territorios VALUES ('ESP', 'España'), ('EA20', 'Zona euro'),
            ('EAS', 'Asia oriental y el Pacífico'), ('SAS', 'Asia meridional'), ('DEU', 'Alemania');
    """)
    con.executemany("INSERT INTO indicadores VALUES (?,?,?,?,?,?,'f')", indicadores)
    con.executemany("INSERT INTO observaciones VALUES (?,?,?,?,?,?,?)", observaciones)
    return con


def obs(ind, terr, datos, estado=None):
    return [(ind, terr, str(a), a, v, estado, f"registro {a}") for a, v in datos.items()]


def test_ratio_varia_en_puntos_y_detecta_el_pico():
    paro = {2008: 11.3, 2013: 26.1, 2015: 22.1}
    con = base([("paro", "Tasa de paro", "%", "ratio", None, "anual")], obs("paro", "ESP", paro))
    r = calcular("paro", ["ESP"], [(2008, 2015)], con).resumenes[0]
    assert r.variacion["variacion_pp"] == pytest.approx(10.8)
    assert r.variacion["hasta_maximo"] == ("2013", pytest.approx(14.8))
    assert "variacion_pct" not in r.variacion          # un % no se compara en %
    assert r.anios_sin_dato == [2009, 2010, 2011, 2012, 2014]


def test_tasas_se_encadenan_y_no_se_suman():
    pib = {2020: -10.9, 2021: 6.7, 2022: 6.4, 2023: 2.4}
    con = base([("pib", "Crecimiento", "%", "tasa", None, "anual")], obs("pib", "ESP", pib))
    e = calcular("pib", ["ESP"], [(2020, 2023)], con)
    v = e.resumenes[0].variacion
    assert v["acumulado_pct"] == pytest.approx(crecimiento_acumulado(pib.values()))
    assert v["acumulado_pct"] != pytest.approx(sum(pib.values()))
    assert any("no se suman" in n for n in e.notas)


def test_niveles_comparan_en_porcentaje_del_otro_territorio():
    con = base([("pc", "PIB por habitante", "euros", "nivel", "2020", "anual")],
               obs("pc", "ESP", {2000: 22930, 2023: 27130}) + obs("pc", "EA20", {2000: 29970, 2023: 36910}))
    e = calcular("pc", ["ESP", "EA20"], [(2000, 2023)], con)
    assert e.resumenes[0].variacion["variacion_pct"] == pytest.approx(18.32, abs=0.01)
    assert e.comparaciones == ["En 2023, España = 73,5 % del valor de Zona euro"]
    texto = a_texto(e)
    assert "año base: 2020" in texto and "Fuente de prueba" in texto


def test_mensual_largo_se_resume_por_anio_y_avisa():
    datos = [("wti", "ESP", f"{a}-{m:02d}", a, 3.0 if a == 1972 else 10.0, None, f"fila {a}{m}")
             for a in (1972, 1973, 1974) for m in range(1, 13)]
    con = base([("wti", "Petróleo", "USD", "nivel", None, "mensual")], datos)
    e = calcular("wti", ["ESP"], [(1972, 1974)], con)
    r = e.resumenes[0]
    assert r.agregado_anual and [o.periodo for o in r.observaciones] == ["1972", "1973", "1974"]
    assert any("medias anuales" in n for n in e.notas)


def test_valores_provisionales_quedan_anotados():
    con = base([("paro", "Paro", "%", "ratio", None, "anual")], obs("paro", "ESP", {2024: 11.4, 2025: 10.4}, "p"))
    e = calcular("paro", ["ESP"], [(2024, 2025)], con)
    assert any("provisional" in n for n in e.notas)


# ── agregados, factor y contraste entre fuentes ────────────────────────────
CRECIMIENTO, PIB_REAL = "wb:NY.GDP.MKTP.KD.ZG", "wb:NY.GDP.MKTP.KD"


def test_asia_se_agrega_con_el_crecimiento_de_la_suma_del_pib():
    niveles = {"EAS": {2019: 100.0, 2020: 99.0, 2021: 105.0}, "SAS": {2019: 50.0, 2020: 47.0, 2021: 51.0}}
    tasas = {t: {a: (v[a] / v[a - 1] - 1) * 100 for a in (2020, 2021)} for t, v in niveles.items()}
    con = base([(CRECIMIENTO, "Crecimiento", "% anual", "tasa", None, "anual"),
                (PIB_REAL, "PIB real", "USD constantes de 2015", "nivel", None, "anual")],
               [o for t in niveles for o in obs(CRECIMIENTO, t, tasas[t]) + obs(PIB_REAL, t, niveles[t])])
    e = calcular(CRECIMIENTO, ["EAS", "SAS"], [(2020, 2021)], con)
    asia = e.resumenes[-1]
    assert asia.territorio_id == "ASIA"
    # 2020: (99 + 47) / (100 + 50) − 1 = −2,67 %: no es la media simple de −1 % y −6 %
    assert asia.observaciones[0].valor == pytest.approx((146 / 150 - 1) * 100)
    assert e.agregados[0]["componentes"] == ["EAS", "SAS"]
    assert any("incluye" in n and "Método" in n for n in e.notas)


def test_sin_metodo_de_agregacion_se_muestran_las_regiones_y_se_explica():
    con = base([("wb:SL.UEM.TOTL.ZS", "Paro", "% de la población activa", "ratio", None, "anual")],
               obs("wb:SL.UEM.TOTL.ZS", "EAS", {2020: 4.3}) + obs("wb:SL.UEM.TOTL.ZS", "SAS", {2020: 7.6}))
    e = calcular("wb:SL.UEM.TOTL.ZS", ["EAS", "SAS"], [(2020, 2020)], con)
    assert [r.territorio_id for r in e.resumenes] == ["EAS", "SAS"]
    assert any("no se agrega" in n for n in e.notas)


def test_cambios_enormes_se_expresan_como_factor():
    con = base([("ipc", "IPC", "Índice, 1990 = 100", "indice", "1990", "anual")],
               obs("ipc", "DEU", {1918: 4.7e-11, 1923: 2.388}))
    e = calcular("ipc", ["DEU"], [(1918, 1923)], con)
    assert "50.800 millones veces" in a_texto(e)


def test_el_contraste_detecta_si_dos_fuentes_discrepan_y_las_atribuye():
    con = base([("a", "Paro A", "% de la población activa", "ratio", None, "anual"),
                ("b", "Paro B", "% de la población activa", "ratio", None, "anual"),
                ("c", "Paro C", "% de la población activa", "ratio", None, "anual")],
               obs("a", "ESP", {2012: 24.8, 2013: 26.1}) + obs("b", "ESP", {2012: 24.9, 2013: 26.0})
               + obs("c", "ESP", {2012: 25.0, 2013: 27.5}))
    a, b, c = (calcular(i, ["ESP"], [(2012, 2013)], con) for i in "abc")
    assert contrastar(a, b)[0]["coinciden"]
    discrepancia = contrastar(a, c)[0]
    assert not discrepancia["coinciden"] and discrepancia["anio_mayor_diferencia"] == 2013
    assert discrepancia["diferencia"] == pytest.approx(1.4)


def test_niveles_e_indices_anuales_cortos_dan_la_variacion_de_cada_anio():
    con = base([("pib", "PIB real (índice)", "Índice, 2020 = 100", "indice", "2020", "anual")],
               obs("pib", "ESP", {2019: 112.2, 2020: 100.0, 2021: 106.7}))
    e = calcular("pib", ["ESP"], [(2019, 2021)], con)
    anuales = dict(e.resumenes[0].variacion["anuales"])
    assert anuales["2020"] == pytest.approx(-10.87, abs=0.01) and anuales["2021"] == pytest.approx(6.7)
    assert "2020: -10,9 %" in a_texto(e)


def test_la_variacion_del_primer_anio_usa_el_anio_anterior_y_lo_muestra():
    con = base([("pib", "PIB real (índice)", "Índice, 2020 = 100", "indice", "2020", "anual")],
               obs("pib", "ESP", {2019: 112.2, 2020: 100.0, 2021: 106.7, 2022: 113.5}))
    e = calcular("pib", ["ESP"], [(2020, 2022)], con)
    texto = a_texto(e)
    assert "punto de partida, 2019: 112" in texto and "2020: -10,9 %" in texto


def test_inflacion_de_un_solo_anio_sale_del_indice_del_anio_anterior():
    """«¿Inflación de Alemania en 1923?»: antes solo se daba el índice (2,39) y el LLM no podía responder."""
    con = base([("jst:cpi", "Índice de precios de consumo", "Índice, 1990 = 100", "indice", "1990", "anual")],
               obs("jst:cpi", "DEU", {1922: 2.25926931019631e-09, 1923: 2.38826614180668}))
    e = calcular("jst:cpi", ["DEU"], [(1923, 1923)], con)
    v = e.resumenes[0].variacion
    assert v["base_anual"][0] == "1922"
    assert v["anuales"][0] == ("1923", pytest.approx(105709670324.3, rel=1e-6))
    texto = a_texto(e)
    assert "1923: 105.709.670.324 %" in texto and "1.060 millones veces el del año anterior" in texto
    assert any("la inflación de cada año es la variación del índice" in n for n in e.notas)


def test_un_solo_anio_de_un_nivel_no_calcula_variacion():
    con = base([("pib", "PIB real", "USD", "nivel", "2015", "anual")], obs("pib", "ESP", {2009: 1.0, 2010: 1.1}))
    assert calcular("pib", ["ESP"], [(2010, 2010)], con).resumenes[0].variacion == {}


def test_la_urss_se_llama_en_espanol_y_avisa_de_los_datos_posteriores_a_1991():
    con = base([("mad:pc", "PIB por habitante", "USD", "nivel", None, "anual")],
               obs("mad:pc", "SUN", {1990: 10989.0, 1991: 10388.0, 1992: 8978.0}))
    con.execute("INSERT INTO territorios VALUES ('SUN', 'Former USSR')")
    e = calcular("mad:pc", ["SUN"], [(1990, 1992)], con=con, con_agregados=False)
    assert e.resumenes[0].nombre == "Antigua URSS"
    assert any("dejó de existir en 1991" in n for n in e.notas)
    solo_urss = calcular("mad:pc", ["SUN"], [(1990, 1991)], con=con, con_agregados=False)
    assert not any("dejó de existir" in n for n in solo_urss.notas)
