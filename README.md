# La memoria económica · RAG de historia económica (1900–hoy)

Asistente conversacional que responde preguntas de historia económica citando las evidencias de las que sale cada afirmación. Las cifras se calculan con código sobre series descargadas y, cuando no hay respaldo, responde «No dispongo de evidencia suficiente para responder».

> En construcción. Caso 3 de Machine Learning, Ingeniería Matemática (UAX), curso 2026–2027.

## Estructura

```text
app/                 Aplicación: servidor (FastAPI) y web del chat (HTML, CSS y JavaScript)
config/              Configuración del único LLM y de los parámetros de recuperación
data/
  fuentes.csv        Inventario de fuentes: URL, fecha de descarga, licencia, ruta
  raw/documentos/    PDF y TXT originales (informes, artículos, discursos)
  raw/series/        CSV y Excel descargados (Banco Mundial, FRED, Eurostat, Maddison…)
  processed/         Series normalizadas, catálogo de indicadores e índice vectorial
docs/                Arquitectura, decisiones, ingesta, recuperación, generación, pruebas y limitaciones
eval/                Batería de preguntas, resultados y plantilla Excel de la demo
scripts/             Descarga, ingesta e indexación
src/memoria_economica/  Código del sistema
tests/               Pruebas automáticas
```

## Puesta en marcha

Desde la carpeta del repositorio:

```bash
python -m venv .venv --system-site-packages   # entorno propio del proyecto (reutiliza torch si ya está instalado)
source .venv/bin/activate                     # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/indexar.py          # solo la primera vez: crea el índice vectorial (~1 min)
python app/servidor.py             # la aplicación: abre http://localhost:8000
python -m pytest tests             # pruebas automáticas
python eval/calibrar_umbral.py     # calibración del umbral de evidencia
python eval/evaluar_fichas.py      # ¿las fichas llevan cada pregunta al indicador correcto?
python eval/probar_orquestador.py  # plan (rutas, serie, tipo y motivos) de las preguntas de ejemplo
```

## Reconstruir el corpus

Los datos ya están en el repositorio. Para volver a descargarlos desde cero (fase de ingesta, nunca durante una consulta):

```bash
python scripts/descargar_series.py      # 33 series: Banco Mundial, FRED, Eurostat, Maddison
python scripts/descargar_wikipedia.py   # 69 artículos de Wikipedia en español, con revisión fija
python scripts/descargar_documentos.py  # 36 documentos institucionales, académicos y fuentes primarias
python scripts/ocr_pdf.py               # OCR de los PDF escaneados (requiere poppler y tesseract)
python scripts/normalizar_series.py     # une las series en data/processed/economia.db (SQLite)
python scripts/generar_fichas.py        # una ficha de texto por indicador (data/processed/fichas_indicadores.json)
python scripts/fragmentar.py            # trocea los documentos en data/processed/corpus.db
python scripts/medir_tokens.py          # comprueba cuántos fragmentos superan el límite del modelo
python scripts/indexar.py               # vectoriza los fragmentos y crea el índice FAISS (~1 min)
```

Cada fichero queda registrado en `data/fuentes.csv` con su URL, fecha de descarga, licencia y huella SHA-256.

El índice vectorial (`data/processed/indice/`, 25 MB) no se sube al repositorio: se regenera con `scripts/indexar.py` a partir de `corpus.db`. Al cargarse comprueba que el modelo y el corpus son los mismos con que se creó.

## Requisitos del enunciado

- [ ] Aplicación conversacional que funcione en directo con preguntas desconocidas
- [ ] Un único LLM en todo el flujo, usado solo para interpretar la pregunta y redactar a partir de las evidencias
- [ ] Recuperación solo sobre fuentes incorporadas: sin búsqueda web ni APIs en tiempo de consulta
- [ ] Formatos integrados: PDF, TXT, descargas con URL y fecha, CSV/Excel y base de datos relacional o vectorial
- [ ] Cifras calculadas con código, indicando indicador, país, periodo, unidad y año base
- [ ] Abstención («No dispongo de evidencia suficiente para responder») y respuestas parciales que separen lo que se sabe de lo que no
- [ ] Documentación: arquitectura, decisiones, inventario de fuentes, ingesta, recuperación, generación, pruebas y limitaciones
- [ ] Plantilla Excel con las 5 respuestas de la demo
