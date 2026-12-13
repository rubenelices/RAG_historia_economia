import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.recuperacion import Recuperacion, Recuperador, diversificar, reservar_hueco  # noqa: E402


def candidato(doc, puntuacion):
    return {"documento_id": doc, "puntuacion": puntuacion}


def test_diversificar_respeta_el_tope_y_el_orden():
    candidatos = [candidato("A", 0.9), candidato("A", 0.89), candidato("A", 0.88),
                  candidato("B", 0.80), candidato("A", 0.79), candidato("C", 0.70)]
    elegidos = diversificar(candidatos, k=4, max_por_documento=2)
    assert [(c["documento_id"], c["puntuacion"]) for c in elegidos] == [
        ("A", 0.9), ("A", 0.89), ("B", 0.80), ("C", 0.70)]


def test_diversificar_devuelve_menos_si_no_hay_suficientes():
    candidatos = [candidato("A", 0.9)] * 10
    assert len(diversificar(candidatos, k=5, max_por_documento=2)) == 2


def test_suficiente_segun_umbral():
    assert Recuperacion("p", mejor_puntuacion=0.62, umbral=0.5).suficiente
    assert not Recuperacion("p", mejor_puntuacion=0.41, umbral=0.5).suficiente


class BuscadorFalso:
    """Un documento largo copa los primeros 60 resultados; después aparecen otros."""

    class indice:
        ntotal = 1000

    def __init__(self):
        self.peticiones = []

    def buscar(self, pregunta, k):
        self.peticiones.append(k)
        todos = [candidato("largo", 0.9 - i / 1000) for i in range(60)]
        todos += [candidato(f"doc{i}", 0.5) for i in range(100)]
        return todos[:k]


def test_pide_mas_candidatos_si_un_documento_los_copa():
    buscador = BuscadorFalso()
    recuperador = Recuperador(buscador)
    recuperador.parametros = {"k": 5, "candidatos": 50, "max_por_documento": 2, "umbral_evidencia": 0.5}
    r = recuperador.recuperar("pregunta")
    assert buscador.peticiones == [50, 200]
    assert [c["documento_id"] for c in r.fragmentos] == ["largo", "largo", "doc0", "doc1", "doc2"]
    assert r.suficiente


def fragmento(doc, puntuacion, tipo):
    return {"documento_id": doc, "puntuacion": puntuacion, "tipo": tipo}


def test_reservar_hueco_sustituye_los_ultimos_de_wikipedia():
    elegidos = [fragmento(f"w{i}", 0.80 - i / 100, "enciclopedico") for i in range(5)]
    candidatos = elegidos + [fragmento("informe", 0.75, "institucional"), fragmento("discurso", 0.73, "primario")]
    r = reservar_hueco(elegidos, candidatos, minimo=2, margen=0.10, piso=0.72, max_por_documento=2)
    assert [c["documento_id"] for c in r] == ["w0", "w1", "w2", "informe", "discurso"]


def test_reservar_hueco_no_mete_fuentes_lejanas_ni_flojas():
    elegidos = [fragmento(f"w{i}", 0.80, "enciclopedico") for i in range(5)]
    lejana = [fragmento("informe", 0.65, "institucional")]           # a más de 0,10 del mejor
    assert reservar_hueco(elegidos, elegidos + lejana, 2, 0.10, 0.60, 2) == elegidos
    floja = [fragmento("informe", 0.71, "institucional")]            # cerca, pero bajo el piso
    assert reservar_hueco(elegidos, elegidos + floja, 2, 0.10, 0.72, 2) == elegidos


def test_reservar_hueco_no_hace_nada_si_ya_hay_bastantes():
    elegidos = [fragmento("a", 0.8, "academico"), fragmento("b", 0.79, "primario"), fragmento("w", 0.78, "enciclopedico")]
    candidatos = elegidos + [fragmento("c", 0.77, "institucional")]
    assert reservar_hueco(elegidos, candidatos, 2, 0.10, 0.72, 2) == elegidos
