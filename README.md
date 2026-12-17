# La memoria económica

**Un asistente de historia económica, de 1900 a hoy, que cita cada afirmación y no se inventa cifras.**

Le preguntas en español («¿Cómo afectó la crisis de los misiles a la economía de Cuba?», «¿Cuánto subió el paro en España entre 2008 y 2013?») y responde con lo que dicen sus documentos y lo que muestran las series oficiales. Las cifras las calcula el código, no el LLM. Si no tiene evidencia, lo dice: «No dispongo de evidencia suficiente para responder».

Caso 3 de Aprendizaje Automático · 4.º de Ingeniería Matemática · Universidad Alfonso X el Sabio · Rubén Elices · 2026–2027

| 1.047 | 117.462 | 276.164 | 63 | 6 |
|:---:|:---:|:---:|:---:|:---:|
| documentos | fragmentos indexados | datos de series | indicadores | modelos para elegir |

## Cómo funciona

Cada pregunta sigue dos caminos que se juntan en el LLM:

```mermaid
flowchart LR
  P([Pregunta]) --> O[Orquestador<br/>país, periodo y tipo]
  O --> R[Búsqueda por significado<br/>5 fragmentos más parecidos]
  O --> S[SQL sobre las series<br/>y cálculo con código]
  R --> L{{LLM redacta<br/>solo con esas evidencias}}
  S --> L
  L --> C[Comprobación<br/>cada cifra y cada cita]
  C --> A([Respuesta citada])
  O -. sin evidencia .-> X([«No dispongo de evidencia<br/>suficiente para responder»])
```

1. **Se prepara una vez.** 1.047 documentos (informes de bancos centrales y organismos, artículos académicos, Wikipedia y fuentes primarias, en español e inglés) se trocean en fragmentos de 60 palabras que se solapan 12. `Qwen3-Embedding-0.6B` convierte cada fragmento en un vector de 1.024 números, en local, y FAISS los guarda. Aparte, 276.164 datos de 63 indicadores (Banco Mundial, Eurostat, FRED, Maddison y Jordà-Schularick-Taylor) van a SQLite.
2. **En cada pregunta.** El orquestador saca el país, el periodo y si se piden explicaciones, cifras o las dos cosas. Si la pregunta nombra un acontecimiento sin fecha («el año de Chernóbil»), el año sale de los documentos. Se buscan los fragmentos más parecidos y, si hacen falta cifras, el código las saca con SQL y las calcula: variaciones, tasas encadenadas y contraste entre fuentes.
3. **El LLM solo redacta** con esas evidencias y cita cada frase: `[n]` para los documentos y `[C]` para las cifras. Después, el código comprueba que cada cifra está en las evidencias y que cada cita existe. Si no lo supera, responde sin LLM, con las cifras calculadas y frases literales de las fuentes.

Un ejemplo real:

> **¿Cuál fue el PIB de la URSS el año de Chernóbil?**
> El accidente de Chernóbil ocurrió en 1986, según indican las evidencias documentales [2] y [3]. Para ese año, la serie del Maddison Project Database ofrece el PIB real por habitante de la antigua URSS: 11.035 USD internacionales de 2011 por habitante [C]. No dispongo de evidencia suficiente sobre el PIB total de la URSS en 1986, ya que las cifras disponibles se refieren únicamente al PIB per cápita.

## Resultados

Evaluación de 26 preguntas (las 8 del enunciado y 18 propias), con Nemotron 3 Ultra:

| Métrica | Resultado |
|---|---|
| Abstención correcta (preguntas ajenas, futuras o sin datos) | **26/26** |
| Fidelidad: ninguna cifra ni cita inventada | **26/26** |
| Cifras esperadas presentes en la respuesta | **22/22** |
| La fuente esperada está entre las encontradas | **13/13** |
| Respuesta parcial correcta | **1/1** |

Y en preguntas que obligan a relacionar hechos, con [`eval/probar_relacionales.py`](eval/probar_relacionales.py): relacionar un acontecimiento con una cifra («el año de la quiebra de Lehman») **10/10**, impacto de un acontecimiento sin una fuente que lo diga tal cual **10/10** (9 unen textos y cifras) y comparar **7–8/10**. El detalle, los fallos que quedan y cómo se llegó aquí están en la [documentación técnica](docs/documentacion_tecnica.md).

## Puesta en marcha

```bash
python -m venv .venv --system-site-packages   # reutiliza torch si ya está instalado
source .venv/bin/activate                     # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.ejemplo .env                          # y pon tu clave gratuita de NVIDIA (build.nvidia.com)
```

La primera vez hay que descargar y procesar los datos (ver [Reconstruir el corpus](#reconstruir-el-corpus)). Después:

```bash
python app/servidor.py                 # la aplicación en http://localhost:8000 (otro puerto: PORT=8001 python app/servidor.py)
python -m pytest tests --doctest-modules src scripts/incorporar_candidatos.py   # 107 pruebas
python eval/evaluar_respuestas.py      # las 26 preguntas de punta a punta, con Excel de auditoría
```

**El LLM se elige en cada chat** con el desplegable de la web (`config/llm.json`). Por defecto es NVIDIA Nemotron 3 Ultra, con Nemotron 3.5 Super de respaldo. También están Super y, a través de OpenRouter (modelos gratuitos `:free`, con `OPENROUTER_API_KEY` en `.env`), Nemotron 3 Ultra, Nemotron 3.5 Lightning, GLM 5.3 y Gemma 4. Cada respuesta la escribe un solo modelo y la web dice cuál. Sin ninguna clave, la aplicación funciona igual con el plan B: abstención si no hay evidencia y, si la hay, cifras calculadas y frases literales de las fuentes, todo citado.

## Estructura

```text
app/                    Servidor (FastAPI) y web del chat; «Cómo funciona» enseña la arquitectura y las evaluaciones
src/memoria_economica/  El sistema: entidades, recuperación, orquestador, cálculo, LLM, generación y comprobación
config/                 Modelos, parámetros de búsqueda, sinónimos de indicadores, agregados y mandatos
fuentes/                Qué fuentes se usan, de dónde salen y qué se descargó (inventario con huellas SHA-256)
scripts/                Descarga, ingesta e indexación: se ejecutan una vez, nunca al responder
eval/                   Preguntas, scripts de evaluación y resultados
tests/                  Pruebas automáticas
docs/                   Documentación técnica
data/                   (no se sube) originales descargados, corpus.db, economia.db e índice FAISS
```

`fuentes/` y `eval/` tienen su propio README.

## Reconstruir el corpus

El repositorio no incluye datos, solo la lista de fuentes y los scripts. La ingesta se hace una vez y nunca durante una consulta:

```bash
python scripts/descargar_series.py      # Banco Mundial, FRED, Eurostat, Maddison y Jordà-Schularick-Taylor
python scripts/descargar_wikipedia.py   # 259 artículos de Wikipedia en español, con su revisión exacta
python scripts/descargar_documentos.py  # 807 documentos institucionales, académicos y primarios (algunos a mano)
python scripts/ocr_pdf.py               # OCR de los PDF escaneados (requiere poppler y tesseract)
python scripts/normalizar_series.py     # une las series en data/processed/economia.db
python scripts/generar_fichas.py        # una ficha de texto por indicador
python scripts/fragmentar.py            # trocea los documentos en data/processed/corpus.db
python scripts/indexar.py               # vectoriza con Qwen3-Embedding y crea el índice FAISS (reanudable e incremental)
```

Cada fichero queda en `fuentes/inventario.csv` con su URL, fecha de descarga, licencia y huella SHA-256; `python scripts/listar_fuentes.py` lo resume en `fuentes/lista_fuentes.txt`. Algunos sitios (FMI, CEPAL, ONU) bloquean las descargas automáticas: esos documentos llevan `"manual": true` en `fuentes/documentos.json` y el script indica dónde guardarlos. Nada de `data/` se sube: muchos originales tienen licencia de uso personal, y el índice ocupa unos 480 MB.

## Requisitos del enunciado

- [x] Aplicación conversacional que responde en directo preguntas desconocidas (`app/`)
- [x] Un único LLM por pregunta, usado solo para interpretar la pregunta y redactar con las evidencias (`src/memoria_economica/llm.py`, `generacion.py`)
- [x] Recuperación solo sobre fuentes incorporadas: sin búsqueda web ni APIs al responder
- [x] Formatos integrados: PDF, TXT, HTML descargado con URL y fecha, CSV, JSON y Excel, base de datos relacional (SQLite) y vectorial (FAISS)
- [x] Cifras calculadas con código, con indicador, país, periodo, unidad, año base y la consulta SQL que las obtiene (`calculo.py`)
- [x] Abstención literal y respuestas parciales que separan lo que se sabe de lo que no
- [x] Documentación: arquitectura, decisiones, fuentes, ingesta, recuperación, generación, pruebas y limitaciones ([`docs/documentacion_tecnica.md`](docs/documentacion_tecnica.md))
- [x] Plantilla Excel con las respuestas y la hoja de auditoría (`eval/resultados/evaluacion_respuestas.xlsx`)
