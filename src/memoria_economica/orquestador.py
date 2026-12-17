"""Orquestador: decide qué evidencias necesita una pregunta y de dónde salen.

Pasos, todos deterministas (sin LLM):
    1. Entidades: territorios (tabla de alias) y periodos (años, décadas, periodos con nombre).
    2. Documentos: recuperación semántica con diversidad y umbral.
    3. Indicadores: búsqueda en las fichas y filtro de cobertura con SQL; se
       elige el candidato relevante que tenga datos para todos los territorios
       y la mayor parte de los años pedidos.
    4. Contraste: otras fuentes del mismo concepto con datos para esos
       territorios y años (Eurostat, Banco Mundial, JST), para detectar
       discrepancias en lugar de quedarse con una sin decirlo.
    5. Tipo de pregunta: texto, números, mixta o sin evidencia.

El plan guarda también los motivos de cada decisión, para poder explicar en
la demo por qué el sistema respondió (o se abstuvo) como lo hizo.
"""

import re
from collections import Counter
import sqlite3
from dataclasses import dataclass, field

from .embeddings import RAIZ, leer_config
from .entidades import (ANIO, GENTILICIOS, PERIODOS_CON_NOMBRE, REGIONES, TERRITORIOS_DESAPARECIDOS, ULTIMO_ANIO, acontecimiento, cargar_alias,
                        mandatos, periodos, territorios)
from .texto import clave

SERIES = RAIZ / "data" / "processed" / "economia.db"
# Series de larga duración que sirven de respaldo cuando las modernas no llegan tan atrás.
SERIES_HISTORICAS = ("jst:", "maddison:")

PISTAS_EXPLICATIVAS = re.compile(
    r"\b(por que|causas?|factores|consecuencias|politicas?|que fue|que fueron|que significo|"
    r"como cambio|explica\w*|relacion|diferencias?|papel|impacto|efectos?|medidas|como afecto|"
    r"influy\w*|influencia|gestion\w*|error|acierto|funciono|fracas\w*|exito|sirvio|"
    r"que paso|why|how did|what caused)\b")
PISTAS_CUANTITATIVAS = re.compile(
    r"\b(cuanto|cuanta|cuantos|cuantas|cual fue|cual era|cual es|que tasa|evoluciono|evolucion|"
    r"crecio|crecimiento|cayo|subio|bajo|nivel|cifras?|datos|compar\w*|frente a|porcentaje|tasa|"
    r"cuando ha|cuando hubo|en que anos|cuantas veces|exportaba|importaba|"
    r"how much|what was)\b")


@dataclass
class Serie:
    ficha: dict
    territorios: list          # un territorio por grupo de la pregunta (los que tienen datos)
    cobertura: float           # años con dato / años pedidos (peor territorio)
    faltan: list = field(default_factory=list)   # grupos de la pregunta sin datos en esta serie


@dataclass
class Plan:
    pregunta: str
    grupos_territorio: list
    intervalos: list
    origen_periodo: str | None
    documentos: object = None
    candidatos: list = field(default_factory=list)
    serie: Serie | None = None
    contraste: list = field(default_factory=list)          # series de otras fuentes del mismo concepto
    notas_territorio: list = field(default_factory=list)   # cómo se interpretó «Europa», «Asia»…
    apoyos_periodo: list = field(default_factory=list)     # fragmentos de los que sale el año del acontecimiento
    nota_periodo: str | None = None
    tipo: str = "sin_evidencia"
    motivos: list = field(default_factory=list)


# Preguntas que comparan o relacionan varias cosas: se busca por cada parte.
PISTAS_COMPARATIVAS = re.compile(
    r"\b(compar\w*|en comun|se parecen|parecid\w*|diferenci\w*|frente a|versus|vs|peor|mejor|antes|"
    r"relacion\w*|ambas|ambos|tanto)\b")
VACIAS_TEMA = set("""que cual cuales como cuando donde quien la el los las lo de del en y o u a al con por para entre
un una unos unas se su sus es fue fueron hubo hay era eran tienen tiene tuvo tuvieron comun compara comparar
comparacion parecen parecido parecidos diferencias diferencia diferencian frente versus vs peor mejor antes
relacion hubo ano anos ese esa este esta pais paises""".split())
# Qué se mira cuando la pregunta habla de «la economía» de un país en torno a un acontecimiento
INDICADORES_ECONOMIA = ("wb:NY.GDP.MKTP.KD.ZG", "eurostat:nama_10_gdp:CLV_PCH_PRE", "maddison:gdppc")
PISTAS_EFECTO = re.compile(r"\b(impacto|efectos?|afect\w*|consecuencias?|repercu\w*)\b")
NUCLEOS_GENERICOS = {"crisi", "guerr", "caida", "accid", "atent", "revol", "entra", "salid", "reuni", "indep", "golpe",
                     "embar", "bloqu", "plan", "acuer", "trata", "pacto", "refor", "ley", "cumbr", "confe", "crac",
                     "quieb", "invas", "desas", "disol", "econo", "lanza", "firma"}
GENERICAS_EVENTO = set("""consecuencias consecuencia economia economica economico economicas economicos
impacto impactos efecto efectos afecto afectaron afectado repercusion repercusiones tuvo tuvieron sobre en
pib inflacion paro desempleo crecimiento deuda""".split())
INSTRUCCIONES_FECHA = ("Lees fragmentos de documentos de historia económica y dices en qué año ocurrió un acontecimiento. "
                       "Usa solo lo que dicen los fragmentos, no tu propio conocimiento. Responde solo con JSON.")
PALABRAS_VACIAS = {"cuando", "entro", "durante", "despues", "antes", "donde", "hubo", "tenia", "estaba"}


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
        """Para cada grupo, la alternativa con más años cubiertos. None si ningún grupo tiene datos.

        Si solo algunos tienen datos, la serie se queda con esos y apunta los que faltan: «Cuba y
        Estados Unidos en 1962» da las cifras de Estados Unidos aunque Cuba no esté en la serie.
        """
        if not grupos:
            if ficha["n_territorios"] == 1:
                grupos = [[ficha["territorios"][0]["id"]]]   # p. ej. FRED: siempre Estados Unidos
            elif self.anios_con_dato(ficha["indicador_id"], "WLD", intervalos)[0]:
                grupos = [["WLD"]]                            # sin país: se asume el mundo
            else:
                return None
        elegidos, coberturas, faltan = [], [], []
        for grupo in grupos:
            mejor = max(((t, *self.anios_con_dato(ficha["indicador_id"], t, intervalos)) for t in grupo),
                        key=lambda x: x[1])
            if mejor[1] == 0:
                faltan.append(grupo)
                continue
            elegidos.append(mejor[0])
            coberturas.append(mejor[1] / mejor[2])
        if not elegidos:
            return None
        return Serie(ficha, elegidos, min(coberturas), faltan)

    def relevantes(self, candidatos):
        """Candidatos cerca del mejor, más sus «hermanos» de otras fuentes.

        Solo cuentan los que pasan el umbral y quedan a menos de `margen_ficha`
        del mejor: si el paro de Eurostat no cubre los años, se prueba el paro
        del Banco Mundial (mismo concepto), pero no se salta al PIB. Dos fichas
        son hermanas si comparten la lista de sinónimos. Las series históricas
        (JST, Maddison) van al final: a igual cobertura gana la moderna, y la
        histórica solo se elige si las modernas no cubren el periodo.
        """
        p = self.parametros
        if not candidatos or candidatos[0]["puntuacion"] < p["umbral_ficha"]:
            return []
        corte = max(p["umbral_ficha"], candidatos[0]["puntuacion"] - p["margen_ficha"])
        elegidos = [c for c in candidatos if c["puntuacion"] >= corte]
        vistos = {c["indicador_id"] for c in elegidos}
        hermanas = []
        for c in list(elegidos):
            for f in self.indicadores.fichas:
                if f["indicador_id"] not in vistos and f["sinonimos"] == c["sinonimos"]:
                    hermanas.append({**f, "puntuacion": c["puntuacion"]})
                    vistos.add(f["indicador_id"])
        # Cada hermana hereda la puntuación de la ficha que la trajo y va justo detrás de ella
        # (orden estable), no al final: si Eurostat no tiene «Mundo», el Banco Mundial del mismo
        # concepto debe probarse antes que una ficha de otro concepto con menos puntuación.
        return sorted(elegidos + hermanas,
                      key=lambda f: (f["indicador_id"].startswith(SERIES_HISTORICAS), -f["puntuacion"]))

    @staticmethod
    def interpretaciones(texto, grupos):
        """Notas que explican cómo se tradujo una región de la pregunta («Europa», «Asia») a territorios."""
        from .calculo import leer_agregados

        notas = []
        ids_pedidos = {t for g in grupos for t in g}
        for palabra, nota in leer_agregados()["interpretaciones"].items():
            ids_region = {t for g in REGIONES.get(palabra, []) for t in g}
            if ids_region & ids_pedidos and re.search(rf"\b{palabra[:5]}", texto):
                notas.append(nota)
        return notas

    def recuperar_por_partes(self, pregunta, grupos, intervalos):
        """Una búsqueda por cada parte de una pregunta comparativa, intercaladas con la búsqueda entera.

        «¿Qué tienen en común la crisis de 1929 y la de 2008?» con una sola búsqueda trae trozos
        de una de las dos crisis; buscando «crisis 1929» y «crisis 2008» por separado llegan las dos.
        Cada parte es el tema común de la pregunta más lo que la distingue (un año, un país).
        """
        texto = clave(pregunta)
        partes = [f"{a}" if a == b else f"{a} {b}" for a, b in intervalos]
        nombres = [self.nombre_territorio(g[0]) for g in grupos]
        if len(intervalos) < 2 and len(grupos) < 2:
            return None
        if len(grupos) >= 2:
            partes = nombres if len(intervalos) < 2 else [f"{n} {p}" for n, p in zip(nombres, partes)] or nombres
        quitar = {clave(x) for n in nombres for x in n.split()} | {str(x) for i in intervalos for x in i}
        tema = " ".join(w for w in texto.split() if w not in VACIAS_TEMA and w not in quitar and not w.isdigit())
        entera = self.recuperador.recuperar(pregunta)
        listas = [entera.fragmentos] + [self.recuperador.recuperar(f"{tema} {parte}", k=3).fragmentos for parte in partes]
        juntos, vistos = [], set()
        for fila in zip(*[l + [None] * (5 - len(l)) for l in listas]):   # intercaladas: 1.º de cada lista, 2.º…
            for f in fila:
                if f and f["fragmento_id"] not in vistos and len(juntos) < 8:
                    juntos.append(f)
                    vistos.add(f["fragmento_id"])
        entera.fragmentos = juntos
        entera.mejor_puntuacion = max([entera.mejor_puntuacion] + [f["puntuacion"] for f in juntos])
        return entera, [f"{tema} {p}" for p in partes]

    def evento_por_tema(self, pregunta):
        """«¿Qué consecuencias tuvo chernobyl en la economía de la urss?» → «chernobyl».

        Si la pregunta es por efectos y no dice «el accidente de…» ni «el año de…», el acontecimiento
        es lo que queda al quitar las palabras corrientes, las de economía y los países. Solo se usa
        si quedan entre una y cuatro palabras; el año lo deciden después los documentos.
        """
        texto = f" {clave(pregunta)} "
        for alias_t in sorted((a for a in self.alias if len(a) > 3), key=len, reverse=True):
            if f" {alias_t} " in texto:
                texto = texto.replace(f" {alias_t} ", " ")
        quedan = [w for w in texto.split() if w not in VACIAS_TEMA and w not in GENERICAS_EVENTO
                  and w not in GENTILICIOS and not w.isdigit()]
        return " ".join(quedan) if 1 <= len(quedan) <= 4 else None

    def nombre_territorio(self, codigo):
        fila = self.con.execute("SELECT nombre FROM territorios WHERE territorio_id = ?", (codigo,)).fetchone()
        return (fila[0].split(",")[0] if fila else "")

    # ── el año de un acontecimiento, sacado de los documentos ─────────────
    def anio_segun_llm(self, evento, trozos, cliente):
        """Interpretación con el LLM: «¿en qué año ocurrió X según estos fragmentos?».

        El código no se fía: el año tiene que estar escrito en el fragmento que el LLM señala.
        Devuelve (año, [ese fragmento]) o (None, []).
        """
        from .interpretacion import leer_json

        trozos = sorted(trozos, key=lambda f: -f["puntuacion"])[:8]
        if not trozos:
            return None, []
        lista = "\n\n".join(f"[{n}] {f['titulo']}\n{f['texto'][:700]}" for n, f in enumerate(trozos, start=1))
        mensaje = (f"ACONTECIMIENTO: {evento}\n\nFRAGMENTOS:\n{lista}\n\n"
                   'Responde solo con JSON: {"desde": año en que ocurrió, "hasta": año en que terminó si duró varios '
                   'años (si no, el mismo), "fragmento": número del fragmento donde está escrito «desde»}. '
                   'Si los fragmentos no dicen cuándo ocurrió, {"desde": null}.')
        self.fin_acontecimiento = None
        try:
            datos = leer_json(cliente.completar(INSTRUCCIONES_FECHA, mensaje))
            desde, n = int(datos.get("desde")), int(datos.get("fragmento"))
            hasta = int(datos.get("hasta") or desde)
        except Exception:
            return None, []
        if not (1 <= n <= len(trozos) and str(desde) in trozos[n - 1]["texto"]):
            return None, []
        # el final solo cuenta si también está escrito en algún fragmento y tiene sentido
        if desde < hasta <= desde + 30 and any(str(hasta) in f["texto"] for f in trozos):
            self.fin_acontecimiento = hasta
        return desde, [trozos[n - 1]]

    def anio_de_acontecimiento(self, evento, sujetos=(), cliente=None):
        """(año, fragmentos que lo dicen) para «Chernóbil», «la quiebra de Lehman Brothers»…, o (None, []).

        Primer salto de una pregunta de relacionar: se buscan fragmentos que nombren el
        acontecimiento y se cuentan los años que aparecen en las frases que lo nombran.
        Gana el año con más apoyo (dos fragmentos, o uno muy parecido a la búsqueda).
        `sujetos` son los países de la pregunta: «el año en que China entró en la OMC» no es
        el año en que se fundó la OMC, así que las frases que nombran a China pesan el doble.
        Como un fragmento solo cuenta si nombra el acontecimiento, el umbral de similitud puede
        ser bajo (una sola palabra, «Chernóbil», da similitudes de 0,5).
        """
        palabras = re.findall(r"[^\W\d_]+", evento)
        propios = [clave(w)[:6] for w in palabras[1:] + palabras[:1] if w[:1].isupper() and len(w) > 2]
        comunes = [clave(w)[:6] for w in palabras if len(w) >= 4 and clave(w) not in PALABRAS_VACIAS]
        terminos = propios or comunes
        # lo que distingue el acontecimiento: fuera las palabras genéricas («guerra», «crisis», «acuerdo»)
        # y los países de la pregunta; «guerra de las Malvinas en Argentina» se busca por «malvinas»
        paises = [clave(x)[:5] for x in sujetos if x]
        especificos = [t for t in terminos if t[:5] not in NUCLEOS_GENERICOS
                       and not any(t.startswith(p) or p.startswith(t[:5]) for p in paises)]
        terminos = especificos or terminos
        if not terminos:
            return None, []
        consulta = " ".join([*[x for x in sujetos if x], evento])      # «China entró en la OMC»
        sujetos = [clave(x)[:5] for x in sujetos if x]
        # «Thatcher llegó al poder»: de «1979–1990» cuenta el principio; «dejó el poder», el final
        comienzo = bool(re.search(r"\b(lleg|entr|empez|comenz|inici|asumi|accedi|elegid|nombrad|fund|cre[oó])", clave(evento)))
        final = bool(re.search(r"\b(dej|termin|acab|sali|dimiti|cay)", clave(evento)))
        def nombra(texto_c, t):
            # las palabras cortas («euro») tienen que ir enteras: si no, «euro» encuentra «europea»
            return re.search(rf"\b{t}\b", texto_c) if len(t) < 5 else t in texto_c

        frase_evento = re.sub(r"^(el|la|los|las) ", "", clave(evento))
        votos, apoyos = Counter(), {}
        nombran = [f for f in self.recuperador.buscador.buscar(consulta, 30)
                   if f["puntuacion"] >= 0.4 and any(nombra(clave(f["texto"]), t) for t in terminos)]
        self.ultimos_trozos_evento = nombran                     # para preguntar al LLM (interpretación)
        for f in nombran:
            texto_f = clave(f["texto"])
            # el trozo que nombra el acontecimiento entero («crisis de los misiles») vale para todo el trozo
            if len(frase_evento.split()) >= 2 and frase_evento in texto_f:
                for a in set(re.findall(rf"\b{ANIO}\b", f["texto"])):
                    votos[int(a)] += f["puntuacion"]
                    apoyos.setdefault(int(a), [])
                    if f not in apoyos[int(a)]:
                        apoyos[int(a)].append(f)
            for frase in re.split(r"(?<=[.;:])\s+", f["texto"]):
                frase_c = clave(frase)
                if any(nombra(frase_c, t) for t in terminos):
                    peso = f["puntuacion"] * (2 if any(su in frase_c for su in sujetos) else 1)
                    anios = set(re.findall(rf"\b{ANIO}\b", frase))
                    for ini, fin in re.findall(rf"\b{ANIO}\s*[-–]\s*{ANIO}\b", frase):
                        if comienzo:
                            anios.discard(fin)
                        elif final:
                            anios.discard(ini)
                    for a in anios:
                        votos[int(a)] += peso
                        apoyos.setdefault(int(a), [])
                        if f not in apoyos[int(a)]:
                            apoyos[int(a)].append(f)
        if cliente is not None:
            # con LLM, la interpretación la hace él y el código la comprueba; las reglas quedan de respaldo
            anio_llm, apoyo_llm = self.anio_segun_llm(evento, nombran, cliente)
            if anio_llm:
                otros = [f for f in apoyos.get(anio_llm, []) if f is not apoyo_llm[0]]
                return anio_llm, (apoyo_llm + otros)[:2]
        if not votos:
            return None, []
        anio, peso = votos.most_common(1)[0]
        if len(apoyos[anio]) >= 2 or peso >= 0.7:
            return anio, sorted(apoyos[anio], key=lambda f: -f["puntuacion"])[:2]
        return None, []

    # ── plan ───────────────────────────────────────────────────────────────
    def planificar(self, pregunta, cliente=None):
        p = self.parametros
        intervalos, origen = periodos(pregunta)
        grupos = territorios(pregunta, self.alias)
        evento, apoyos = None, []
        if not intervalos:
            # primero el acontecimiento («el año de Chernóbil»): fecha la pregunta mejor que nada
            evento = acontecimiento(pregunta) or (self.evento_por_tema(pregunta)
                                                  if PISTAS_EFECTO.search(clave(pregunta)) else None)
            if evento:
                nombres = [self.nombre_territorio(g[0]) for g in grupos]
                anio, apoyos = self.anio_de_acontecimiento(evento, nombres, cliente)
                if anio:
                    # si pregunta por los efectos, se miran el año anterior y los tres siguientes al final;
                    # un acontecimiento de varios años («la guerra de Vietnam») cubre todo su periodo
                    fin = getattr(self, "fin_acontecimiento", None) if cliente is not None else None
                    efecto = PISTAS_EFECTO.search(clave(pregunta))
                    hasta = fin or anio
                    intervalos, origen = [(anio - 1, hasta + 3) if efecto else (anio, hasta)], "acontecimiento"
        desaparecidos = [TERRITORIOS_DESAPARECIDOS[t] for g in grupos for t in g if t in TERRITORIOS_DESAPARECIDOS]
        if not intervalos and desaparecidos:
            # «¿Último PIB de la URSS antes de disolverse?»: los diez años antes de que desapareciera
            nombre, fin = desaparecidos[0]
            intervalos, origen = [(fin - 9, fin)], "desaparecido"
        plan = Plan(pregunta, grupos, intervalos, origen)
        texto = clave(pregunta)
        m = plan.motivos
        if origen == "acontecimiento":
            plan.apoyos_periodo = apoyos
            fin_evento = getattr(self, "fin_acontecimiento", None) if cliente is not None else None
            anio_evento = anio if not fin_evento else f"{anio}–{fin_evento}"
            plan.nota_periodo = (f"La pregunta no da el año: «{evento}» se fecha en {anio_evento} según los "
                                 f"documentos «{apoyos[0]['titulo']}»" + (f" y «{apoyos[1]['titulo']}»" if len(apoyos) > 1 else ""))
            if intervalos[0][1] > intervalos[0][0]:
                plan.nota_periodo += (f"; para ver su efecto, las cifras van de {intervalos[0][0]} (el año anterior) "
                                      f"a {intervalos[0][1]}")
            m.append(plan.nota_periodo)
        elif evento:
            m.append(f"La pregunta se refiere a «{evento}», pero los documentos no permiten fecharlo con seguridad")
        if origen == "desaparecido":
            plan.notas_territorio.append(f"Sin años en la pregunta: se usan los diez últimos de {nombre}, "
                                         f"que dejó de existir en {fin}")

        m.append(f"Territorios: {plan.grupos_territorio or 'ninguno'} · periodo: "
                 f"{intervalos or 'ninguno'}{f' ({origen})' if origen else ''}")
        if origen == "mandato":
            # «¿Cómo influyó Zapatero en el PIB?»: el nombre da el periodo y, si no se dice, el país.
            for mandato in mandatos(pregunta):
                if not any(mandato["territorio"] in g for g in plan.grupos_territorio):
                    if not plan.grupos_territorio or len(mandatos(pregunta)) > 1:
                        plan.grupos_territorio.append(["EA20", "EMU"] if mandato["territorio"] == "EA20" else [mandato["territorio"]])
                anios = ", ".join(f"{a}–{b}" for a, b in mandato["intervalos"])
                plan.notas_territorio.append(
                    f"Periodo deducido del nombre: {mandato['persona']}, {mandato['cargo']} ({mandato['fechas']}); "
                    f"se usan los años {anios}, incluidos los años en que empezó y terminó el mandato")
            m.append(f"Territorios tras los mandatos: {plan.grupos_territorio}")
        plan.notas_territorio += self.interpretaciones(texto, plan.grupos_territorio)
        m += plan.notas_territorio

        por_partes = (self.recuperar_por_partes(pregunta, plan.grupos_territorio, intervalos)
                      if PISTAS_COMPARATIVAS.search(texto) else None)
        if por_partes:
            plan.documentos, consultas = por_partes
            m.append("Pregunta comparativa: una búsqueda por cada parte (" + "; ".join(f"«{c}»" for c in consultas) + ")")
        else:
            plan.documentos = self.recuperador.recuperar(pregunta)
        nombre_evento = evento if origen == "acontecimiento" else next(
            (n for n in PERIODOS_CON_NOMBRE if origen == "nombrado" and n in texto), None)
        if nombre_evento:
            # «¿Cómo afectó la reunificación alemana a la inflación?»: buscar también el acontecimiento
            # solo, para que «inflación» no traiga la hiperinflación de 1923 en su lugar
            propios = self.recuperador.recuperar(nombre_evento, k=3).fragmentos
            vistos = {f["fragmento_id"] for f in plan.documentos.fragmentos}
            nuevos = [f for f in propios if f["fragmento_id"] not in vistos]
            plan.documentos.fragmentos = (nuevos + plan.documentos.fragmentos)[:8]
            plan.documentos.mejor_puntuacion = max([plan.documentos.mejor_puntuacion] + [f["puntuacion"] for f in nuevos])
            if nuevos:
                m.append(f"Búsqueda añadida con el acontecimiento: «{nombre_evento}» ({len(nuevos)} fragmentos)")
        for f in reversed(plan.apoyos_periodo):        # el fragmento que fecha el acontecimiento va primero
            if f["fragmento_id"] not in {x["fragmento_id"] for x in plan.documentos.fragmentos}:
                plan.documentos.fragmentos.insert(0, f)
        m.append(f"Documentos: mejor puntuación {plan.documentos.mejor_puntuacion:.2f} "
                 f"({'supera' if plan.documentos.suficiente else 'no llega a'} el umbral {p['umbral_evidencia']:.2f})")

        plan.candidatos = self.indicadores.buscar(pregunta, p["candidatos_ficha"])
        relevantes = self.relevantes(plan.candidatos)
        if not relevantes and origen == "acontecimiento" and re.search(r"\becono", texto):
            # «¿Cómo afectó la caída del muro a la economía de Alemania?»: «la economía» no se parece a ningún
            # indicador concreto; se mira el crecimiento del PIB (y, antes de 1960, el PIB por habitante de Maddison)
            por_id = {f["indicador_id"]: f for f in self.indicadores.fichas}
            relevantes = [{**por_id[i], "puntuacion": 0} for i in INDICADORES_ECONOMIA if i in por_id]
            if relevantes:
                m.append("«La economía» sin indicador concreto: se usan el crecimiento del PIB y el PIB por habitante")
        cuantitativa = bool(relevantes) and (PISTAS_CUANTITATIVAS.search(texto)
                                            or origen in ("explicito", "mandato", "acontecimiento"))
        comparativa = bool(PISTAS_COMPARATIVAS.search(texto))
        # comparar o relacionar pide explicar, aunque la pregunta traiga años o países
        explicativa = bool(PISTAS_EXPLICATIVAS.search(texto)) or comparativa or origen == "acontecimiento"

        if cuantitativa:
            opciones = []
            # Las preguntas por años se responden con series anuales: a igual cobertura, una trimestral
            # o mensual solo gana si la pregunta la pide («¿Cuánto cayó el PIB de Grecia entre 2008 y
            # 2013?» elegía la variación trimestral y el LLM no podía dar la caída del periodo).
            pide_subanual = bool(re.search(r"trimestr|mensual|\bmes(es)?\b", texto))
            for orden, ficha in enumerate(relevantes):
                serie = self.resolver(ficha, plan.grupos_territorio, intervalos)
                if serie:
                    frecuencia_ok = pide_subanual or ficha.get("frecuencia", "anual") == "anual"
                    # desempate: la palabra principal del nombre está en la pregunta («exportaciones» frente a
                    # «comercio exterior», que también habla de exportaciones)
                    principal = clave(ficha.get("nombre", "")).split()
                    nombrada = bool(principal) and len(principal[0]) >= 5 and principal[0][:6] in texto
                    opciones.append((not serie.faltan, serie.cobertura == 1, serie.cobertura, frecuencia_ok,
                                     nombrada, -orden, serie))
                else:
                    m.append(f"Descartado {ficha['indicador_id']}: sin datos para esos territorios y años")
            if opciones:
                plan.serie = max(opciones, key=lambda o: o[:6])[6]
                m.append(f"Serie elegida: {plan.serie.ficha['indicador_id']} para {plan.serie.territorios} "
                         f"(cobertura {plan.serie.cobertura:.0%}, puntuación {plan.serie.ficha['puntuacion']:.2f})")
                elegida = plan.serie.ficha
                plan.contraste = [o[6] for o in opciones if o[6] is not plan.serie
                                  and o[6].ficha["sinonimos"] == elegida["sinonimos"]
                                  and o[6].ficha.get("medida") == elegida.get("medida")]
                if plan.serie.faltan:
                    nombres_faltan = ", ".join(self.nombre_territorio(g[0]) for g in plan.serie.faltan)
                    plan.notas_territorio.append(f"Sin datos de {nombres_faltan} en esta serie para esos años")
                    m.append(plan.notas_territorio[-1])
                if plan.contraste:
                    m.append("Contraste con otras fuentes del mismo concepto: "
                             + ", ".join(f"{s.ficha['indicador_id']} (cobertura {s.cobertura:.0%})" for s in plan.contraste))
            if plan.serie and not plan.grupos_territorio and plan.serie.territorios == ["WLD"]:
                m.append("La pregunta no dice país: se usan datos mundiales")
        else:
            m.append("No parece pedir cifras (ninguna ficha relevante o sin pistas cuantitativas)")

        hay_texto = plan.documentos.suficiente
        pide_cifras = bool(PISTAS_CUANTITATIVAS.search(texto))
        futuro = [a for a, _ in intervalos if a > ULTIMO_ANIO]
        if futuro:
            plan.tipo = "sin_evidencia"
            m.append(f"Pregunta por el futuro ({futuro[0]}): el archivo llega hasta {ULTIMO_ANIO} y no hace previsiones")
        elif plan.serie and hay_texto and explicativa:
            plan.tipo = "mixta"
        elif plan.serie:
            plan.tipo = "numeros"
        elif cuantitativa and not explicativa and (pide_cifras or not hay_texto):
            plan.tipo = "sin_evidencia"
            m.append("Pide cifras que las series no cubren: abstención numérica")
        elif hay_texto:
            # Sin serie que cubra el periodo, pero la pregunta no pide cifras de forma explícita
            # (solo menciona un periodo, como «los años ochenta»): responden los documentos.
            if cuantitativa:
                m.append("Ninguna serie cubre el periodo, pero no pide cifras explícitamente: se responde con los documentos")
            plan.tipo = "texto"
        m.append(f"Tipo: {plan.tipo}")
        return plan
