"""Prueba rápida del LLM configurado: una sola pregunta, de punta a punta (gasta 1 petición).

Dice si hay clave, si respondió el LLM o el plan B (y por qué), cuánto tardó,
cuántos tokens gastó y si la respuesta superó la comprobación automática.

Uso:
    python eval/probar_llm.py ["pregunta"]
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from memoria_economica import llm  # noqa: E402
from memoria_economica.orquestador import Orquestador  # noqa: E402
from memoria_economica.respuesta import responder  # noqa: E402

PREGUNTA = "¿Cómo evolucionó el desempleo en España entre 2008 y 2015?"


def main():
    pregunta = sys.argv[1] if len(sys.argv) > 1 else PREGUNTA
    config = llm.leer_config()
    print(f"Modelo: {config.modelo} ({config.proveedor})")
    if not config.conectado:
        print(f"Sin clave: pon {config.variable_clave}=… en el fichero .env (ver .env.ejemplo).")
        return
    cliente = llm.cargar()
    r = responder(pregunta, Orquestador(), cliente)
    print(f"\nPregunta: {pregunta}\nTipo: {r.plan.tipo} · respondió: {r.modo} · tiempos: {r.milisegundos} ms")
    if cliente.ultimo_uso:
        print(f"Tokens: {cliente.ultimo_uso}")
    if r.aviso:
        print(f"Aviso: {r.aviso}")
    print(f"\n{r.respuesta}\n")
    if r.verificacion:
        print(f"Comprobación: {r.verificacion.resumen()}")


if __name__ == "__main__":
    main()
