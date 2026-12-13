"""Mide si las fichas llevan cada pregunta cuantitativa al indicador correcto.

Para cada pregunta de eval/preguntas/indicadores.json comprueba si hay un
indicador correcto en la primera posición (acierto@1) o entre los tres
primeros (acierto@3), y lista los fallos. Escribe el detalle en
eval/resultados/evaluacion_fichas.csv.

Uso:
    python eval/evaluar_fichas.py
"""

import csv
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.fichas import BuscadorIndicadores  # noqa: E402


def main():
    datos = json.loads((RAIZ / "eval" / "preguntas" / "indicadores.json").read_text(encoding="utf-8"))
    buscador = BuscadorIndicadores()
    filas = []
    for p in datos["preguntas"]:
        resultados = buscador.buscar(p["pregunta"], 3)
        ids = [r["indicador_id"] for r in resultados]
        filas.append({
            "pregunta": p["pregunta"],
            "acierto_1": ids[0] in p["correctos"],
            "acierto_3": any(i in p["correctos"] for i in ids),
            "top1": ids[0], "puntuacion_top1": round(resultados[0]["puntuacion"], 3),
            "top2": ids[1], "top3": ids[2],
            "correctos": " | ".join(p["correctos"]),
        })

    salida = RAIZ / "eval" / "resultados" / "evaluacion_fichas.csv"
    salida.parent.mkdir(exist_ok=True)
    with salida.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)

    n = len(filas)
    a1 = sum(f["acierto_1"] for f in filas)
    a3 = sum(f["acierto_3"] for f in filas)
    print(f"{n} preguntas · acierto@1 {a1}/{n} ({a1 / n:.0%}) · acierto@3 {a3}/{n} ({a3 / n:.0%})\n")
    for f in filas:
        if not f["acierto_1"]:
            marca = "en top-3" if f["acierto_3"] else "FALLO"
            print(f"[{marca}] {f['pregunta']}\n    → {f['top1']} ({f['puntuacion_top1']}), {f['top2']}, {f['top3']}")
    print(f"\nDetalle en {salida.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
