// Página del proyecto: rellena las secciones con /api/proyecto y gestiona el modo presentación.

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 0) => new Intl.NumberFormat("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" }).format(v);
const TIPOS = { enciclopedico: "Enciclopedia", institucional: "Institucional", academico: "Académico", primario: "Fuente primaria" };
const IDIOMAS = { es: "Español", en: "Inglés" };
const EXTRACCION = { txt: "Texto o web", pdf: "PDF", ocr: "PDF escaneado (OCR)" };
const GRUPOS = { dentro: "Con respuesta", cercana: "Economía sin cobertura", fuera: "Ajenas al tema" };
const COLOR_GRUPO = { dentro: "var(--serie-1)", cercana: "var(--serie-2)", fuera: "var(--serie-4)" };

// ── roseta ──────────────────────────────────────────────────────────────────
// La marca es una guilloché: la roseta de líneas entrelazadas que se graba en billetes,
// bonos y acciones para que no se puedan falsificar. Es un hipotrocoide (la curva de un
// espirógrafo): un círculo de radio r rueda dentro de otro de radio R y un punto a distancia d
// de su centro dibuja la línea. Con R = 18 y r = 5 salen 18 pétalos en una sola línea continua.
function guilloche(grosor) {
  const R = 18, r = 5, d = 7, vueltas = 5, escala = 46 / (R - r + d);
  let camino = "";
  for (let k = 0; k <= 3000; k++) {
    const t = (k / 3000) * 2 * Math.PI * vueltas;
    const x = (R - r) * Math.cos(t) + d * Math.cos(((R - r) / r) * t);
    const y = (R - r) * Math.sin(t) - d * Math.sin(((R - r) / r) * t);
    camino += `${k ? "L" : "M"}${(x * escala).toFixed(2)} ${(y * escala).toFixed(2)}`;
  }
  return `<path d="${camino}" fill="none" stroke="currentColor" stroke-width="${grosor}" stroke-linejoin="round"/>`;
}
document.querySelectorAll("svg.roseta").forEach((svg) => { svg.innerHTML = guilloche(1.8); });

// ── índice de secciones ─────────────────────────────────────────────────────
const diapos = [...document.querySelectorAll(".diapo")];
$("#indice").innerHTML = diapos.map((d) => `<a href="#${d.id}">${esc(d.dataset.titulo)}</a>`).join("");
const observador = new IntersectionObserver((entradas) => {
  entradas.forEach((e) => {
    if (!e.isIntersecting) return;
    document.querySelectorAll("#indice a").forEach((a) => a.setAttribute("aria-current", String(a.hash === `#${e.target.id}`)));
    $("#contador").textContent = `${diapos.indexOf(e.target) + 1} / ${diapos.length}`;
  });
}, { rootMargin: "-45% 0px -50% 0px" });
diapos.forEach((d) => observador.observe(d));

// ── piezas reutilizables ───────────────────────────────────────────────────
function barras(filas, maximo, { aviso = false, formato = (v) => fmt(v) } = {}) {
  return filas.map(([etiqueta, valor]) => `
    <div class="barra-fila"><span>${esc(etiqueta)}</span>
      <div class="barra-pista${aviso ? " aviso" : ""}"><span style="width:${(valor / maximo) * 100}%"></span></div>
      <span class="valor">${formato(valor)}</span></div>`).join("");
}

function lineaHitos(hitos) {
  const svg = $("#linea-hitos");
  const W = 1000, izq = 210, der = 150, fila = 34, top = 10, inicio = 1900, fin = 2026;
  const H = top + hitos.length * fila + 30;
  const x = (a) => izq + ((a - inicio) / (fin - inicio)) * (W - izq - der);
  const maxFrag = Math.max(...hitos.map((h) => h.fragmentos));
  let s = `<g class="diag">`;
  for (let a = 1900; a <= 2020; a += 20) {
    s += `<line x1="${x(a)}" x2="${x(a)}" y1="${top}" y2="${top + hitos.length * fila}" class="eje" stroke-dasharray="2 4"/>`;
    s += `<text x="${x(a)}" y="${H - 8}" class="et">${a}</text>`;
  }
  hitos.forEach((h, i) => {
    const y = top + i * fila + fila / 2;
    const alto = 6 + (h.fragmentos / maxFrag) * 16;
    s += `<text x="${izq - 14}" y="${y + 4}" text-anchor="end" font-size="13">${esc(h.nombre)}</text>`;
    s += `<rect x="${x(h.desde)}" y="${y - alto / 2}" width="${Math.max(6, x(h.hasta) - x(h.desde))}" height="${alto}" rx="${Math.min(4, alto / 2)}" fill="var(--acento)" opacity=".85"><title>${esc(h.nombre)}: ${h.documentos} documentos, ${fmt(h.fragmentos)} fragmentos</title></rect>`;
    s += `<text x="${W - 4}" y="${y + 4}" text-anchor="end" font-size="12" fill="var(--texto-2)">${h.documentos} doc. · ${fmt(h.fragmentos)} frag.</text>`;
  });
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = s + "</g>";
}

function calibracion(puntos, umbral) {
  const svg = $("#calibracion");
  const W = 1000, izq = 200, der = 30, fila = 62, top = 16;
  const grupos = ["dentro", "cercana", "fuera"];
  const H = top + grupos.length * fila + 34;
  const x = (v) => izq + ((v - 0.1) / (1 - 0.1)) * (W - izq - der);
  let s = "";
  for (let v = 0.2; v <= 1.0001; v += 0.1) {
    s += `<line x1="${x(v)}" x2="${x(v)}" y1="${top}" y2="${top + grupos.length * fila}" stroke="var(--borde)"/>`;
    s += `<text x="${x(v)}" y="${H - 10}" text-anchor="middle">${fmt(v, 1)}</text>`;
  }
  grupos.forEach((g, i) => {
    const y = top + i * fila + fila / 2;
    const deGrupo = puntos.filter((p) => p.grupo === g);
    s += `<text x="${izq - 16}" y="${y - 2}" text-anchor="end" class="grupo">${GRUPOS[g]}</text>`;
    s += `<text x="${izq - 16}" y="${y + 15}" text-anchor="end">${deGrupo.length} preguntas</text>`;
    deGrupo.forEach((p, j) => {
      const salto = ((j * 7) % 5 - 2) * 5;   // reparte los puntos en vertical para que no se tapen
      s += `<circle cx="${x(p.puntuacion)}" cy="${y + salto}" r="6" fill="${COLOR_GRUPO[g]}" fill-opacity=".75" stroke="var(--panel)" stroke-width="1.5"><title>${esc(p.pregunta)} · ${fmt(p.puntuacion, 2)}</title></circle>`;
    });
  });
  s += `<line x1="${x(umbral)}" x2="${x(umbral)}" y1="${top - 6}" y2="${top + grupos.length * fila}" stroke="var(--texto)" stroke-width="2" stroke-dasharray="6 4"/>`;
  s += `<text x="${x(umbral) + 8}" y="${top + 6}" style="font-weight:600;fill:var(--texto)">umbral ${fmt(umbral, 2)}</text>`;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = s;
}

// ── relleno con los datos reales ───────────────────────────────────────────
async function cargar() {
  const d = await (await fetch("/api/proyecto")).json();
  const c = d.cifras;

  $("#cifras-grandes").innerHTML = [
    [c.documentos, "documentos"], [c.fragmentos, "fragmentos con su cita"], [c.indicadores, "indicadores"],
    [c.observaciones, "cifras en series"], [c.ficheros, "ficheros con URL y fecha"],
  ].map(([v, t]) => `<div class="cifra-grande"><b>${fmt(v)}</b><span>${t}</span></div>`).join("");

  lineaHitos(d.hitos);
  const maxTipo = Math.max(...d.por_tipo.map((t) => t.documentos));
  $("#por-tipo").innerHTML = barras(d.por_tipo.map((t) => [TIPOS[t.clave] || t.clave, t.documentos]), maxTipo);
  const totalFrag = c.fragmentos;
  $("#por-idioma").innerHTML = barras(d.por_idioma.map((t) => [IDIOMAS[t.clave] || t.clave, t.fragmentos / totalFrag]), 1, { formato: (v) => `${fmt(v * 100)} %` });
  $("#por-extraccion").innerHTML = barras(d.por_extraccion.map((t) => [EXTRACCION[t.clave] || t.clave, t.fragmentos / totalFrag]), 1, { formato: (v) => `${fmt(v * 100)} %` });
  $("#tabla-series").innerHTML = `<thead><tr><th>Fuente</th><th class="n">Series</th><th class="n">Años</th></tr></thead><tbody>${
    d.fuentes_series.map((f) => `<tr><td>${esc(f.institucion.split(" · ")[0])}</td><td class="n">${f.indicadores}</td><td class="n">${f.desde}–${f.hasta}</td></tr>`).join("")}</tbody>`;

  const p = d.parametros;
  $("#parametros").innerHTML = [
    ["Ventana", `${p.fragmentos.ventana_palabras} palabras`], ["Paso", `${p.fragmentos.paso_palabras} palabras`],
    ["Modelo", p.modelo_embeddings.split("/").pop()], ["Fragmentos por documento", `máximo ${p.busqueda.max_por_documento}`],
    ["Umbral de evidencia", fmt(p.busqueda.umbral_evidencia, 2)],
  ].map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");

  if (d.tokens) {
    const nombres = { total: "Todos", es: "Español", en: "Inglés", txt: "Texto o web", pdf: "PDF", ocr: "OCR" };
    $("#tokens").innerHTML = barras(d.tokens.grupos.map((g) => [nombres[g.grupo] || g.grupo, g.recortados]), 0.15, { aviso: true, formato: (v) => `${fmt(v * 100, 1)} %` });
  }
  if (d.indices) {
    $("#tabla-indices").innerHTML = `<thead><tr><th>Índice</th><th class="n">ms por consulta</th><th class="n">Acierto@10</th></tr></thead><tbody>${
      d.indices.indices.map((i) => `<tr><td>${esc(i.indice)}</td><td class="n">${fmt(i.ms_consulta, 3)}</td><td class="n">${fmt(i.recall10, 3)}</td></tr>`).join("")}</tbody>`;
  }

  calibracion(d.calibracion, p.busqueda.umbral_evidencia);

  const enGrupo = (g) => d.calibracion.filter((x) => x.grupo === g);
  const falsas = enGrupo("dentro").filter((x) => x.puntuacion < p.busqueda.umbral_evidencia).length;
  const fuera = enGrupo("fuera").filter((x) => x.puntuacion < p.busqueda.umbral_evidencia).length;
  const r = d.respuestas;
  $("#kpis").innerHTML = [
    ...(r && r.abstencion.total ? [
      [`${r.abstencion.bien}/${r.abstencion.total}`, "abstenciones correctas", "preguntas ajenas, futuras o sin datos frenadas; las demás, respondidas"],
      [`${r.fidelidad.bien}/${r.fidelidad.total}`, "respuestas sin nada inventado", "ninguna cifra ni cita que no esté en las evidencias"],
      [`${r.cifras.bien}/${r.cifras.total}`, "cifras esperadas en la respuesta", `y la fuente esperada encontrada en ${r.recuperacion.bien} de ${r.recuperacion.total}`],
    ] : []),
    [`${fmt((d.fichas.acierto1 / d.fichas.total) * 100)} %`, "indicador correcto a la primera", `${d.fichas.acierto1} de ${d.fichas.total} preguntas numéricas; ${d.fichas.acierto3} entre los tres primeros`],
    [`${d.orquestador.aciertos}/${d.orquestador.total}`, "tipo de pregunta bien decidido", `las 8 del enunciado y ${d.orquestador.total - 8} más, con trampas`],
    [`${falsas}/${enGrupo("dentro").length}`, "preguntas buenas rechazadas", `y ${fuera} de ${enGrupo("fuera").length} ajenas detectadas por el umbral`],
    [`${d.tests.unitarios}`, "tests automáticos", "más los ejemplos de los doctests"],
  ].map(([v, t, s]) => `<div class="kpi"><b>${v}</b><span>${t}</span><small>${s}</small></div>`).join("");

  const tipo = { texto: "Explicación", numeros: "Cifras", mixta: "Mixta", sin_evidencia: "Sin evidencia" };
  $("#tabla-planes").innerHTML = `<thead><tr><th>Pregunta</th><th>Decidido</th><th>Esperado</th><th>Serie</th><th></th></tr></thead><tbody>${
    d.orquestador.planes.map((x) => `<tr><td>${esc(x.pregunta)}</td><td>${tipo[x.tipo]}</td><td>${tipo[x.esperado]}</td>
      <td><code>${esc(x.serie || "—")}</code></td><td class="${x.acierto ? "si" : "no"}">${x.acierto ? "✓" : "✗"}</td></tr>`).join("")}</tbody>`;
}

// ── modo presentación ──────────────────────────────────────────────────────
const contenedor = $("#diapositivas");
function actual() {
  const centro = contenedor.scrollTop + innerHeight / 2;
  return Math.max(0, diapos.findIndex((d) => d.offsetTop <= centro && d.offsetTop + d.offsetHeight > centro));
}
function ir(i) { diapos[Math.max(0, Math.min(diapos.length - 1, i))].scrollIntoView({ behavior: "smooth" }); }
function presentar() {
  document.body.classList.add("presentando");
  $("#mando").hidden = false;
  document.documentElement.requestFullscreen?.().catch(() => {});
  ir(0);
}
function salir() {
  document.body.classList.remove("presentando");
  $("#mando").hidden = true;
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
}
$("#presentar").addEventListener("click", presentar);
$("#salir").addEventListener("click", salir);
$("#anterior").addEventListener("click", () => ir(actual() - 1));
$("#siguiente-diapo").addEventListener("click", () => ir(actual() + 1));
contenedor.addEventListener("scroll", () => { $("#contador").textContent = `${actual() + 1} / ${diapos.length}`; });
document.addEventListener("keydown", (e) => {
  if (!document.body.classList.contains("presentando")) return;
  if (["ArrowRight", "ArrowDown", "PageDown", " "].includes(e.key)) { e.preventDefault(); ir(actual() + 1); }
  if (["ArrowLeft", "ArrowUp", "PageUp"].includes(e.key)) { e.preventDefault(); ir(actual() - 1); }
  if (e.key === "Escape") salir();
});
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && document.body.classList.contains("presentando")) salir(); });

cargar().catch(() => {
  $("#cifras-grandes").innerHTML = `<p class="pie">No se han podido cargar los datos. Arranca el servidor con <code>python app/servidor.py</code>.</p>`;
});

// quien pide menos movimiento ve la imagen fija y decide si la reproduce
if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
  document.querySelectorAll(".video-flujo video").forEach((v) => { v.removeAttribute("autoplay"); v.pause(); v.controls = true; });
}
