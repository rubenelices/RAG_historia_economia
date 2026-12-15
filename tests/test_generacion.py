import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memoria_economica.generacion import ABSTENCION, INSTRUCCIONES, construir  # noqa: E402
from memoria_economica.interpretacion import leer_json, validar  # noqa: E402
from memoria_economica.verificacion import verificar  # noqa: E402

FRAGMENTOS = [
    {"documento_id": "bde", "titulo": "Informe sobre la crisis", "url": "u1", "fecha": "2017",
     "texto": "La tasa de paro pasó del 8,2 % en 2007 al 26,1 % en 2013.", "pagina_inicio": 30, "pagina_fin": 31},
    {"documento_id": "wiki", "titulo": "Gran Recesión", "url": "u2", "fecha": None,
     "texto": "La crisis comenzó en 2007 en Estados Unidos.", "seccion": "Origen"},
]
CIFRAS = "España (ESP):\n  2008: 11,3 · 2013: 26,1\n  Variación 2008–2013: 14,8 puntos porcentuales"


def test_las_instrucciones_obligan_a_citar_y_a_abstenerse_literalmente():
    assert ABSTENCION in INSTRUCCIONES
    assert "[C]" in INSTRUCCIONES and "No calcules" in INSTRUCCIONES


def test_el_paquete_numera_las_fuentes_con_su_lugar_y_anade_las_cifras():
    p = construir("¿Cómo evolucionó el paro?", FRAGMENTOS, CIFRAS, "mixta")
    assert "[1] Informe sobre la crisis (2017) · pp. 30-31" in p.mensaje
    assert "[2] Gran Recesión · Origen" in p.mensaje
    assert "CIFRAS [C]" in p.mensaje and p.con_cifras
    assert [f["n"] for f in p.fuentes] == [1, 2]
    assert p.tokens_aproximados > 100


def test_verificar_acepta_cifras_redondeadas_y_citas_validas():
    p = construir("¿Paro?", FRAGMENTOS, CIFRAS)
    v = verificar("El paro subió 14,8 puntos entre 2008 y 2013 [C], desde el 8,2 % de 2007 [1].", p)
    assert v.correcta and not v.cifras_sin_respaldo


def test_verificar_detecta_cifras_inventadas_y_citas_inexistentes():
    p = construir("¿Paro?", FRAGMENTOS)            # sin bloque de cifras: [C] no es válida
    v = verificar("El paro llegó al 27,5 % [C] según la OCDE [3].", p)
    assert v.cifras_sin_respaldo == ["27,5"]
    assert v.citas_invalidas == ["[C]", "[3]"]
    assert not v.correcta


def test_la_abstencion_literal_se_reconoce_y_la_parcial_no_cuenta_como_frase_sin_cita():
    p = construir("¿Paro en 1950?", FRAGMENTOS)
    assert verificar(ABSTENCION, p).abstencion
    v = verificar("La crisis comenzó en 2007 [2]. No dispongo de evidencia suficiente sobre el paro de 1950.", p, "¿Paro en 1950?")
    assert v.correcta and not v.frases_sin_cita


def test_leer_json_tolera_texto_alrededor_y_validar_trata_el_futuro_como_error():
    datos = leer_json('Aquí tienes:\n```json\n{"tipo": "numeros", "indicadores": [], "territorios": [], '
                      '"periodo": {"desde": 2090, "hasta": 2095}, "tema": "x", "consulta_ingles": "x"}\n```')
    i = validar(datos, set(), {})
    assert i.intervalos == [] and any("futuro" in e for e in i.errores)


def test_una_cifra_de_C_copiada_a_la_inglesa_no_se_da_por_buena():
    """Brasil 1990: [C] dice «2.948» (dos mil novecientos cuarenta y ocho) y el LLM escribió «2,948 %»."""
    from memoria_economica.generacion import construir
    from memoria_economica.verificacion import verificar
    p = construir("¿Cuál fue la inflación de Brasil en 1990?", [],
                  cifras_texto="Brasil (BRA):\n  1990: 2.948\n  Inicio 1990: 2.948 · fin 1990: 2.948")
    assert "punto separa los miles" in p.mensaje
    mal = verificar("La inflación de Brasil en 1990 fue del 2,948 % [C].", p, "¿...en 1990?")
    assert not mal.correcta and mal.cifras_sin_respaldo == ["2,948"]
    assert verificar("La inflación de Brasil en 1990 fue del 2.948 % [C].", p, "¿...en 1990?").correcta
    assert not verificar("La inflación fue del 2948.0 % en 1990 [C].", p, "¿...en 1990?").correcta
