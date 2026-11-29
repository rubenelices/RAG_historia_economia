// La memoria económica · cliente web del RAG (sin dependencias)

const INICIO = 1900;
const FIN = new Date().getFullYear();
const COLORES = ["var(--billete)", "var(--oro)", "var(--sello)", "var(--tinta-2)"];
const TIPOS = { texto: "Explicación", numeros: "Cifras", mixta: "Explicación y cifras", sin_evidencia: "Sin evidencia" };
const TIPOS_DOC = { enciclopedico: "Enciclopedia", institucional: "Institucional", primario: "Fuente primaria", academico: "Académico" };

const $ = (sel, raiz = document) => raiz.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, dec) => {
  if (v == null || Number.isNaN(v)) return "—";
  const d = dec ?? (Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 10 ? 1 : 2);
  return new Intl.NumberFormat("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
};
const pos = (anio) => ((anio - INICIO) / (FIN - INICIO)) * 100;

const app = $(".app");
const hilo = $("#hilo");
const portada = $("#portada");
const redactor = $("#redactor");
const campo = $("#pregunta");
const enviar = $("#enviar");
let ocupado = false;

// ── roseta de guilloché (marca) ────────────────────────────────────────────
function dibujarRoseta(svg) {
  let s = "";
  for (let i = 0; i < 12; i++) {
    s += `<ellipse rx="44" ry="15" transform="rotate(${i * 15})" fill="none" stroke="currentColor" stroke-width="1" opacity="${i % 2 ? 0.55 : 1}"/>`;
  }
  svg.innerHTML = s + `<circle r="5" fill="currentColor"/>`;
}
document.querySelectorAll("svg.roseta").forEach(dibujarRoseta);

// ── estado inicial: épocas, línea del tiempo y cifras del corpus ───────────
async function cargarEstado() {
  try {
    const r = await fetch("/api/estado");
    const e = await r.json();
    const valores = [e.documentos, e.fragmentos, e.indicadores, e.observaciones];
    document.querySelectorAll("#cifras-corpus dd").forEach((dd, i) => (dd.textContent = fmt(valores[i], 0)));
    const llm = $("#estado-llm");
    if (e.llm.conectado) {
      llm.classList.add("conectado");
      llm.lastChild.textContent = `Redacción con ${e.llm.modelo}`;
    }
    pintarEpocas(e.epocas);
  } catch {
    $("#estado-llm").lastChild.textContent = "No se puede contactar con el servidor";
  }
}

function pintarEpocas(epocas) {
  $("#lista-epocas").innerHTML = epocas.map((ep) => `
    <li><button type="button" data-pregunta="${esc(ep.pregunta)}">
      <span>${esc(ep.nombre)}</span><span class="anios">${ep.desde}–${ep.hasta}</span>
    </button></li>`).join("");

  // línea del tiempo de la portada: cada época es una barra sobre el eje con su nombre encima
  let html = `<div class="eje"></div>`;
  for (let a = INICIO; a <= FIN; a += 20) html += `<span class="anio" style="left:${pos(a)}%">${a}</span>`;
  html += epocas.map((ep) => `
    <button type="button" class="epoca" role="listitem" data-pregunta="${esc(ep.pregunta)}"
      data-desde="${ep.desde}" data-hasta="${ep.hasta}" title="${esc(ep.pregunta)}">
      <strong>${esc(ep.nombre)}</strong><span>${ep.desde}–${ep.hasta}</span><i class="barra-epoca"></i>
    </button>`).join("");
  $("#linea-tiempo").innerHTML = html;
  colocarEpocas();

  // regla fina de la barra superior
  let regla = `<div class="eje"></div>`;
  regla += epocas.map((ep) => `<div class="tramo" style="left:${pos(ep.desde)}%;width:${pos(ep.hasta) - pos(ep.desde)}%"></div>`).join("");
  for (let a = INICIO; a <= FIN; a += 25) regla += `<span class="marca-anio" style="left:${pos(a)}%">${a}</span>`;
  regla += `<div class="foco" hidden></div>`;
  $("#regla").innerHTML = regla;
}

// Coloca las épocas midiendo su ancho real: si una etiqueta pisa a otra, sube de fila.
function colocarEpocas() {
  const linea = $("#linea-tiempo");
  if (!linea || matchMedia("(max-width: 860px)").matches) return;
  const ancho = linea.clientWidth;
  const botones = [...linea.querySelectorAll(".epoca")];
  const filas = [];   // borde derecho ocupado en cada fila, en px
  let alto = 0;
  botones.forEach((b) => {
    const izq = (pos(+b.dataset.desde) / 100) * ancho;
    const der = (pos(+b.dataset.hasta) / 100) * ancho;
    b.style.setProperty("--barra", `${Math.max(der - izq, 4)}px`);
    b.style.width = "auto";
    const etiqueta = b.offsetWidth;
    const x = Math.max(0, Math.min(izq, ancho - etiqueta));   // la etiqueta no se sale por la derecha
    b.style.setProperty("--desplazamiento", `${izq - x}px`);  // pero la barra sigue en su año
    const w = Math.max(etiqueta, izq - x + (der - izq));
    let fila = filas.findIndex((borde) => borde + 10 <= x);
    if (fila === -1) { fila = filas.length; filas.push(0); }
    filas[fila] = x + w;
    alto = Math.max(alto, b.offsetHeight);
    b.style.left = `${x}px`;
    b.dataset.fila = fila;
  });
  botones.forEach((b) => (b.style.bottom = `calc(1.9rem + ${b.dataset.fila * (alto + 6)}px)`));
  linea.style.height = `calc(1.9rem + ${filas.length * (alto + 6)}px)`;
}
addEventListener("resize", colocarEpocas);

function enfocarRegla(periodo) {
  const foco = $("#regla .foco");
  if (!foco) return;
  if (!periodo || !periodo.length) { foco.hidden = true; return; }
  const desde = Math.max(INICIO, Math.min(...periodo.map((p) => p[0])));
  const hasta = Math.min(FIN, Math.max(...periodo.map((p) => p[1])));
  foco.hidden = false;
  foco.style.left = `${pos(desde)}%`;
  foco.style.width = `max(${pos(hasta) - pos(desde)}%, 4px)`;
}

// ── conversación ───────────────────────────────────────────────────────────
async function preguntar(texto) {
  texto = texto.trim();
  if (!texto || ocupado) return;
  ocupado = true;
  enviar.disabled = true;
  portada.hidden = true;
  app.classList.add("conversando");
  cerrarMenu();

  const mensaje = document.createElement("article");
  mensaje.className = "mensaje";
  mensaje.innerHTML = `
    <p class="pregunta-usuario">${esc(texto)}</p>
    <div class="respuesta"><div class="cargando"><svg class="roseta" viewBox="-50 -50 100 100" aria-hidden="true"></svg>
      <span>Buscando en documentos y series…</span></div></div>`;
  dibujarRoseta($(".roseta", mensaje));
  hilo.appendChild(mensaje);
  mensaje.scrollIntoView({ block: "start" });

  try {
    const r = await fetch("/api/consulta", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pregunta: texto }),
    });
    const datos = await r.json();
    if (!r.ok) throw new Error(datos.detail || `Error ${r.status}`);
    $(".respuesta", mensaje).outerHTML = pintarRespuesta(datos);
    activarGraficos(mensaje);
    enfocarRegla(datos.periodo);
    mensaje.scrollIntoView({ block: "start" });
  } catch (err) {
    $(".respuesta", mensaje).innerHTML = `<p class="error">No se ha podido responder: ${esc(err.message)}. Comprueba que el servidor está en marcha y vuelve a intentarlo.</p>`;
  } finally {
    ocupado = false;
    enviar.disabled = false;
    campo.focus();
  }
}

function periodoLegible(periodo) {
  if (!periodo || !periodo.length) return null;
  return periodo.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ");
}

function pintarRespuesta(d) {
  const etiquetas = [`<span class="etiqueta tipo-${d.tipo}">${TIPOS[d.tipo]}</span>`];
  const periodo = periodoLegible(d.periodo);
  if (periodo) etiquetas.push(`<span class="etiqueta">${periodo}</span>`);
  if (d.territorios_nombres?.length) etiquetas.push(`<span class="etiqueta">${esc(d.territorios_nombres.join(", "))}</span>`);

  let cuerpo = "";
  if (d.modo === "abstencion") {
    cuerpo += `<p class="texto-respuesta abstencion">${esc(d.respuesta)}</p>`;
    const motivo = d.motivos.find((m) => m.startsWith("Pide cifras")) ? "Ninguna serie del archivo cubre ese país y esos años." : "Nada en el archivo trata de lo que preguntas.";
    cuerpo += `<p class="texto-respuesta">${motivo}</p>`;
  } else if (d.respuesta) {
    cuerpo += `<p class="texto-respuesta">${esc(d.respuesta)}</p>`;
  }
  if (d.modo === "pendiente_llm" || d.modo === "cifras_sin_llm") {
    cuerpo += `<p class="aviso-llm"><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7.5"/><path d="M10 6.5v4.5M10 13.5v.01"/></svg>
      <span>${d.modo === "cifras_sin_llm" ? "Resumen automático de las cifras. " : ""}La redacción con IA todavía no está conectada: abajo tienes las evidencias con las que respondería.</span></p>`;
  }
  if (d.cifras) cuerpo += pintarCifras(d.cifras);
  if (d.documentos?.length && d.modo !== "abstencion") cuerpo += pintarFuentes(d.documentos);
  cuerpo += pintarTraza(d);

  return `<div class="respuesta">
    <div class="respuesta-cabeza">${etiquetas.join("")}<span class="tiempo">${fmt(d.milisegundos / 1000, 2)} s</span></div>
    <div class="respuesta-cuerpo">${cuerpo}</div></div>`;
}

const pct = (v) => `${fmt(v)}\u00a0%`;
function textoVariacion(c, t) {
  const v = t.variacion;
  if ("variacion_pp" in v) return `${v.variacion_pp >= 0 ? "+" : ""}${fmt(v.variacion_pp)} puntos desde ${t.inicio.periodo}`;
  if ("variacion_pct" in v) return `${v.variacion_pct >= 0 ? "+" : ""}${pct(v.variacion_pct)} desde ${t.inicio.periodo}`;
  if ("acumulado_pct" in v) return `Acumulado ${pct(v.acumulado_pct)} · media ${pct(v.media)}`;
  if ("media" in v) return `Media ${pct(v.media)}`;
  return "";
}

function pintarCifras(c) {
  const territorios = c.territorios.filter((t) => t.serie.length);
  const claves = territorios.map((t) => `
    <div class="clave">
      <p class="clave-territorio">${esc(t.nombre)} · ${esc(t.fin.periodo)}</p>
      <p class="clave-valor">${c.unidad.startsWith("%") ? pct(t.fin.valor) : fmt(t.fin.valor)}</p>
      <p class="clave-detalle">${esc(textoVariacion(c, t))}</p>
      <p class="clave-detalle">Máximo ${fmt(t.maximo.valor)} (${esc(t.maximo.periodo)}) · mínimo ${fmt(t.minimo.valor)} (${esc(t.minimo.periodo)})</p>
    </div>`).join("");
  const notas = [...c.comparaciones, ...c.notas];
  return `<section class="bloque">
    <h3>Cifras</h3>
    <div class="serie-cabeza">
      <p class="serie-nombre">${esc(c.nombre)}</p>
      <p class="serie-unidad">${esc(c.unidad)}${c.anio_base ? `, año base ${esc(c.anio_base)}` : ""}</p>
    </div>
    <svg class="grafico" data-cifras='${esc(JSON.stringify({ medida: c.medida, territorios }))}' viewBox="0 0 640 230" role="img"
      aria-label="${esc(`${c.nombre} (${c.unidad}) para ${territorios.map((t) => t.nombre).join(", ")}`)}"></svg>
    ${territorios.length > 1 ? `<ul class="leyenda">${territorios.map((t, i) => `<li><i style="background:${COLORES[i % 4]}"></i>${esc(t.nombre)}</li>`).join("")}</ul>` : ""}
    <div class="claves" style="--columnas:${territorios.length === 4 ? 2 : Math.min(territorios.length, 3)}">${claves}</div>
    <div class="pie-serie">Fuente: <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.fuente)}</a>, descargado el ${esc(c.fecha_descarga)} · <code>${esc(c.indicador_id)}</code>
      ${notas.length ? `<ul>${notas.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}</div>
  </section>`;
}

function pintarFuentes(docs) {
  const items = docs.map((f, i) => {
    let lugar = f.seccion || "";
    if (f.pagina_inicio) lugar = `${lugar} ${f.pagina_inicio === f.pagina_fin ? `p. ${f.pagina_inicio}` : `pp. ${f.pagina_inicio}–${f.pagina_fin}`}`.trim();
    const meta = [TIPOS_DOC[f.tipo] || f.tipo, f.idioma === "en" ? "en inglés" : null, f.fecha].filter(Boolean).join(", ");
    return `<li class="fuente">
      <div class="fuente-fila">
        <span class="fuente-num">${i + 1}</span>
        <div><p class="fuente-titulo">${esc(f.titulo)}</p><p class="fuente-lugar">${esc([lugar, meta].filter(Boolean).join(" · "))}</p></div>
        <div class="relevancia" title="Similitud ${fmt(f.puntuacion)}"><span style="width:${Math.max(0, Math.min(1, f.puntuacion)) * 100}%"></span></div>
      </div>
      <details><summary>Leer el fragmento</summary><blockquote>${esc(f.texto)}</blockquote>
        <a href="${esc(f.url)}" target="_blank" rel="noopener">Abrir el documento original</a></details>
    </li>`;
  }).join("");
  return `<section class="bloque"><h3>Fuentes consultadas</h3><ol class="fuentes">${items}</ol></section>`;
}

function pintarTraza(d) {
  return `<details class="traza"><summary>Cómo se ha preparado esta respuesta</summary>
    <ol>${d.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ol>
    ${d.cifras ? `<pre>${esc(d.cifras.sql)}</pre>` : ""}
    ${d.cifras_texto ? `<pre>${esc(d.cifras_texto)}</pre>` : ""}
  </details>`;
}

// ── gráfico de líneas en SVG ───────────────────────────────────────────────
// Paso de la escala en 1, 2, 2,5 o 5 por potencia de diez, para que las marcas sean números redondos.
function pasoRedondo(bruto) {
  const potencia = 10 ** Math.floor(Math.log10(bruto));
  const f = bruto / potencia;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * potencia;
}
function activarGraficos(raiz) {
  raiz.querySelectorAll("svg.grafico").forEach((svg) => dibujarGrafico(svg, JSON.parse(svg.dataset.cifras)));
}

function dibujarGrafico(svg, { medida, territorios }) {
  const W = 640, H = 230, m = { l: 48, r: 14, t: 12, b: 28 };
  const periodos = [...new Set(territorios.flatMap((t) => t.serie.map((o) => o.periodo)))].sort();
  const valores = territorios.flatMap((t) => t.serie.map((o) => o.valor));
  let min = Math.min(...valores), max = Math.max(...valores);
  if (medida === "tasa" || min < 0) { min = Math.min(min, 0); max = Math.max(max, 0); }
  if (min === max) { min -= 1; max += 1; }
  const paso = pasoRedondo((max - min) / 4);
  min = Math.floor(min / paso) * paso;
  max = Math.ceil(max / paso) * paso;
  const decimales = paso >= 1 ? 0 : paso >= 0.1 ? 1 : 2;
  const x = (p) => m.l + (periodos.length === 1 ? (W - m.l - m.r) / 2 : (periodos.indexOf(p) / (periodos.length - 1)) * (W - m.l - m.r));
  const y = (v) => m.t + (1 - (v - min) / (max - min)) * (H - m.t - m.b);

  let s = "";
  for (let v = min; v <= max + paso / 2; v += paso) {
    s += `<line class="rejilla" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/>`;
    s += `<text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end">${fmt(v, decimales)}</text>`;
  }
  if (min < 0 && max > 0) s += `<line class="cero" x1="${m.l}" x2="${W - m.r}" y1="${y(0)}" y2="${y(0)}"/>`;
  const cadaX = Math.max(1, Math.ceil(periodos.length / 8));
  periodos.forEach((p, i) => {
    if (i % cadaX === 0 || i === periodos.length - 1) s += `<text x="${x(p)}" y="${H - 8}" text-anchor="middle">${p}</text>`;
  });
  territorios.forEach((t, i) => {
    const color = COLORES[i % 4];
    const puntos = t.serie.map((o) => `${x(o.periodo).toFixed(1)},${y(o.valor).toFixed(1)}`).join(" ");
    s += `<polyline class="linea" points="${puntos}" stroke="${color}"/>`;
    const pocos = t.serie.length <= 40;
    t.serie.forEach((o) => {
      const destacado = o.periodo === t.maximo.periodo || o.periodo === t.minimo.periodo || o.periodo === t.fin.periodo;
      if (pocos || destacado) {
        s += `<circle class="punto" cx="${x(o.periodo)}" cy="${y(o.valor)}" r="${destacado ? 4.5 : 3}" fill="${color}"><title>${esc(t.nombre)}, ${o.periodo}: ${fmt(o.valor)}</title></circle>`;
      }
    });
  });
  svg.innerHTML = s;
}

// ── interacción ────────────────────────────────────────────────────────────
redactor.addEventListener("submit", (e) => {
  e.preventDefault();
  const texto = campo.value;
  campo.value = "";
  ajustarAltura();
  preguntar(texto);
});
campo.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); redactor.requestSubmit(); }
});
function ajustarAltura() { campo.style.height = "auto"; campo.style.height = `${campo.scrollHeight}px`; }
campo.addEventListener("input", ajustarAltura);

document.addEventListener("click", (e) => {
  const boton = e.target.closest("[data-pregunta], .sugerencia");
  if (boton) preguntar(boton.dataset.pregunta || boton.textContent);
});

$("#nueva").addEventListener("click", () => {
  hilo.querySelectorAll(".mensaje").forEach((m) => m.remove());
  portada.hidden = false;
  app.classList.remove("conversando");
  enfocarRegla(null);
  cerrarMenu();
  campo.focus();
});

const menu = $("#menu");
const lateral = $("#lateral");
function cerrarMenu() { lateral.classList.remove("abierta"); menu.setAttribute("aria-expanded", "false"); }
menu.addEventListener("click", () => {
  const abierta = lateral.classList.toggle("abierta");
  menu.setAttribute("aria-expanded", String(abierta));
});

cargarEstado();
campo.focus();
