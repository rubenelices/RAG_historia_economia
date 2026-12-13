"""Mide la cobertura del corpus con una lista de preguntas, sin LLM.

Para cada pregunta mira solo la fase de recuperación (orquestador.planificar):
qué tipo de respuesta se planifica, la mejor similitud, cuántos documentos
distintos aportan fragmentos y qué parte de ellos son de Wikipedia.
Sirve para comparar el corpus antes y después de añadir fuentes.

    python eval/cobertura.py                                  # preguntas aleatorias
    python eval/cobertura.py --preguntas eval/preguntas/evaluacion.json --etiqueta antes
"""

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from memoria_economica.orquestador import Orquestador  # noqa: E402

SALIDA = RAIZ / "eval" / "resultados" / "cobertura"


def medir(plan):
    """Resumen de la recuperación de un plan."""
    docs = plan.documentos
    fragmentos = docs.fragmentos if docs else []
    wiki = sum(f.get("tipo") == "enciclopedico" for f in fragmentos)
    return {
        "tipo": plan.tipo,
        "mejor_similitud": round(docs.mejor_puntuacion, 3) if docs else 0.0,
        "documentos_distintos": len({f["documento_id"] for f in fragmentos}),
        "fragmentos": len(fragmentos),
        "parte_wikipedia": round(wiki / len(fragmentos), 2) if fragmentos else None,
        "fuentes": " | ".join(dict.fromkeys(f.get("titulo", f["documento_id"]) for f in fragmentos))[:300],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preguntas", default=str(RAIZ / "eval" / "preguntas" / "aleatorias.json"))
    parser.add_argument("--etiqueta", default="actual", help="nombre de la medición (antes, despues…)")
    args = parser.parse_args()

    preguntas = json.loads(Path(args.preguntas).read_text(encoding="utf-8"))["preguntas"]
    orquestador = Orquestador()
    filas = []
    for p in preguntas:
        fila = {"id": p["id"], "pregunta": p["pregunta"], "esperado": p.get("tipo_probable") or p.get("tipo", "")}
        fila.update(medir(orquestador.planificar(p["pregunta"])))
        filas.append(fila)
        print(f'{fila["id"]:4} {fila["tipo"]:13} sim={fila["mejor_similitud"]:.3f} '
              f'docs={fila["documentos_distintos"]} wiki={fila["parte_wikipedia"]}')

    SALIDA.mkdir(parents=True, exist_ok=True)
    nombre = f'{Path(args.preguntas).stem}_{args.etiqueta}'
    with open(SALIDA / f"{nombre}.csv", "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)

    con_evidencia = [f for f in filas if f["tipo"] != "sin_evidencia"]
    wikis = [f["parte_wikipedia"] for f in con_evidencia if f["parte_wikipedia"] is not None]
    resumen = {
        "preguntas": len(filas),
        "con_evidencia": len(con_evidencia),
        "sin_evidencia": len(filas) - len(con_evidencia),
        "similitud_mediana": round(statistics.median(f["mejor_similitud"] for f in filas), 3),
        "documentos_distintos_medio": round(statistics.mean(f["documentos_distintos"] for f in con_evidencia), 2)
        if con_evidencia else 0,
        "parte_wikipedia_media": round(statistics.mean(wikis), 2) if wikis else None,
    }
    (SALIDA / f"{nombre}_resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
