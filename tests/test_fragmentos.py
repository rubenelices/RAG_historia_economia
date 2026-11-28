import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.fragmentos import (  # noqa: E402
    Palabra,
    inicios_de_ventana,
    palabras_con_posicion,
    trocear,
)


def test_ventanas_cubren_todo_el_texto():
    assert inicios_de_ventana(200, 75, 60) == [0, 60, 120, 125]
    assert inicios_de_ventana(75, 75, 60) == [0]
    assert inicios_de_ventana(10, 75, 60) == [0]


def test_secciones_y_descartes():
    texto = """Introducción del artículo.
== Causas ==
La burbuja inmobiliaria.
=== En España ===
El crédito creció.
== Referencias ==
Autor (2010). Libro.
=== Notas ===
Nota que tampoco debe entrar.
== Consecuencias ==
Subió el desempleo."""
    palabras = palabras_con_posicion(texto)
    por_seccion = {}
    for p in palabras:
        por_seccion.setdefault(p.seccion, []).append(p.texto)
    assert por_seccion[None] == ["Introducción", "del", "artículo."]
    assert por_seccion["Causas > En España"] == ["El", "crédito", "creció."]
    assert por_seccion["Consecuencias"] == ["Subió", "el", "desempleo."]
    assert "Autor" not in [p.texto for p in palabras]
    assert "Nota" not in [p.texto for p in palabras]


def test_paginas():
    palabras = palabras_con_posicion("[página 3]\nuno dos\n[página 4]\ntres")
    assert [(p.texto, p.pagina) for p in palabras] == [("uno", 3), ("dos", 3), ("tres", 4)]


def test_trocear_solapa_y_no_mezcla_secciones():
    palabras = [Palabra(f"a{i}", "A", 1) for i in range(100)]
    palabras += [Palabra(f"b{i}", "B", 2) for i in range(80)]
    frags = trocear(palabras, ventana=75, paso=60, minimo=25)
    assert [f.seccion for f in frags] == ["A", "A", "B", "B"]
    assert all(f.n_palabras == 75 for f in frags)
    # el segundo fragmento de A empieza 25 palabras antes del final y repite 50 del primero
    assert frags[1].texto.split()[0] == "a25"
    assert frags[3].texto.split()[-1] == "b79"


def test_seccion_corta_se_une_a_la_siguiente():
    palabras = [Palabra("t", "Título corto", None) for _ in range(5)]
    palabras += [Palabra("x", "Larga", None) for _ in range(40)]
    frags = trocear(palabras, ventana=75, paso=60, minimo=25)
    assert len(frags) == 1 and frags[0].n_palabras == 45
    assert frags[0].seccion == "Larga"
