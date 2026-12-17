[← Volver al README](../README.md) &nbsp;|&nbsp; [Guía de la web](aplicacion.md) &nbsp;|&nbsp; [Cómo se hizo](documentacion_tecnica.md) &nbsp;|&nbsp; [Resultados](resultados.md) &nbsp;|&nbsp; [Reproducirlo](reproducir.md)

# Guía de la web

Qué ofrece la aplicación, cómo se usa y cómo está montada.

**En esta página:**

- [El chat](#el-chat)
- [Cada respuesta](#cada-respuesta)
- [Elegir el modelo](#elegir-el-modelo)
- [La página «Cómo funciona»](#la-página-cómo-funciona)
- [Cómo está montada](#cómo-está-montada)

---

<p align="center"><img src="img/web_chat.jpg" width="80%" alt="Respuesta del chat con citas numeradas"></p>

## El chat

```bash
python app/servidor.py                 # http://localhost:8000
PORT=8001 python app/servidor.py       # en otro puerto, si el 8000 está ocupado
```

<p align="center"><img src="img/web_inicio.jpg" width="80%" alt="Pantalla de inicio del chat"></p>

La marca de la web es un **sismógrafo de la economía mundial**: un anillo con el crecimiento de cada año de 1900 a 2022 (la mediana del PIB por habitante de los 35 países con serie completa en Maddison). Hacia fuera, los años en que se creció; hacia dentro, las crisis: 1914, 1930–1932, 1945, 2009 y 2020. Mientras el sistema piensa, la línea se va trazando año a año con una aguja en la punta y el anillo gira despacio, como el tambor de un sismógrafo ([`sismografo.js`](../app/web/sismografo.js)).

Se pregunta en español, con faltas o sin tildes («que consecuencias tuvo chernobyl en la economia de la urss»). Cada conversación queda guardada en el servidor (`data/conversaciones.json`, fuera de git), así que no se pierde al recargar ni al cambiar de navegador. La barra lateral agrupa los chats por día y se oculta con el botón de arriba; `⌘K` (o `Ctrl K`) abre una conversación nueva.

## Cada respuesta

| Parte | Qué enseña |
|---|---|
| **Texto con citas** | Cada frase lleva su cita: los números `1`, `2`… son fragmentos de documentos y `C` son cifras calculadas por código. Al pulsar una cita se abre el pasaje con su fuente; la `C` abre las cifras |
| **Abstención** | «No dispongo de evidencia suficiente para responder», con el motivo (fuera del archivo, años sin datos, premisa falsa…) |
| **Tarjeta de cifras** | El indicador, el país, el periodo, el valor final, la variación (en % o en puntos según la medida), el máximo y el mínimo, un gráfico y la tabla completa en «Ver los datos». Si se pregunta por un solo año, el gráfico enseña también los años de alrededor |
| **Contraste entre fuentes** | Si otra fuente tiene la misma serie, dice en qué año discrepan más y por cuánto |
| **«N fuentes»** | Las evidencias usadas, con título, institución, sección o página, enlace y fecha de descarga |
| **«Cómo se preparó»** | El plan del orquestador (tipo, territorio, periodo, serie), la comprobación de citas y cifras y el paquete exacto que recibe el LLM, que se puede copiar |
| **👍 / 👎 y repetir** | La valoración queda en el historial y en `eval/resultados/valoraciones.jsonl`; la flecha vuelve a hacer la pregunta |
| **Pie** | Tipo de pregunta, periodo, modelo que la escribió y segundos |

## Elegir el modelo

El desplegable junto al botón de enviar elige el LLM de cada chat. Todos son gratuitos y están en `config/llm.json` → `modelos`:

| Modelo | Proveedor | Clave en `.env` |
|---|---|---|
| **Nemotron 3 Ultra** (por defecto, con Super de respaldo) | API de NVIDIA | `NVIDIA_API_KEY` |
| Nemotron 3.5 Super | API de NVIDIA | `NVIDIA_API_KEY` |
| Nemotron 3 Ultra, Nemotron 3.5 Lightning, GLM 5.3 y Gemma 4 31B | OpenRouter (`:free`) | `OPENROUTER_API_KEY` |

Cada pregunta la redacta **un solo modelo**, el elegido, y la respuesta dice cuál. Un modelo sin su clave aparece como «sin clave». Si el modelo está saturado (error 429) o tarda más de 15 s, la web lo avisa y responde el plan B: cifras calculadas y frases literales de las fuentes, todo citado.

## La página «Cómo funciona»

<p align="center"><img src="img/flujo.gif" width="90%" alt="Animación del flujo de una pregunta, la misma que abre la sección de arquitectura"></p>

El enlace de abajo a la izquierda abre `/proyecto.html`. La sección de arquitectura empieza con esta animación del recorrido de una pregunta (`app/web/media/arquitectura.mp4`, la misma de la presentación), y debajo, plegado, el esquema con los ficheros de cada paso. El trabajo se cuenta en nueve secciones (el reto, la arquitectura, el archivo por épocas, el troceado y el índice, la abstención, de la pregunta a la cifra, la evaluación y lo que falta). Todas las cifras se leen en directo de las bases de datos y de `eval/resultados/`, no están escritas a mano. El botón «Presentar» la convierte en diapositivas a pantalla completa.

## Cómo está montada

| Pieza | Fichero |
|---|---|
| Servidor (FastAPI) | [`app/servidor.py`](../app/servidor.py) |
| Datos de la página del proyecto | [`app/datos_proyecto.py`](../app/datos_proyecto.py) |
| Chat (HTML, CSS y JavaScript sin dependencias) | [`app/web/index.html`](../app/web/index.html), [`app.js`](../app/web/app.js), [`estilos.css`](../app/web/estilos.css) |
| Página «Cómo funciona» | [`app/web/proyecto.html`](../app/web/proyecto.html), [`proyecto.js`](../app/web/proyecto.js), [`proyecto.css`](../app/web/proyecto.css) |
| Recorrido de cada pregunta | [`src/memoria_economica/respuesta.py`](../src/memoria_economica/respuesta.py) |

| Ruta | Qué hace |
|---|---|
| `GET /api/estado` | Cifras del corpus, épocas y modelos disponibles |
| `POST /api/consulta` | `{"pregunta": "...", "modelo": "ultra"}` → plan, evidencias, cifras, comprobación y respuesta |
| `GET /api/proyecto` | Datos de la página «Cómo funciona» |
| `POST /api/valoracion` | Guarda un 👍 o 👎 |
| `GET` y `PUT /api/conversaciones` | Lee y guarda el historial de chats |

La consulta no sale a internet salvo la llamada al LLM elegido: el modelo de embeddings se carga del disco, la búsqueda es local y las cifras salen de SQLite.
