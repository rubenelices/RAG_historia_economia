# Fuentes

Todo lo que dice **qué fuentes usa el proyecto y de dónde salen**. Los ficheros descargados (PDF, TXT, CSV, Excel…) no están aquí sino en `data/raw/`; esta carpeta es su ficha.

| Fichero | Qué es | Quién lo escribe |
|---|---|---|
| `documentos.json` | Los 807 documentos institucionales, académicos y fuentes primarias: URL, época, autor, licencia y, si hace falta, región, tema, qué páginas se usan o si se descargan a mano | A mano y `scripts/incorporar_candidatos.py` |
| `wikipedia.json` | Los 259 artículos de Wikipedia en español, agrupados por época (más España, pensamiento económico y conceptos básicos) | A mano y `scripts/incorporar_candidatos.py` |
| `series.json` | Las series numéricas (Banco Mundial, Eurostat, FRED, Maddison, JST): códigos, unidad, tipo de medida y licencia | A mano |
| `inventario.csv` | **Lo que se descargó de verdad**: un fichero por fila, con URL, fecha de descarga, licencia, ruta en `data/raw/` y huella SHA-256 | Los scripts de descarga |
| `lista_fuentes.txt` | El inventario en texto legible, por época e institución | `python scripts/listar_fuentes.py` |

Para añadir una fuente: se añade a su JSON y se vuelve a ejecutar el script de descarga correspondiente (`scripts/descargar_documentos.py`, `descargar_wikipedia.py` o `descargar_series.py`), que la baja a `data/raw/` y la anota en `inventario.csv`.

Para añadir muchas de golpe (así se hizo la ampliación del 12 de diciembre, con agentes por época, región y tema):

1. Cada búsqueda deja una lista de candidatos en JSON con los mismos campos que `documentos.json` y la URL comprobada.
2. `python scripts/incorporar_candidatos.py carpeta/` revisa la lista sin tocar nada: rechaza las URL sin comprobar, los campos que faltan, las épocas o tipos desconocidos, las licencias sin declarar o que prohíben obras derivadas o el uso comercial (NC, ND) y los duplicados por URL o título.
3. Con `--aplicar` añade los aceptados a `documentos.json` y los títulos de Wikipedia a `wikipedia.json`.
4. `scripts/cosechar_apis.py` saca candidatos de APIs públicas (OpenAlex, Banco Mundial, discursos del BCE y del BIS); su salida se revisa a mano antes del paso 2, porque las APIs devuelven mucho fuera del tema.
