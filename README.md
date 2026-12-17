# La memoria económica · RAG de historia económica (1900–hoy)

Asistente conversacional que responde preguntas de historia económica citando las evidencias de las que sale cada afirmación. Las cifras se calculan con código sobre series descargadas y, cuando no hay respaldo, responde «No dispongo de evidencia suficiente para responder».

> En construcción. Caso 3 de Machine Learning, Ingeniería Matemática (UAX), curso 2026–2027.

## Estructura

```text
app/                    La aplicación: servidor (FastAPI) y web del chat
src/memoria_economica/  El código del sistema: recuperación, orquestador, cálculo, LLM, comprobación
config/                 Ajustes del sistema: LLM, recuperación, agregados («Asia») y sinónimos de indicadores
fuentes/                Qué fuentes se usan y de dónde salen (documentos, Wikipedia, series) e inventario de lo descargado
data/
  raw/                  Los ficheros descargados tal cual: PDF, TXT, HTML, CSV, JSON y Excel
  processed/            Lo que se construye a partir de ellos: corpus.db, economia.db, fichas e índice vectorial
scripts/                Descarga, ingesta e indexación (se ejecutan una vez, nunca durante una consulta)
eval/                   Evaluación: preguntas/, los scripts que las pasan y resultados/
tests/                  Pruebas automáticas
docs/                   Documentación técnica
```

Cada carpeta con varias piezas (`fuentes/`, `eval/`) tiene su propio README.

## Puesta en marcha

Desde la carpeta del repositorio:

```bash
python -m venv .venv --system-site-packages   # entorno propio del proyecto (reutiliza torch si ya está instalado)
source .venv/bin/activate                     # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
# solo la primera vez: descargar y procesar los datos (ver «Reconstruir el corpus»)
python app/servidor.py             # la aplicación: abre http://localhost:8000
python -m pytest tests             # pruebas automáticas
python eval/calibrar_umbral.py     # calibración del umbral de evidencia
python eval/evaluar_fichas.py      # ¿las fichas llevan cada pregunta al indicador correcto?
python eval/probar_orquestador.py  # plan (rutas, serie, tipo y motivos) de las preguntas de ejemplo
python eval/evaluar_respuestas.py  # 26 preguntas de punta a punta: métricas, Excel de auditoría y tokens que recibiría el LLM
```

**LLM:** se elige en cada chat con el desplegable de la web (`config/llm.json` → `modelos`). Por defecto, NVIDIA Nemotron 3 Ultra, gratis en la API de NVIDIA, con Nemotron 3.5 Super de respaldo; también Super, y en OpenRouter (modelos `:free`) Ultra, Lightning, GLM 5.3 y Gemma 4. Los de OpenRouter necesitan `OPENROUTER_API_KEY` en `.env`. Para usarlo, copia `.env.ejemplo` como `.env` y pon tu clave de NVIDIA (build.nvidia.com); `python eval/probar_llm.py` comprueba la conexión con una sola pregunta. Sin clave, la aplicación responde sin LLM: abstención literal si no hay evidencia y, si la hay, las cifras calculadas por código y frases literales de las fuentes, todo con cita. Esa misma respuesta es el plan B cuando el LLM falla o su texto no supera la comprobación automática de cifras y citas. La documentación técnica está en [`docs/documentacion_tecnica.md`](docs/documentacion_tecnica.md). El historial de chats de la web se guarda en `data/conversaciones.json` (no se sube al repositorio), así que no se pierde al cambiar de puerto o de navegador.

## Reconstruir el corpus

El repositorio no incluye datos, solo la lista de fuentes (`fuentes/`) y los scripts. Para descargarlos y procesarlos (fase de ingesta, nunca durante una consulta):

```bash
python scripts/descargar_series.py      # series: Banco Mundial, FRED, Eurostat, Maddison, Jordà-Schularick-Taylor (y FMI, ver abajo)
python scripts/descargar_wikipedia.py   # 254 artículos de Wikipedia en español, con revisión fija
python scripts/descargar_documentos.py  # 807 documentos institucionales, académicos y fuentes primarias (algunos a mano, ver abajo)
python scripts/ocr_pdf.py               # OCR de los PDF escaneados (requiere poppler y tesseract)
python scripts/normalizar_series.py     # une las series en data/processed/economia.db (SQLite)
python scripts/generar_fichas.py        # una ficha de texto por indicador (data/processed/fichas_indicadores.json)
python scripts/fragmentar.py            # limpia y trocea los documentos en data/processed/corpus.db (117.462 fragmentos)
python scripts/medir_tokens.py          # comprueba cuántos fragmentos superan el límite del modelo
python scripts/indexar.py               # vectoriza los fragmentos con Qwen3-Embedding y crea el índice FAISS (~3 h desde cero, reanudable e incremental)
```

Cada fichero queda registrado en `fuentes/inventario.csv` con su URL, fecha de descarga, licencia y huella SHA-256. `python scripts/listar_fuentes.py` lo resume en `fuentes/lista_fuentes.txt`.

Algunos sitios (FMI, CEPAL, ONU, Universidad de Pittsburgh) bloquean las descargas automáticas. Esos documentos llevan `"manual": true` en `fuentes/documentos.json`: `descargar_documentos.py` indica la URL y la ruta donde guardar cada uno desde el navegador y, al volver a ejecutarlo, los registra en el inventario. Los documentos muy largos se trocean solo en parte: el campo `paginas` de `fuentes/documentos.json` indica qué páginas y por qué.

Nada de `data/` se sube al repositorio: documentos originales (1,3 GB, muchos con licencia de uso personal), series, `corpus.db`, `economia.db` e índice vectorial (unos 480 MB). El índice se regenera con `scripts/indexar.py` a partir de `corpus.db`. Al cargarse comprueba que el modelo y el corpus son los mismos con que se creó.

## Requisitos del enunciado

- [ ] Aplicación conversacional que funcione en directo con preguntas desconocidas
- [ ] Un único LLM en todo el flujo, usado solo para interpretar la pregunta y redactar a partir de las evidencias
- [ ] Recuperación solo sobre fuentes incorporadas: sin búsqueda web ni APIs en tiempo de consulta
- [ ] Formatos integrados: PDF, TXT, descargas con URL y fecha, CSV/Excel y base de datos relacional o vectorial
- [ ] Cifras calculadas con código, indicando indicador, país, periodo, unidad y año base
- [ ] Abstención («No dispongo de evidencia suficiente para responder») y respuestas parciales que separen lo que se sabe de lo que no
- [ ] Documentación: arquitectura, decisiones, inventario de fuentes, ingesta, recuperación, generación, pruebas y limitaciones
- [ ] Plantilla Excel con las 5 respuestas de la demo
