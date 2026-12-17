[← Volver al README](../README.md) &nbsp;|&nbsp; [Guía de la web](aplicacion.md) &nbsp;|&nbsp; [Cómo se hizo](documentacion_tecnica.md) &nbsp;|&nbsp; [Resultados](resultados.md) &nbsp;|&nbsp; [Reproducirlo](reproducir.md)

# Reproducirlo

Instalación, los pasos para reconstruir todo desde la descarga de las fuentes, los tests y la estructura del repositorio.

**En esta página:**

- [Instalación](#instalación)
- [Reconstruir el corpus](#reconstruir-el-corpus)
- [Tests y evaluación](#tests-y-evaluación)
- [Estructura del repositorio](#estructura-del-repositorio)

---

## Instalación

Requisitos: Python 3.12 o 3.13.

```bash
python -m venv .venv --system-site-packages   # reutiliza torch si ya está instalado
source .venv/bin/activate                     # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

```bash
cp .env.ejemplo .env
```

En `.env` va la clave gratuita de NVIDIA (`NVIDIA_API_KEY`, de [build.nvidia.com](https://build.nvidia.com)) y, si se quieren los modelos de OpenRouter, `OPENROUTER_API_KEY`. Las dos son opcionales: sin ninguna, la aplicación responde con el plan B.

## Reconstruir el corpus

El repositorio **no incluye datos**: muchos originales tienen licencia de uso personal y el índice ocupa unos 480 MB. Lleva la lista de fuentes ([`fuentes/`](../fuentes/README.md)) y los scripts que las descargan y procesan. La ingesta se hace una vez y nunca durante una consulta.

| Paso | Comando | Resultado |
|---|---|---|
| 1. Series | `python scripts/descargar_series.py` | Banco Mundial, FRED, Eurostat, Maddison y Jordà-Schularick-Taylor en `data/raw/` |
| 2. Wikipedia | `python scripts/descargar_wikipedia.py` | 259 artículos en español, con su revisión exacta |
| 3. Documentos | `python scripts/descargar_documentos.py` | 807 documentos institucionales, académicos y primarios (algunos a mano) |
| 4. OCR | `python scripts/ocr_pdf.py` | Texto de los PDF escaneados (requiere poppler y tesseract) |
| 5. Normalizar | `python scripts/normalizar_series.py` | `data/processed/economia.db`: 276.164 datos de 63 indicadores |
| 6. Fichas | `python scripts/generar_fichas.py` | Una ficha de texto por indicador, para elegir la serie |
| 7. Trocear | `python scripts/fragmentar.py` | `data/processed/corpus.db`: 1.047 documentos y 117.462 fragmentos |
| 8. Indexar | `python scripts/indexar.py` | Vectores de Qwen3-Embedding-0.6B e índice FAISS (reanudable e incremental) |

Cada fichero descargado queda en [`fuentes/inventario.csv`](../fuentes/inventario.csv) con su URL, fecha, licencia y huella SHA-256, para comprobar que lo que se descarga es lo mismo; `python scripts/listar_fuentes.py` lo resume en `fuentes/lista_fuentes.txt`. Algunos sitios (FMI, CEPAL, ONU) bloquean las descargas automáticas: esos documentos llevan `"manual": true` en `fuentes/documentos.json` y el script dice dónde guardarlos.

## Tests y evaluación

```bash
python -m pytest tests --doctest-modules src scripts/incorporar_candidatos.py
```

Los 109 tests (79 funciones y los ejemplos de los doctests) no llaman al LLM: cubren el troceado, el índice, la recuperación con sus fragmentos vecinos, el orquestador, el cálculo, la generación, la comprobación de cifras y citas, el respaldo entre modelos y el recorrido completo con un LLM simulado.

```bash
python eval/evaluar_respuestas.py
```

Las 26 preguntas de punta a punta, con el Excel de auditoría. El resto de evaluaciones y cómo repetirlas están en [`eval/README.md`](../eval/README.md).

## Estructura del repositorio

```
├── app/                        Aplicación web
│   ├── servidor.py             FastAPI: sirve la web y los endpoints /api/*
│   ├── datos_proyecto.py       Datos de la página «Cómo funciona», leídos de las bases y de eval/
│   └── web/                    Chat y página del proyecto (HTML, CSS y JS sin dependencias)
├── src/memoria_economica/      El sistema
│   ├── texto.py, fragmentos.py Limpieza del texto y troceado en ventanas de 60 palabras
│   ├── embeddings.py, indice.py Qwen3-Embedding e índice FAISS
│   ├── entidades.py            Países, periodos con nombre, mandatos y acontecimientos
│   ├── recuperacion.py         Búsqueda por significado con umbral y diversidad
│   ├── fichas.py               Elegir el indicador a partir de su ficha
│   ├── orquestador.py          Plan de la pregunta: tipo, territorio, periodo, serie y fecha de acontecimientos
│   ├── calculo.py              SQL y cálculo: variaciones, tasas encadenadas, picos y contraste
│   ├── interpretacion.py       Pregunta → JSON validado contra el catálogo (preparado)
│   ├── llm.py                  Cliente del LLM, modelos, respaldo y registro de uso
│   ├── generacion.py           Instrucciones y paquete de evidencias para el LLM
│   ├── verificacion.py         Comprobación de cada cifra y cada cita
│   ├── sin_llm.py              Plan B: respuesta sin LLM
│   └── respuesta.py            El recorrido completo
├── config/                     Modelos, búsqueda, sinónimos de indicadores, agregados y mandatos
├── fuentes/                    Qué fuentes se usan, de dónde salen y el inventario con huellas
├── scripts/                    Descarga, ingesta e indexación (una vez, nunca al responder)
├── eval/                       Preguntas, scripts de evaluación y resultados
├── tests/                      Tests automáticos
├── docs/                       Documentación, enunciado, presentación e imágenes
└── data/                       (no se sube) originales, corpus.db, economia.db e índice FAISS
```
