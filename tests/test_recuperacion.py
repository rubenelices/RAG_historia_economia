import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.recuperacion import Recuperacion, Recuperador, diversificar  # noqa: E402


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
