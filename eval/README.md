# Evaluación

Tres partes: las **preguntas** (`preguntas/`), los **scripts** que las pasan por el sistema (aquí) y los **resultados** que generan (`resultados/`).

| Qué se mide | Preguntas | Script | Resultado |
|---|---|---|---|
| Umbral de abstención: ¿frena las preguntas ajenas y deja pasar las del corpus? | `preguntas/calibracion.json` (52: dentro, fuera y cercanas) | `calibrar_umbral.py` | `resultados/calibracion_umbral.csv` |
| ¿Cada pregunta llega al indicador correcto? | `preguntas/indicadores.json` (25) | `evaluar_fichas.py` | `resultados/evaluacion_fichas.csv` |
| ¿El orquestador decide bien el tipo (texto, números, mixta, sin evidencia)? | `preguntas/orquestador.json` (16) | `probar_orquestador.py` | `resultados/planes_orquestador.csv` |
| **Respuestas completas**: tipo, abstención, fuentes, cifras, fidelidad, latencia y tokens | `preguntas/evaluacion.json` (26, con respuesta esperada) | `evaluar_respuestas.py` | `resultados/evaluacion_respuestas.csv` y `.xlsx` (hoja «Auditoría» con el formato de la guía docente), `resultados/coste_llm.json` |
| ¿Funciona la conexión con el LLM? (1 sola petición) | — | `probar_llm.py` | Se imprime en pantalla |
| Preguntas aleatorias para buscar huecos (sin respuesta esperada) | `preguntas/aleatorias.json` (60, escritas sin mirar el corpus) | — | Se prueban en la web |
| Índice exacto frente a aproximado | — | `comparar_indices_faiss.py` | `resultados/comparacion_indices.json` |

`resultados/tokens_fragmentos.json` lo escribe `scripts/medir_tokens.py` (fragmentos que superan el límite del modelo de embeddings), y `resultados/valoraciones.jsonl` guarda los 👍/👎 de la web.

Todos se ejecutan desde la carpeta del repositorio, por ejemplo `python eval/evaluar_respuestas.py`. Con el LLM gratuito hay 50 peticiones al día: la evaluación completa gasta unas 23. `--solo E06,E11` repite solo esas preguntas y `--recalcular` vuelve a puntuar las respuestas guardadas sin gastar ninguna. `resultados/evaluacion_respuestas_sin_llm.*` guarda la evaluación con el plan B, para comparar.
