"""Preguntas de relacionar (varios saltos) y de comparar: cuántas responde el sistema.

Llama a la web en marcha (python app/servidor.py) para usar el mismo recorrido que el chat.
Uso: python eval/probar_relacionales.py [etiqueta]   → eval/resultados/relacionales_<etiqueta>.json
"""
import json
import sys
import time
from pathlib import Path

import requests

URL = "http://localhost:8001/api/consulta"
SALIDA = Path(__file__).parent / "resultados"

RELACIONAR = [
    "¿Cuál fue el PIB de la URSS el año de Chernóbil?",
    "¿Cuánto paro había en Estados Unidos el año de la quiebra de Lehman Brothers?",
    "¿Qué inflación tenía Japón el año del Acuerdo Plaza?",
    "¿Cuánto creció la economía de Estados Unidos el año del lanzamiento del Sputnik?",
    "¿Cuál era la tasa de paro de Alemania el año de la caída del muro de Berlín?",
    "¿Cómo estaba la deuda pública de Estados Unidos el año de los atentados del 11 de septiembre?",
    "¿Qué inflación tenía Estados Unidos cuando Nixon cerró la ventanilla del oro?",
    "¿Qué pasó con el PIB de Argentina el año del corralito?",
    "¿Cuál era el paro en España el año en que entró en la Comunidad Económica Europea?",
    "¿Cuánto creció China el año en que entró en la Organización Mundial del Comercio?",
]
COMPARAR = [
    "¿Qué tienen en común la crisis de 1929 y la de 2008?",
    "¿En qué se parecen y en qué se diferencian la crisis de 2008 y la del covid en España?",
    "Compara la inflación de los años setenta en Estados Unidos y en el Reino Unido.",
    "¿Qué diferencias hubo entre la crisis asiática de 1997 y la crisis del tequila de 1994?",
    "¿Fue peor para el paro de España la crisis de 2008 o la pandemia?",
    "¿Qué país se recuperó antes de la crisis de 2008, España o Alemania?",
    "Compara la hiperinflación alemana de 1923 con la de Zimbabue.",
    "¿Fue un error la austeridad en Europa tras 2010?",
    "¿Cómo afectó la reunificación alemana a la inflación y al crecimiento de Alemania?",
    "¿Qué relación hubo entre la crisis del petróleo de 1973 y la inflación en España?",
]

# Ninguna fuente lo responde tal cual: hay que juntar el acontecimiento, los textos cercanos y las cifras
INDIRECTAS = [
    "¿Cuál fue el impacto económico de la crisis de los misiles entre Cuba y Estados Unidos?",
    "¿Cómo afectó el accidente de Chernóbil a la economía soviética?",
    "¿Qué efecto tuvieron los atentados del 11 de septiembre en la economía de Estados Unidos?",
    "¿Cómo afectó la caída del muro de Berlín a la economía de Alemania?",
    "¿Qué impacto tuvo la guerra de Corea en la economía de Japón?",
    "¿Cómo afectó el Brexit a la economía del Reino Unido?",
    "¿Qué consecuencias económicas tuvo la revolución cubana para Cuba?",
    "¿Cómo afectó la guerra de Vietnam a la inflación de Estados Unidos?",
    "¿Qué impacto económico tuvo la entrada de España en el euro?",
    "¿Cómo afectó la crisis del tequila a la economía de México?",
]


def main(etiqueta="actual"):
    filas = []
    grupos = (("relacionar", RELACIONAR), ("comparar", COMPARAR), ("indirectas", INDIRECTAS))
    if etiqueta.startswith("indirectas"):
        grupos = grupos[2:]
    for grupo, preguntas in grupos:
        for p in preguntas:
            t = time.time()
            d = requests.post(URL, json={"pregunta": p}, timeout=180).json()
            r = d["respuesta"]
            filas.append({"grupo": grupo, "pregunta": p, "modo": d["modo"], "tipo": d["tipo"],
                          "abstiene": r.startswith("No dispongo de evidencia suficiente para responder"),
                          "periodo": d["periodo"], "serie": (d.get("cifras") or {}).get("indicador_id"),
                          "segundos": round(time.time() - t, 1), "respuesta": r})
            print(f"{'ABST' if filas[-1]['abstiene'] else 'OK  '} [{d['modo']}/{d['tipo']}] {p}")
    SALIDA.mkdir(exist_ok=True)
    (SALIDA / f"relacionales_{etiqueta}.json").write_text(json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")
    for grupo in sorted({f["grupo"] for f in filas}):
        g = [f for f in filas if f["grupo"] == grupo]
        print(f"{grupo}: responde {sum(not f['abstiene'] for f in g)}/{len(g)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
