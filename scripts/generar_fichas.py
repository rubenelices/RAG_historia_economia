"""Genera una ficha de texto por indicador a partir de economia.db.

Todo sale de la base de datos (nombre, unidad, medida, año base, frecuencia,
años y territorios con datos, fuente) salvo los sinónimos, que están en
config/sinonimos_indicadores.json. Resultado:

    data/processed/fichas_indicadores.json

Hay que repetirlo si cambian las series o los sinónimos.

Uso:
    python scripts/generar_fichas.py
"""

import json
import sqlite3
import sys

from inventario import RAIZ

sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.fichas import FICHAS, texto_ficha, texto_indexado  # noqa: E402

SERIES = RAIZ / "data" / "processed" / "economia.db"
# orden en que se nombran los territorios cuando son pocos
PRIORIDAD = ["ESP", "EA20", "EU27_2020", "USA", "DEU", "FRA", "ITA", "PRT", "GRC", "IRL"]
MAX_TERRITORIOS_LISTADOS = 12


def main():
    sinonimos = json.loads((RAIZ / "config" / "sinonimos_indicadores.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(SERIES)
    con.row_factory = sqlite3.Row
    fichas = []
    indicadores = con.execute(
        """SELECT i.*, f.institucion, f.titulo AS fuente, f.url,
                  MIN(o.anio) AS desde, MAX(o.anio) AS hasta, COUNT(DISTINCT o.territorio_id) AS n_territorios
           FROM indicadores i JOIN fuentes f USING (fuente_id) JOIN observaciones o USING (indicador_id)
           GROUP BY i.indicador_id ORDER BY i.indicador_id"""
    ).fetchall()
    for i in indicadores:
        territorios = None
        if i["n_territorios"] <= MAX_TERRITORIOS_LISTADOS:
            filas = con.execute(
                """SELECT o.territorio_id AS id, t.nombre, MIN(o.anio) AS desde, MAX(o.anio) AS hasta
                   FROM observaciones o JOIN territorios t USING (territorio_id)
                   WHERE o.indicador_id = ? GROUP BY o.territorio_id""", (i["indicador_id"],)
            ).fetchall()
            orden = {t: n for n, t in enumerate(PRIORIDAD)}
            territorios = [dict(t) for t in sorted(filas, key=lambda t: (orden.get(t["id"], 99), t["nombre"]))]
        ficha = {
            "indicador_id": i["indicador_id"],
            "nombre": i["nombre"],
            "sinonimos": sinonimos.get(i["indicador_id"], []),
            "unidad": i["unidad"],
            "medida": i["medida"],
            "anio_base": i["anio_base"],
            "frecuencia": i["frecuencia"],
            "desde": i["desde"],
            "hasta": i["hasta"],
            "n_territorios": i["n_territorios"],
            "territorios": territorios,
            "institucion": i["institucion"],
            "fuente": i["fuente"],
            "url": i["url"],
        }
        ficha["texto_indexado"] = texto_indexado(ficha)
        ficha["ficha"] = texto_ficha(ficha)
        fichas.append(ficha)

    sin_sinonimos = [f["indicador_id"] for f in fichas if not f["sinonimos"]]
    if sin_sinonimos:
        print("Aviso: indicadores sin sinónimos:", ", ".join(sin_sinonimos))
    FICHAS.write_text(json.dumps(fichas, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(fichas)} fichas → {FICHAS.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
