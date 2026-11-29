"""Orquestador: decide qué evidencias necesita una pregunta y de dónde salen.

Pasos, todos deterministas (sin LLM):
    1. Entidades: territorios (tabla de alias) y periodos (años, décadas, periodos con nombre).
    2. Documentos: recuperación semántica con diversidad y umbral.
    3. Indicadores: búsqueda en las fichas y filtro de cobertura con SQL; se
       elige el candidato relevante que tenga datos para todos los territorios
       y la mayor parte de los años pedidos.
    4. Tipo de pregunta: texto, números, mixta o sin evidencia.

El plan guarda también los motivos de cada decisión, para poder explicar en
la demo por qué el sistema respondió (o se abstuvo) como lo hizo.
"""

import re
import sqlite3
from dataclasses import dataclass, field

from .embeddings import RAIZ, leer_config
from .entidades import cargar_alias, periodos, territorios
from .texto import clave

SERIES = RAIZ / "data" / "processed" / "economia.db"

PISTAS_EXPLICATIVAS = re.compile(
    r"\b(por que|causas?|factores|consecuencias|politicas?|que fue|que fueron|que significo|"
    r"como cambio|explica\w*|relacion|diferencias?|papel|impacto|efectos?|medidas|como afecto|"
    r"que paso|why|how did|what caused)\b")
PISTAS_CUANTITATIVAS = re.compile(
    r"\b(cuanto|cuanta|cuantos|cuantas|cual fue|cual era|cual es|que tasa|evoluciono|evolucion|"
    r"crecio|crecimiento|cayo|subio|bajo|nivel|cifras?|datos|compar\w*|frente a|porcentaje|tasa|"
    r"how much|what was)\b")


@dataclass
class Serie:
    ficha: dict
    territorios: list          # un territorio por grupo de la pregunta
    cobertura: float           # años con dato / años pedidos (peor territorio)


@dataclass
class Plan:
    pregunta: str
    grupos_territorio: list
    intervalos: list
    origen_periodo: str | None
    documentos: object = None
    candidatos: list = field(default_factory=list)
    serie: Serie | None = None
    tipo: str = "sin_evidencia"
    motivos: list = field(default_factory=list)


class Orquestador:
    def __init__(self, recuperador=None, buscador_indicadores=None, ruta_series=SERIES):
        from .fichas import BuscadorIndicadores
        from .recuperacion import Recuperador

        self.recuperador = recuperador or Recuperador()
        self.indicadores = buscador_indicadores or BuscadorIndicadores()
        self.parametros = leer_config()["busqueda"]
        self.alias = cargar_alias(ruta_series)
        self.con = sqlite3.connect(f"file:{ruta_series}?mode=ro", uri=True, check_same_thread=False)

    # ── cobertura ──────────────────────────────────────────────────────────
    def anios_con_dato(self, indicador_id, territorio_id, intervalos):
        if not intervalos:
            n = self.con.execute("SELECT COUNT(*) FROM observaciones WHERE indicador_id=? AND territorio_id=?",
                                 (indicador_id, territorio_id)).fetchone()[0]
            return (1, 1) if n else (0, 1)
        pedidos = {a for d, h in intervalos for a in range(d, h + 1)}
        filtro = " OR ".join("anio BETWEEN ? AND ?" for _ in intervalos)
        con_dato = {a for (a,) in self.con.execute(
            f"SELECT DISTINCT anio FROM observaciones WHERE indicador_id=? AND territorio_id=? AND ({filtro})",
            [indicador_id, territorio_id, *[x for i in intervalos for x in i]])}
        return len(con_dato & pedidos), len(pedidos)

    def resolver(self, ficha, grupos, intervalos):
        """Para cada grupo, la alternativa con más años cubiertos. None si algún grupo no tiene datos."""
        if not grupos:
            if ficha["n_territorios"] == 1:
                grupos = [[ficha["territorios"][0]["id"]]]   # p. ej. FRED: siempre Estados Unidos
            elif self.anios_con_dato(ficha["indicador_id"], "WLD", intervalos)[0]:
                grupos = [["WLD"]]                            # sin país: se asume el mundo
            else:
                return None
        elegidos, coberturas = [], []
        for grupo in grupos:
            mejor = max(((t, *self.anios_con_dato(ficha["indicador_id"], t, intervalos)) for t in grupo),
                        key=lambda x: x[1])
            if mejor[1] == 0:
                return None
            elegidos.append(mejor[0])
            coberturas.append(mejor[1] / mejor[2])
        return Serie(ficha, elegidos, min(coberturas))

    def relevantes(self, candidatos):
        """Candidatos cerca del mejor, más sus «hermanos» de otras fuentes.

        Solo cuentan los que pasan el umbral y quedan a menos de `margen_ficha`
        del mejor: si el paro de Eurostat no cubre los años, se prueba el paro
        del Banco Mundial (mismo concepto), pero no se salta al PIB. Dos fichas
        son hermanas si comparten la lista de sinónimos.
        """
        p = self.parametros
        if not candidatos or candidatos[0]["puntuacion"] < p["umbral_ficha"]:
            return []
        corte = max(p["umbral_ficha"], candidatos[0]["puntuacion"] - p["margen_ficha"])
        elegidos = [c for c in candidatos if c["puntuacion"] >= corte]
        vistos = {c["indicador_id"] for c in elegidos}
        for c in list(elegidos):
            for f in self.indicadores.fichas:
                if f["indicador_id"] not in vistos and f["sinonimos"] == c["sinonimos"]:
                    elegidos.append({**f, "puntuacion": c["puntuacion"]})
                    vistos.add(f["indicador_id"])
        return elegidos

    # ── plan ───────────────────────────────────────────────────────────────
    def planificar(self, pregunta):
        p = self.parametros
        intervalos, origen = periodos(pregunta)
        plan = Plan(pregunta, territorios(pregunta, self.alias), intervalos, origen)
        texto = clave(pregunta)
        m = plan.motivos

        m.append(f"Territorios: {plan.grupos_territorio or 'ninguno'} · periodo: "
                 f"{intervalos or 'ninguno'}{f' ({origen})' if origen else ''}")

        plan.documentos = self.recuperador.recuperar(pregunta)
        m.append(f"Documentos: mejor puntuación {plan.documentos.mejor_puntuacion:.2f} "
                 f"({'supera' if plan.documentos.suficiente else 'no llega a'} el umbral {p['umbral_evidencia']:.2f})")

        plan.candidatos = self.indicadores.buscar(pregunta, p["candidatos_ficha"])
        relevantes = self.relevantes(plan.candidatos)
        cuantitativa = bool(relevantes) and (PISTAS_CUANTITATIVAS.search(texto) or origen == "explicito")
        explicativa = bool(PISTAS_EXPLICATIVAS.search(texto))

        if cuantitativa:
            opciones = []
            for orden, ficha in enumerate(relevantes):
                serie = self.resolver(ficha, plan.grupos_territorio, intervalos)
                if serie:
                    opciones.append((serie.cobertura == 1, serie.cobertura, -orden, serie))
                else:
                    m.append(f"Descartado {ficha['indicador_id']}: sin datos para esos territorios y años")
            if opciones:
                plan.serie = max(opciones, key=lambda o: o[:3])[3]
                m.append(f"Serie elegida: {plan.serie.ficha['indicador_id']} para {plan.serie.territorios} "
                         f"(cobertura {plan.serie.cobertura:.0%}, puntuación {plan.serie.ficha['puntuacion']:.2f})")
            if plan.serie and not plan.grupos_territorio and plan.serie.territorios == ["WLD"]:
                m.append("La pregunta no dice país: se usan datos mundiales")
        else:
            m.append("No parece pedir cifras (ninguna ficha relevante o sin pistas cuantitativas)")

        hay_texto = plan.documentos.suficiente
        if plan.serie and hay_texto and explicativa:
            plan.tipo = "mixta"
        elif plan.serie:
            plan.tipo = "numeros"
        elif cuantitativa and not explicativa:
            plan.tipo = "sin_evidencia"
            m.append("Pide cifras que las series no cubren: abstención numérica")
        elif hay_texto:
            plan.tipo = "texto"
        m.append(f"Tipo: {plan.tipo}")
        return plan
