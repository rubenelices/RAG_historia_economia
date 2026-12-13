"""Calibra el umbral de evidencia con preguntas etiquetadas.

Para cada pregunta de eval/preguntas/calibracion.json guarda la puntuación del
mejor fragmento y cuántos documentos distintos hay en los resultados con y sin
diversidad. Después prueba umbrales entre 0,20 y 0,70 y cuenta:
    - dentro abstenidas: preguntas con respuesta en el corpus que se rechazarían (error grave),
    - fuera detectadas: preguntas ajenas al tema que se rechazarían (acierto),
    - cercanas detectadas: preguntas de economía sin evidencia que se rechazarían.

Escribe el detalle en eval/resultados/calibracion_umbral.csv.

Uso:
    python eval/calibrar_umbral.py
"""

import csv
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.recuperacion import Recuperador  # noqa: E402

GRUPOS = ("dentro", "fuera", "cercana")


def main():
    preguntas = json.loads((RAIZ / "eval" / "preguntas" / "calibracion.json").read_text(encoding="utf-8"))
    recuperador = Recuperador()
    p = recuperador.parametros
    filas = []
    for grupo in GRUPOS:
        for pregunta in preguntas[grupo]:
            candidatos = recuperador.buscador.buscar(pregunta, p["k"])
            diversos = recuperador.recuperar(pregunta).fragmentos
            filas.append({
                "grupo": grupo,
                "pregunta": pregunta,
                "mejor_puntuacion": round(candidatos[0]["puntuacion"], 4),
                "mejor_documento": candidatos[0]["titulo"],
                "docs_sin_diversidad": len({c["documento_id"] for c in candidatos}),
                "docs_con_diversidad": len({c["documento_id"] for c in diversos}),
            })

    salida = RAIZ / "eval" / "resultados" / "calibracion_umbral.csv"
    salida.parent.mkdir(exist_ok=True)
    with salida.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)

    puntuaciones = {g: np.array([f["mejor_puntuacion"] for f in filas if f["grupo"] == g]) for g in GRUPOS}
    print("Puntuación del mejor fragmento")
    for g in GRUPOS:
        s = puntuaciones[g]
        print(f"  {g:8} n={len(s):2}  mín {s.min():.2f}  mediana {np.median(s):.2f}  máx {s.max():.2f}")

    print("\nDocumentos distintos entre los 5 resultados (media)")
    for g in GRUPOS:
        sin = np.mean([f["docs_sin_diversidad"] for f in filas if f["grupo"] == g])
        con = np.mean([f["docs_con_diversidad"] for f in filas if f["grupo"] == g])
        print(f"  {g:8} sin diversidad {sin:.1f}  →  con diversidad {con:.1f}")

    # La escala depende del modelo de embeddings: lo que importa es el hueco entre grupos.
    hueco = puntuaciones["dentro"].min() - np.sort(puntuaciones["fuera"])[-2]
    print(f"\nHueco entre la peor pregunta «dentro» y la segunda mejor «fuera»: {hueco:+.3f} "
          "(positivo = se pueden separar con un umbral, dejando fuera solo la más difícil)")

    print(f"\n{'umbral':>7} {'dentro abstenidas':>18} {'fuera detectadas':>17} {'cercanas detectadas':>20}")
    for umbral in np.arange(0.20, 0.701, 0.025):
        d, fu, c = ((puntuaciones[g] < umbral).sum() for g in GRUPOS)
        marca = "  ← configurado" if abs(umbral - p["umbral_evidencia"]) < 1e-9 else ""
        print(f"{umbral:7.2f} {d:>11}/{len(puntuaciones['dentro'])} {fu:>13}/{len(puntuaciones['fuera'])}"
              f" {c:>16}/{len(puntuaciones['cercana'])}{marca}")
    print(f"\nDetalle en {salida.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
