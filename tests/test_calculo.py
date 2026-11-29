import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.calculo import a_texto, calcular, crecimiento_acumulado  # noqa: E402


def base(indicadores, observaciones):
    """Base en memoria con el mismo esquema que economia.db (solo las columnas que se usan)."""
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE fuentes (fuente_id, titulo, url, fecha_descarga, ruta);
        CREATE TABLE indicadores (indicador_id, nombre, unidad, medida, anio_base, frecuencia, fuente_id);
        CREATE TABLE territorios (territorio_id, nombre);
        CREATE TABLE observaciones (indicador_id, territorio_id, periodo, anio, valor, estado, ubicacion);
        INSERT INTO fuentes VALUES ('f', 'Fuente de prueba', 'https://ejemplo', '2026-11-25', 'data/raw/x.json');
        INSERT INTO territorios VALUES ('ESP', 'España'), ('EA20', 'Zona euro');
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
