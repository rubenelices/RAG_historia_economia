import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.fichas import FICHAS, resumen_territorios, texto_ficha, texto_indexado  # noqa: E402

FICHA = {
    "indicador_id": "eurostat:une_rt_a:PC_ACT", "nombre": "Tasa de desempleo",
    "sinonimos": ["paro", "desempleo"], "unidad": "% de la población activa",
    "medida": "ratio", "anio_base": None, "frecuencia": "anual", "desde": 2003, "hasta": 2025,
    "n_territorios": 2, "institucion": "Eurostat", "fuente": "Tasa de desempleo anual",
    "territorios": [{"id": "ESP", "nombre": "España", "desde": 2009, "hasta": 2025},
                    {"id": "FRA", "nombre": "Francia", "desde": 2003, "hasta": 2025}],
}


def test_resumen_territorios():
    assert resumen_territorios(None, 258) == "258 países y agregados"
    assert resumen_territorios([{"nombre": "Estados Unidos"}], 1) == "Estados Unidos"
    cinco = [{"nombre": n} for n in ["España", "Alemania", "Francia", "Italia", "Grecia"]]
    assert resumen_territorios(cinco, 5) == "España, Alemania, Francia y 2 más"


def test_texto_indexado_lleva_sinonimos_y_no_anios():
    texto = texto_indexado(FICHA)
    assert texto.startswith("Tasa de desempleo. También: paro, desempleo.")
    assert "2003" not in texto   # los años no ayudan al embedding; van por SQL


def test_ficha_marca_territorios_que_empiezan_mas_tarde():
    texto = texto_ficha(FICHA)
    assert "España (desde 2009)" in texto
    assert "Francia," in texto or "Francia." in texto
    assert "Francia (desde" not in texto


def test_fichas_generadas_tienen_sinonimos_y_caben_en_el_modelo():
    fichas = json.loads(FICHAS.read_text(encoding="utf-8"))
    con = sqlite3.connect(FICHAS.parent / "economia.db")
    assert len(fichas) == con.execute("SELECT COUNT(*) FROM indicadores").fetchone()[0]   # una por indicador
    assert all(f["sinonimos"] for f in fichas)
    assert all(len(f["texto_indexado"].split()) < 60 for f in fichas)   # muy por debajo de 128 tokens
