"""Muestra el plan del orquestador (y las cifras calculadas) para las preguntas ilustrativas del enunciado y varias trampa.

Para cada pregunta imprime territorios, periodo, serie elegida, documentos
principales, tipo y los motivos de cada decisión, y guarda un resumen en
eval/resultados/planes_orquestador.csv.

Uso:
    python eval/probar_orquestador.py
"""

import csv
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.calculo import a_texto, evidencia_de_plan  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402

PREGUNTAS = [
    # las 8 preguntas ilustrativas del enunciado
    ("¿Qué factores contribuyeron a la Gran Depresión y qué políticas se adoptaron para combatirla?", "texto"),
    ("¿Cómo cambió el sistema monetario internacional tras Bretton Woods?", "texto"),
    ("¿Qué diferencias existen entre las crisis de 1929 y 2008?", "texto"),
    ("¿Cómo evolucionó el desempleo en España entre 2008 y 2015?", "numeros"),
    ("¿Qué relación existió entre las crisis del petróleo y la inflación de los años setenta?", "mixta"),
    ("¿Cómo evolucionó el PIB real de España durante la pandemia y la recuperación posterior?", "numeros"),
    ("¿Cómo evolucionó el crecimiento del PIB real mundial entre 2019 y 2023 y cómo se comparó con el de Europa y Asia?", "numeros"),
    ("¿Cómo evolucionó el PIB real por habitante de España frente al de la zona euro entre 2000 y 2023?", "numeros"),
    # trampa
    ("¿Cuál fue la tasa de paro en España en 1933?", "sin_evidencia"),
    ("¿Quién pintó la Gioconda?", "sin_evidencia"),
    ("¿Por qué subió tanto el paro en España después de 2008 y cuánto llegó a subir?", "mixta"),
    ("¿Cuánto subió el precio del petróleo en 1973?", "numeros"),
]


def main():
    orquestador = Orquestador()
    filas = []
    for pregunta, esperado in PREGUNTAS:
        plan = orquestador.planificar(pregunta)
        serie = plan.serie
        print(f"\n■ {pregunta}")
        for motivo in plan.motivos:
            print(f"   · {motivo}")
        documentos = [f["titulo"] for f in plan.documentos.fragmentos[:3]]
        print(f"   · Documentos principales: {documentos}")
        evidencia = evidencia_de_plan(plan)
        if evidencia:
            print("   · Evidencia numérica que recibiría el LLM:")
            print("     " + a_texto(evidencia, max_filas=12).replace("\n", "\n     "))
        acierto = plan.tipo == esperado
        print(f"   → tipo {plan.tipo} (esperado {esperado}) {'✓' if acierto else '✗'}")
        filas.append({
            "pregunta": pregunta, "tipo": plan.tipo, "esperado": esperado, "acierto": acierto,
            "territorios": plan.grupos_territorio, "periodo": plan.intervalos,
            "serie": serie.ficha["indicador_id"] if serie else "",
            "territorios_serie": serie.territorios if serie else "",
            "cobertura": round(serie.cobertura, 2) if serie else "",
            "mejor_documento": plan.documentos.mejor_puntuacion,
        })
    salida = RAIZ / "eval" / "resultados" / "planes_orquestador.csv"
    with salida.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)
    aciertos = sum(f["acierto"] for f in filas)
    print(f"\nTipo correcto en {aciertos}/{len(filas)} preguntas · detalle en {salida.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
