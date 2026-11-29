"""Explorador del corpus: las dos rutas de recuperación, todavía sin LLM.

- Documentos: búsqueda semántica en el índice FAISS; cada resultado muestra su
  puntuación, documento, sección o página y enlace a la fuente.
- Series: consulta exacta en SQLite (economia.db) con indicador, territorio,
  periodo, unidad y fuente.

Uso:
    streamlit run app/explorador.py
"""

import sqlite3
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica.recuperacion import Recuperador  # noqa: E402

SERIES = RAIZ / "data" / "processed" / "economia.db"

st.set_page_config(page_title="La memoria económica · explorador", layout="wide")


@st.cache_resource(show_spinner="Cargando el modelo y el índice…")
def recuperador():
    r = Recuperador()
    r.recuperar("calentamiento")   # la primera consulta carga el modelo en memoria
    return r


def series():
    return sqlite3.connect(SERIES)


def pestana_documentos():
    rec = recuperador()
    b, p = rec.buscador, rec.parametros
    st.caption(f"{b.meta['n_vectores']:,} fragmentos · {b.meta['tipo_indice']} · "
               f"modelo {b.meta['modelo'].split('/')[-1]} · máx. {p['max_por_documento']} fragmentos por documento · "
               f"umbral de evidencia {p['umbral_evidencia']:.2f}")
    col1, col2 = st.columns([5, 1])
    pregunta = col1.text_input("Pregunta", "¿Qué relación existió entre las crisis del petróleo "
                               "y la inflación de los años setenta?")
    k = col2.number_input("Resultados", 1, 20, 5)
    if not pregunta:
        return
    inicio = time.perf_counter()
    recuperacion = rec.recuperar(pregunta, k)
    st.caption(f"Recuperación en {(time.perf_counter() - inicio) * 1000:.0f} ms · "
               f"mejor puntuación {recuperacion.mejor_puntuacion:.2f}")
    if not recuperacion.suficiente:
        st.warning("Ningún fragmento supera el umbral de evidencia: el sistema respondería "
                   "«No dispongo de evidencia suficiente para responder». Se muestran igualmente.")
    for r in recuperacion.fragmentos:
        lugar = r["seccion"] or ""
        if r["pagina_inicio"]:
            paginas = (f"p. {r['pagina_inicio']}" if r["pagina_inicio"] == r["pagina_fin"]
                       else f"pp. {r['pagina_inicio']}–{r['pagina_fin']}")
            lugar = f"{lugar} {paginas}".strip()
        with st.container(border=True):
            st.markdown(f"**{r['puntuacion']:.2f}** · [{r['titulo']}]({r['url']})"
                        + (f" · *{lugar}*" if lugar else ""))
            st.write(r["texto"])
            st.caption(f"fragmento {r['fragmento_id']} · {r['documento_id']} · {r['tipo']} · "
                       f"idioma {r['idioma']} · hito {r['hito']}")


def pestana_series():
    con = series()
    indicadores = pd.read_sql(
        "SELECT i.indicador_id, i.nombre, i.unidad, i.medida, i.anio_base, i.frecuencia, "
        "f.titulo AS fuente, f.url, f.fecha_descarga, f.licencia "
        "FROM indicadores i JOIN fuentes f USING (fuente_id) ORDER BY i.nombre", con)
    etiquetas = {f"{r.nombre} — {r.unidad} [{r.indicador_id}]": r.indicador_id
                 for r in indicadores.itertuples()}
    por_defecto = next(k for k, v in etiquetas.items() if v == "eurostat:une_rt_a:PC_ACT")
    elegido = etiquetas[st.selectbox("Indicador", list(etiquetas), list(etiquetas).index(por_defecto))]
    ficha = indicadores.set_index("indicador_id").loc[elegido]

    territorios = pd.read_sql(
        "SELECT DISTINCT t.territorio_id, t.nombre FROM observaciones o "
        "JOIN territorios t USING (territorio_id) WHERE o.indicador_id = ? ORDER BY t.nombre",
        con, params=(elegido,))
    nombres = dict(zip(territorios.territorio_id, territorios.nombre))
    inicial = [t for t in ("ESP", "EA20", "DEU", "USA") if t in nombres][:3] or list(nombres)[:1]
    col1, col2 = st.columns([3, 2])
    elegidos = col1.multiselect("Territorios", list(nombres), inicial, format_func=lambda t: nombres[t])
    rango = pd.read_sql("SELECT MIN(anio) a, MAX(anio) b FROM observaciones WHERE indicador_id = ?",
                        con, params=(elegido,)).iloc[0]
    desde, hasta = col2.slider("Años", int(rango.a), int(rango.b),
                               (max(int(rango.a), 2000), int(rango.b)))
    if not elegidos:
        return

    marcas = ",".join("?" * len(elegidos))
    sql = (f"SELECT territorio_id, periodo, valor, ubicacion FROM observaciones "
           f"WHERE indicador_id = ? AND territorio_id IN ({marcas}) AND anio BETWEEN ? AND ? "
           f"ORDER BY periodo")
    datos = pd.read_sql(sql, con, params=(elegido, *elegidos, desde, hasta))
    tabla = datos.pivot(index="periodo", columns="territorio_id", values="valor").rename(columns=nombres)

    st.markdown(f"**{ficha.nombre}** · {ficha.unidad} · medida: *{ficha.medida}*"
                + (f" · año base {ficha.anio_base}" if ficha.anio_base else ""))
    st.line_chart(tabla)
    st.dataframe(tabla, use_container_width=True)
    st.caption(f"Fuente: [{ficha.fuente}]({ficha.url}) · descargado el {ficha.fecha_descarga} · "
               f"{ficha.licencia}")
    with st.expander("Consulta SQL ejecutada"):
        st.code(sql.replace("?", "{}").format(repr(elegido), *map(repr, elegidos), desde, hasta), "sql")


st.title("La memoria económica · explorador")
st.write("Las dos rutas de recuperación del RAG, antes de añadir el LLM: "
         "**búsqueda semántica** sobre documentos y **consulta exacta** sobre series.")
documentos, numeros = st.tabs(["📄 Documentos (FAISS)", "📈 Series (SQLite)"])
with documentos:
    pestana_documentos()
with numeros:
    pestana_series()
