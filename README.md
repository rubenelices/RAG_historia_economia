<h1 align="center">La memoria económica: un RAG de historia económica de 1900 a hoy</h1>

<p align="center"><b>Un asistente que responde preguntas de historia económica con documentos que se pueden leer y cifras que se pueden recalcular, y que dice «No dispongo de evidencia suficiente para responder» cuando no las tiene.</b></p>

<p align="center">
  <a href="docs/aplicacion.md"><img src="https://img.shields.io/badge/Gu%C3%ADa%20de%20la%20web-7B93E8?style=for-the-badge&logo=fastapi&logoColor=1a1a1a" alt="Guía de la web"></a>
  <a href="docs/documentacion_tecnica.md"><img src="https://img.shields.io/badge/C%C3%B3mo%20se%20hizo-2B5A7A?style=for-the-badge&logo=readthedocs&logoColor=white" alt="Cómo se hizo"></a>
  <a href="docs/resultados.md"><img src="https://img.shields.io/badge/Resultados-3E7A4A?style=for-the-badge&logo=checkmarx&logoColor=white" alt="Resultados"></a>
  <a href="fuentes/README.md"><img src="https://img.shields.io/badge/Fuentes-8A4B2E?style=for-the-badge&logo=wikipedia&logoColor=white" alt="Fuentes"></a>
  <a href="docs/reproducir.md"><img src="https://img.shields.io/badge/Reproducirlo-4A4F57?style=for-the-badge&logo=python&logoColor=white" alt="Reproducirlo"></a>
  <a href="docs/presentacion.pdf"><img src="https://img.shields.io/badge/Presentaci%C3%B3n-B5562B?style=for-the-badge&logo=googleslides&logoColor=white" alt="Presentación"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FAISS-b%C3%BAsqueda%20por%20significado-0467DF?logo=meta&logoColor=white" alt="FAISS">
  <img src="https://img.shields.io/badge/Qwen3--Embedding-0.6B%20en%20local-615CED" alt="Qwen3-Embedding">
  <img src="https://img.shields.io/badge/SQLite-series%20y%20corpus-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/FastAPI-aplicaci%C3%B3n%20web-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/NVIDIA%20Nemotron-un%20%C3%BAnico%20LLM-76B900?logo=nvidia&logoColor=white" alt="NVIDIA Nemotron">
  <img src="https://img.shields.io/badge/tests-109%20pasan-brightgreen" alt="Tests">
</p>

<p align="center">
  <img src="docs/img/web_inicio.jpg" width="49%" alt="Pantalla de inicio del chat: «¿Qué quieres saber de la historia económica?», con el selector de modelo y preguntas de ejemplo">
  <img src="docs/img/web_arquitectura.jpg" width="49%" alt="Arquitectura: ingesta una vez y consulta en dos caminos, texto y números">
</p>

Caso práctico 3 de Aprendizaje Automático (4.º de Ingeniería Matemática, UAX): un sistema **RAG** que responde en directo preguntas de historia económica desde 1900 combinando **1.047 documentos** (informes de bancos centrales y organismos, artículos académicos, Wikipedia y fuentes primarias) troceados en **117.462 fragmentos**, y **276.164 datos** de 63 indicadores (Banco Mundial, Eurostat, FRED, Maddison y Jordà-Schularick-Taylor). Un **único LLM** interpreta la pregunta y redacta; **las cifras las calcula el código**, cada frase lleva su cita y una comprobación automática frena cualquier número o referencia que no esté en las evidencias.

El enunciado completo está en [`docs/enunciado/ENUNCIADO.pdf`](docs/enunciado/ENUNCIADO.pdf) y la presentación en [`docs/presentacion.pdf`](docs/presentacion.pdf).

## Cómo responde

```mermaid
flowchart LR
  P([Pregunta]) --> O[Orquestador<br/>país, periodo y tipo]
  O --> R[Búsqueda por significado<br/>fragmentos más parecidos]
  O --> S[SQL sobre las series<br/>y cálculo con código]
  R --> L{{LLM redacta<br/>solo con esas evidencias}}
  S --> L
  L --> C[Comprobación<br/>de cada cifra y cita]
  C --> A([Respuesta citada])
  O -. sin evidencia .-> X([«No dispongo de evidencia<br/>suficiente para responder»])
```

1. **El orquestador** saca el país, el periodo y si se piden explicaciones, cifras o las dos cosas. Si la pregunta nombra un acontecimiento sin fecha («el año de Chernóbil»), el año sale primero de los documentos.
2. **Dos caminos de evidencia:** los fragmentos más parecidos (Qwen3-Embedding y FAISS, en local) y, si hacen falta cifras, una consulta SQL exacta con el cálculo hecho en Python (variaciones, tasas encadenadas, picos y contraste entre fuentes).
3. **El LLM solo redacta** con los 5 fragmentos más parecidos (a los 3 mejores se les pega el fragmento anterior y el siguiente, para que lea el párrafo entero) y las cifras, citando `[n]` para los documentos y `[C]` para las cifras. Después, el código comprueba cada número y cada cita; si algo no cuadra, responde el plan B, sin LLM, con las cifras calculadas y frases literales de las fuentes.

> **¿Cuál fue el PIB de la URSS el año de Chernóbil?**
> El accidente de Chernóbil ocurrió en 1986, según indican las evidencias documentales [2] y [3]. Para ese año, la serie del Maddison Project Database ofrece el PIB real por habitante de la antigua URSS: 11.035 USD internacionales de 2011 por habitante [C]. No dispongo de evidencia suficiente sobre el PIB total de la URSS en 1986, ya que las cifras disponibles se refieren únicamente al PIB per cápita.

## Resultados

Evaluación de punta a punta con **26 preguntas** (las 8 del enunciado y 18 propias de todas las épocas, escritas antes de conectar el LLM), redactadas por Nemotron:

| Qué se mide | Resultado |
|---|---|
| Abstención correcta: preguntas ajenas, futuras o sin datos frenadas, las demás respondidas | **26/26** |
| Fidelidad: ninguna cifra ni cita que no esté en las evidencias | **26/26** |
| Cifras esperadas presentes en la respuesta | **22/22** |
| La fuente esperada está entre las encontradas | **13/13** |
| Respuesta parcial que separa lo que se sabe de lo que no | **1/1** |
| Latencia | mediana de **3 a 4,5 s** según el modelo |

- **Relacionar hechos y cifras** («la inflación del Reino Unido el año en que Thatcher llegó al poder»): **10/10**, con el año sacado de los documentos y validado por código.
- **Impacto de un acontecimiento sin una fuente que lo cuente tal cual** (crisis de los misiles, Chernóbil, 11-S…): **10/10**, y 9 unen textos con las cifras de antes y después.
- **Comparar** países o crisis: **8/10**; las dos que fallan están explicadas en los resultados.
- Sin LLM (plan B), la abstención y la fidelidad son las mismas: **26/26**.

El detalle por pregunta, el Excel de auditoría, la calibración del umbral y los fallos que quedan están en [Resultados](docs/resultados.md).

## Ponerlo en marcha

Requisitos: Python 3.12 o 3.13 y una clave gratuita de [NVIDIA](https://build.nvidia.com) (opcional: sin ella responde el plan B).

```bash
pip install -r requirements.txt
```

```bash
python app/servidor.py
```

Eso abre la aplicación en <http://localhost:8000>. El repositorio no incluye datos (solo la lista de fuentes y los scripts que los descargan): los pasos para reconstruir el corpus, el índice y las series están en [Reproducirlo](docs/reproducir.md).

## Documentación

| Página | Qué contiene |
|---|---|
| [Guía de la web](docs/aplicacion.md) | El chat, el selector de modelo, las citas, los gráficos, la página «Cómo funciona» y la API |
| [Cómo se hizo](docs/documentacion_tecnica.md) | Arquitectura, decisiones y su justificación, ingesta, recuperación, orquestación, cálculo, generación, comprobación y limitaciones |
| [Resultados](docs/resultados.md) | Todas las evaluaciones: respuestas completas, relacionar y comparar, umbral, indicadores, índice y coste |
| [Fuentes](fuentes/README.md) | Qué documentos y series se usan, de dónde salen, su licencia y el inventario con huellas SHA-256 |
| [Evaluación](eval/README.md) | Las preguntas de prueba y cómo repetir cada evaluación |
| [Reproducirlo](docs/reproducir.md) | Instalación, reconstrucción del corpus paso a paso, tests y estructura del repositorio |
| [Presentación](docs/presentacion.pdf) | La diapositiva del proyecto |
