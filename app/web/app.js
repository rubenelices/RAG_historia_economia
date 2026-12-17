// La memoria económica · cliente del chat (JavaScript sin dependencias)
//
// Cada respuesta llega de /api/consulta con: tipo, respuesta (texto o null),
// modo (llm | sin_llm | solo_fuentes | abstencion), documentos (fuentes),
// cifras (serie calculada, agregados y contraste entre fuentes), motivos y
// tiempo. El texto lleva citas [n] (fuente n) y [C] (cifras calculadas), tanto
// si lo redacta el LLM como si es la respuesta sin LLM (plan B).

const CLAVE_HISTORIAL = "memoria-economica:conversaciones";
const CLAVE_PLEGADA = "memoria-economica:lateral-plegado";
const CLAVE_BORRADAS = "memoria-economica:borradas";
const COLORES = ["var(--serie-1)", "var(--serie-2)", "var(--serie-3)", "var(--serie-4)", "var(--serie-5)"];
const TIPOS = { texto: "Explicación", numeros: "Cifras", mixta: "Explicación y cifras", sin_evidencia: "Sin evidencia" };
const TIPOS_DOC = { enciclopedico: "Enciclopedia", institucional: "Institucional", primario: "Fuente primaria", academico: "Académico" };

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, dec) => {
  if (v == null || Number.isNaN(v)) return "—";
  const d = dec ?? (Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 10 ? 1 : 2);
  // «always»: 2.948 también con cuatro cifras, igual que en el texto de la respuesta
  return new Intl.NumberFormat("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: "always" }).format(v);
};
const pct = (v) => `${fmt(v)} %`;
const signo = (v) => (v > 0 ? "+" : "");

const app = $("#app");
const hilo = $("#hilo");
const zona = $("#zona");
const campo = $("#pregunta");
const enviar = $("#enviar");
let conversaciones = leer(CLAVE_HISTORIAL, []);
let borradas = leer(CLAVE_BORRADAS, []);   // ids de chats borrados: que otro navegador no los resucite
let actual = null;      // id de la conversación abierta
let ocupado = false;

// ── utilidades de almacenamiento (pueden fallar en modo privado) ───────────
function leer(clave, porDefecto) {
  try { return JSON.parse(localStorage.getItem(clave)) ?? porDefecto; } catch { return porDefecto; }
}
function escribir(clave, valor) {
  try { localStorage.setItem(clave, JSON.stringify(valor)); } catch { /* sin almacenamiento: se pierde al recargar */ }
}

// ── historial: en el navegador y, además, en el servidor (data/conversaciones.json) ──
// El navegador guarda los datos por dirección (localhost:8000 ≠ localhost:8001), así que
// solo con localStorage los chats «desaparecen» al cambiar de puerto o de navegador.
function guardarHistorial() {
  escribir(CLAVE_HISTORIAL, conversaciones);
  escribir(CLAVE_BORRADAS, borradas);
  fetch("/api/conversaciones", { method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversaciones, borradas }) }).catch(() => {});
}

async function cargarHistorial() {
  let servidor;
  try { servidor = await (await fetch("/api/conversaciones")).json(); } catch { return; }
  borradas = [...new Set([...(servidor.borradas || []), ...borradas])];
  const fuera = new Set(borradas);
  // Se juntan los del servidor y los de este navegador: de cada chat, la versión con más turnos.
  const porId = new Map();
  for (const c of [...(servidor.conversaciones || []), ...conversaciones]) {
    if (fuera.has(c.id)) continue;
    const previa = porId.get(c.id);
    if (!previa || (c.turnos?.length || 0) > (previa.turnos?.length || 0)) porId.set(c.id, c);
  }
  conversaciones = [...porId.values()].sort((a, b) => parseInt(b.id, 36) - parseInt(a.id, 36));
  const cambia = JSON.stringify({ conversaciones, borradas })
    !== JSON.stringify({ conversaciones: servidor.conversaciones || [], borradas: servidor.borradas || [] });
  if (cambia) guardarHistorial(); else escribir(CLAVE_HISTORIAL, conversaciones);
  pintarHistorial();
}

// ── marca ──────────────────────────────────────────────────────────────────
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
const ROSETA = guilloche(2.4);
function dibujarRosetas(raiz = document) {
  raiz.querySelectorAll("svg.roseta:empty").forEach((svg) => { svg.innerHTML = ROSETA; });
}

// ── estado del servidor ────────────────────────────────────────────────────
// ── modelo de cada chat ────────────────────────────────────────────────────
const selector = $("#modelo");
let modelos = [], modeloPorDefecto = null;

// El modelo guardado en el chat si sigue disponible; si no, el de por defecto.
function elegirModelo(id) {
  const vale = (x) => modelos.some((m) => m.id === x && m.disponible);
  selector.value = vale(id) ? id : vale(modeloPorDefecto) ? modeloPorDefecto : (modelos.find((m) => m.disponible)?.id || "");
}

selector.addEventListener("change", () => {
  const conv = conversaciones.find((c) => c.id === actual);
  if (conv) { conv.modelo = selector.value; guardarHistorial(); }
});

async function cargarEstado() {
  const pie = $("#estado"), texto = $("#estado-texto");
  try {
    const e = await (await fetch("/api/estado")).json();
    modelos = e.llm.modelos || [];
    modeloPorDefecto = e.llm.por_defecto;
    selector.innerHTML = modelos.map((m) => `<option value="${esc(m.id)}"${m.disponible ? "" : " disabled"}>`
      + `${esc(m.nombre)}${m.disponible ? "" : " · sin clave"}</option>`).join("");
    elegirModelo(conversaciones.find((c) => c.id === actual)?.modelo);
    if (e.llm.conectado) { pie.classList.add("conectado"); texto.textContent = `Redacción: un modelo por chat (${modelos.filter((m) => m.disponible).length} disponibles)`; }
    else texto.textContent = `${fmt(e.documentos, 0)} documentos · IA sin conectar`;
  } catch {
    texto.textContent = "Sin conexión con el servidor";
  }
}

// ── historial ──────────────────────────────────────────────────────────────
function grupoFecha(id) {
  const fecha = new Date(parseInt(id, 36));
  const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
  const dias = Math.floor((hoy - new Date(fecha).setHours(0, 0, 0, 0)) / 864e5);
  return dias <= 0 ? "Hoy" : dias === 1 ? "Ayer" : dias < 7 ? "Últimos 7 días" : dias < 30 ? "Últimos 30 días" : "Anteriores";
}

function pintarHistorial() {
  const lista = $("#historial");
  let grupo = null;
  lista.innerHTML = conversaciones.map((c) => {
    const g = grupoFecha(c.id);
    const cabecera = g !== grupo ? `<li class="grupo-fecha">${g}</li>` : "";
    grupo = g;
    return cabecera + `
    <li><a href="#" data-abrir="${c.id}" ${c.id === actual ? 'aria-current="true"' : ""}>${esc(c.titulo)}</a>
      <button class="icono borrar" type="button" data-borrar="${c.id}" aria-label="Borrar «${esc(c.titulo)}»">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 6h10M8 6V4.5h4V6M6.5 6l.6 9.5h5.8l.6-9.5"/></svg>
      </button></li>`;
  }).join("");
  $("#historial-vacio").hidden = conversaciones.length > 0;
}

function abrir(id) {
  const c = conversaciones.find((x) => x.id === id);
  if (!c) return nueva();
  actual = id;
  app.classList.add("conversando");
  $("#barra-titulo").textContent = c.titulo;
  elegirModelo(c.modelo);
  hilo.innerHTML = c.turnos.map((t, i) => pintarTurno(t.pregunta, t.datos, i)).join("");
  hilo.querySelectorAll("svg.grafico").forEach(dibujarGrafico);
  dibujarRosetas(hilo);
  pintarHistorial();
  cerrarMenu();
  zona.scrollTop = zona.scrollHeight;
}

function nueva() {
  actual = null;
  elegirModelo(modeloPorDefecto);
  hilo.innerHTML = "";
  app.classList.remove("conversando");
  $("#barra-titulo").textContent = "";
  pintarHistorial();
  cerrarMenu();
  campo.value = "";
  ajustarAltura();
  campo.focus();
}

function borrar(id) {
  conversaciones = conversaciones.filter((c) => c.id !== id);
  if (!borradas.includes(id)) borradas.push(id);
  guardarHistorial();
  if (id === actual) nueva(); else pintarHistorial();
}

// ── preguntar ──────────────────────────────────────────────────────────────
async function preguntar(texto) {
  texto = texto.trim();
  if (!texto || ocupado) return;
  ocupado = true;
  enviar.disabled = true;

  let conv = conversaciones.find((c) => c.id === actual);
  if (!conv) {
    conv = { id: Date.now().toString(36), titulo: texto.length > 60 ? `${texto.slice(0, 57)}…` : texto, turnos: [],
             modelo: selector.value };
    conversaciones.unshift(conv);
    actual = conv.id;
    app.classList.add("conversando");
    $("#barra-titulo").textContent = conv.titulo;
    pintarHistorial();
  }

  hilo.insertAdjacentHTML("beforeend", pintarTurno(texto, null));
  const turno = hilo.lastElementChild;
  dibujarRosetas(turno);
  turno.scrollIntoView({ block: "start", behavior: "smooth" });

  let datos;
  try {
    const r = await fetch("/api/consulta", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pregunta: texto, modelo: selector.value || null }),
    });
    datos = await r.json();
    if (!r.ok) throw new Error(datos.detail || `error ${r.status}`);
  } catch (err) {
    datos = { error: err.message };
  }

  conv.turnos.push({ pregunta: texto, datos });
  conversaciones = [conv, ...conversaciones.filter((c) => c.id !== conv.id)];
  guardarHistorial();
  pintarHistorial();

  turno.outerHTML = pintarTurno(texto, datos, conv.turnos.length - 1);
  const nuevo = hilo.lastElementChild;
  nuevo.querySelectorAll("svg.grafico").forEach(dibujarGrafico);
  dibujarRosetas(nuevo);
  escribirPocoAPoco($(".texto", nuevo));
  ocupado = false;
  enviar.disabled = false;
  campo.focus();
}

// ── pintar un turno ────────────────────────────────────────────────────────
function pintarTurno(pregunta, d, indice) {
  const yo = `<p class="yo">${esc(pregunta)}</p>`;
  if (!d) {
    return `<article class="turno">${yo}<div class="ia cargando"><svg class="roseta" viewBox="-50 -50 100 100" aria-hidden="true"></svg>
      <div class="pensando">Consultando el archivo <span class="puntos"><i></i><i></i><i></i></span></div></div></article>`;
  }
  if (d.error) {
    return `<article class="turno">${yo}<div class="ia"><svg class="roseta" viewBox="-50 -50 100 100" aria-hidden="true"></svg>
      <div class="ia-cuerpo"><p class="texto error">No se ha podido responder (${esc(d.error)}). Comprueba que el servidor está en marcha y vuelve a preguntar.</p></div></div></article>`;
  }
  return `<article class="turno" data-turno="${indice}" data-pregunta-original="${esc(pregunta)}">${yo}<div class="ia"><svg class="roseta" viewBox="-50 -50 100 100" aria-hidden="true"></svg>
    <div class="ia-cuerpo">${pintarTexto(d)}${d.cifras ? pintarCifras(d.cifras) : ""}${pintarAcciones(d)}</div></div></article>`;
}

// Texto con párrafos, **negrita** y citas [n] (las que pondrá el LLM).
function enriquecer(texto, fuentes = []) {
  const nFuentes = fuentes.length;
  return texto.split(/\n{2,}/).map((parrafo) => {
    let h = esc(parrafo).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    h = h.replace(/\[(\d+)\]/g, (m, n) => (+n >= 1 && +n <= nFuentes ? `<button type="button" class="cita" data-cita="${n}" title="${esc(fuentes[n - 1].titulo)}" aria-label="Ver fuente ${n}: ${esc(fuentes[n - 1].titulo)}">${n}</button>` : m));
    h = h.replace(/\s?\[C\]/g, ' <button type="button" class="cita cita-c" data-cita="C" title="Cifras calculadas por código a partir de la serie" aria-label="Ver las cifras calculadas">C</button>');
    return `<p>${h}</p>`;
  }).join("");
}

function pintarTexto(d) {
  const docs = d.documentos || [];
  const n = docs.length;
  if (d.modo === "abstencion") {
    const motivo = d.motivos.some((m) => m.startsWith("Pide cifras"))
      ? "Ninguna de las series del archivo cubre ese país y esos años."
      : "No hay documentos en el archivo que traten lo que preguntas.";
    return `<div class="texto"><p>${esc(d.respuesta)}</p><p class="nota">${motivo}</p></div>`;
  }
  if (d.modo === "llm") return `<div class="texto">${enriquecer(d.respuesta, docs)}</div>`;
  if (d.modo === "sin_llm") {
    const origen = d.cifras && d.tipo !== "texto"
      ? "las cifras salen de la base de datos y las frases son citas literales de las fuentes"
      : "son frases copiadas literalmente de las fuentes, elegidas por su parecido con la pregunta";
    return `<div class="texto">${enriquecer(d.respuesta, docs)}
      <p class="nota">Respuesta automática sin IA: ${origen}.${d.aviso ? ` ${esc(d.aviso)}` : ""}</p></div>`;
  }
  return `<div class="texto"><p class="nota">${d.aviso ? `${esc(d.aviso)} ` : ""}Estas son las ${n} fuentes del archivo que tratan lo que preguntas.</p></div>`;
}

function textoVariacion(t) {
  const v = t.variacion;
  if (v.base_anual && v.anuales && v.anuales.length === 1) {   // un solo año: cambio respecto al anterior
    const [, cambio] = v.anuales[0];
    return v.factor_anual_texto ? `× ${v.factor_anual_texto} respecto a ${v.base_anual[0]}`
      : `${signo(cambio)}${pct(cambio)} respecto a ${v.base_anual[0]}`;
  }
  if ("variacion_pp" in v) return `${signo(v.variacion_pp)}${fmt(v.variacion_pp)} puntos desde ${t.inicio.periodo}`;
  if ("factor_texto" in v) return `× ${v.factor_texto} desde ${t.inicio.periodo}`;
  if ("variacion_pct" in v) return `${signo(v.variacion_pct)}${pct(v.variacion_pct)} desde ${t.inicio.periodo}`;
  if ("acumulado_pct" in v) return `Acumulado ${signo(v.acumulado_pct)}${pct(v.acumulado_pct)}`;
  if ("media" in v) return `Media ${pct(v.media)}`;
  return "";
}

// Con un solo año, la gráfica enseña los de alrededor (servidor.contexto). Se dice para que no se confunda con la respuesta.
function notaContexto(ts) {
  const conContexto = ts.filter((t) => (t.contexto || []).length > 1);
  if (!conContexto.length) return "";
  const c = conContexto[0].contexto;
  return `<p class="nota-contexto">Se muestran ${esc(c[0].periodo)}–${esc(c[c.length - 1].periodo)} como contexto. La respuesta usa solo ${esc(conContexto[0].fin.periodo)}, el punto resaltado.</p>`;
}

function pintarCifras(c) {
  const ts = c.territorios.filter((t) => t.serie.length);
  if (!ts.length) return "";
  const enPct = c.unidad.startsWith("%");
  const claves = ts.map((t) => `
    <div class="clave">
      <p class="clave-nombre">${esc(t.nombre)} · ${esc(t.fin.periodo)}</p>
      <p class="clave-valor">${enPct ? pct(t.fin.valor) : fmt(t.fin.valor)}</p>
      <p class="clave-detalle">${esc(textoVariacion(t))}</p>
      ${t.maximo.periodo === t.minimo.periodo ? "" : `<p class="clave-detalle">Máx. ${fmt(t.maximo.valor)} (${esc(t.maximo.periodo)}) · mín. ${fmt(t.minimo.valor)} (${esc(t.minimo.periodo)})</p>`}
    </div>`).join("");
  const periodos = [...new Set(ts.flatMap((t) => t.serie.map((o) => o.periodo)))].sort();
  const tabla = `<table><thead><tr><th>Periodo</th>${ts.map((t) => `<th>${esc(t.nombre)}</th>`).join("")}</tr></thead><tbody>
    ${periodos.map((p) => `<tr><td>${p}</td>${ts.map((t) => `<td>${fmt(t.serie.find((o) => o.periodo === p)?.valor)}</td>`).join("")}</tr>`).join("")}
    </tbody></table>`;
  const notas = [...c.comparaciones, ...c.notas];
  const enPuntos = (x) => `${fmt(Math.abs(x.diferencia), 2)} ${x.en_puntos ? "puntos" : "%"}`;
  const contraste = (c.contrastes || []).map((x) => `<li class="${x.coinciden ? "coincide" : "discrepa"}">
      <strong>${esc(x.institucion)}</strong> (${esc(x.territorio)}): ${x.coinciden
        ? `coincide, diferencia máxima ${enPuntos(x)}`
        : `discrepa en ${x.anio_mayor_diferencia}: ${fmt(x.valor_otra)} frente a ${fmt(x.valor_principal)} (${enPuntos(x)})`}
      <span>${esc(x.nombre)} · ${esc(x.unidad)}</span></li>`).join("");
  return `<section class="tarjeta">
    <div class="tarjeta-cabeza"><p class="tarjeta-titulo">${esc(c.nombre)}</p>
      <p class="tarjeta-unidad">${esc(c.unidad)}${c.anio_base ? ` · base ${esc(c.anio_base)}` : ""}</p></div>
    <div class="tarjeta-grafico"><svg class="grafico" viewBox="0 0 640 220" role="img"
      data-cifras='${esc(JSON.stringify({ medida: c.medida, territorios: ts, agregados: (c.agregados || []).map((a) => a.id) }))}'
      aria-label="${esc(`${c.nombre}, ${c.unidad}: ${ts.map((t) => t.nombre).join(", ")}`)}"></svg>
      ${notaContexto(ts)}</div>
    ${ts.length > 1 ? `<ul class="leyenda">${ts.map((t, i) => `<li><i style="background:${COLORES[i % COLORES.length]}"></i>${esc(t.nombre)}</li>`).join("")}</ul>` : ""}
    <div class="claves" style="--columnas:${ts.length === 4 ? 2 : Math.min(ts.length, 3)}">${claves}</div>
    <div class="tarjeta-pie"><span>Fuente: <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.fuente)}</a>, descargado el ${esc(c.fecha_descarga)}</span>
      <span>${esc(c.indicador_id)}</span>${notas.length ? `<ul>${notas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</div>
    ${contraste ? `<div class="contraste"><p class="contraste-titulo">Contraste con otras fuentes</p><ul>${contraste}</ul></div>` : ""}
    <details><summary>Ver los datos</summary><div class="tabla">${tabla}</div></details>
  </section>`;
}

function pintarAcciones(d) {
  const docs = d.modo === "abstencion" ? [] : d.documentos || [];
  const periodo = (d.periodo || []).map(([a, b]) => (a === b ? a : `${a}–${b}`)).join(", ");
  const meta = [TIPOS[d.tipo], periodo, d.modelo?.usado, `${fmt(d.milisegundos / 1000, 2)} s`].filter(Boolean).join(" · ");
  const abiertas = d.modo === "solo_fuentes";   // sin redacción, las fuentes son la respuesta
  const fuentes = docs.map((f, i) => {
    let lugar = f.seccion || "";
    if (f.pagina_inicio) lugar = `${lugar} ${f.pagina_inicio === f.pagina_fin ? `p. ${f.pagina_inicio}` : `pp. ${f.pagina_inicio}–${f.pagina_fin}`}`.trim();
    const datosDoc = [TIPOS_DOC[f.tipo] || f.tipo, f.idioma === "en" ? "en inglés" : null, f.fecha].filter(Boolean).join(", ");
    return `<li class="fuente" data-fuente="${i + 1}"><span class="fuente-num">${i + 1}</span><div>
      <p class="fuente-titulo"><a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.titulo)}</a></p>
      <p class="fuente-lugar">${esc([lugar, datosDoc].filter(Boolean).join(" · "))}</p>
      <p class="fuente-texto" hidden>«${esc(f.texto)}»</p>
      <button type="button" class="leer" data-leer>Leer el fragmento</button></div></li>`;
  }).join("");
  return `
    <div class="acciones">
      ${docs.length ? `<button type="button" class="chip" data-panel="fuentes" aria-expanded="${abiertas}">
        <span class="pila">${docs.slice(0, 3).map((_, i) => `<b>${i + 1}</b>`).join("")}</span>${docs.length} fuentes</button>` : ""}
      <button type="button" class="chip" data-panel="traza" aria-expanded="false">
        <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M10 6.5V10l2.5 1.5"/></svg>Cómo se preparó</button>
      <button type="button" class="chip icono-solo" data-valorar="1" aria-pressed="${d.valoracion === 1}" aria-label="Respuesta útil" title="Respuesta útil">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6.5 9v7H4V9zM6.5 9l3-5c1.2 0 2 .9 1.8 2l-.5 2.5h4.2a1.5 1.5 0 0 1 1.5 1.8l-1 5A1.5 1.5 0 0 1 14 16H6.5"/></svg></button>
      <button type="button" class="chip icono-solo" data-valorar="-1" aria-pressed="${d.valoracion === -1}" aria-label="Respuesta mejorable" title="Respuesta mejorable">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M13.5 11V4H16v7zM13.5 11l-3 5c-1.2 0-2-.9-1.8-2l.5-2.5H5a1.5 1.5 0 0 1-1.5-1.8l1-5A1.5 1.5 0 0 1 6 4h7.5"/></svg></button>
      <button type="button" class="chip icono-solo" data-repetir aria-label="Volver a preguntar" title="Volver a preguntar">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 10a5.5 5.5 0 1 1-1.6-3.9M15.5 4.5v3h-3"/></svg></button>
      <button type="button" class="chip" data-copiar aria-label="Copiar la respuesta">
        <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="7" y="7" width="9" height="9" rx="2"/><path d="M13 7V5.5A1.5 1.5 0 0 0 11.5 4h-6A1.5 1.5 0 0 0 4 5.5v6A1.5 1.5 0 0 0 5.5 13H7"/></svg>Copiar</button>
      <span class="meta">${esc(meta)}</span>
    </div>
    ${docs.length ? `<div class="panel" data-contenido="fuentes" ${abiertas ? "" : "hidden"}><ol class="fuentes">${fuentes}</ol></div>` : ""}
    <div class="panel" data-contenido="traza" hidden><div class="traza">
      <h4>Decisiones del sistema</h4><ol>${d.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ol>
      ${d.cifras ? `<h4>Consulta a la base de datos</h4><pre>${esc(d.cifras.sql)}</pre>` : ""}
      ${d.verificacion ? `<h4>Comprobación automática</h4>
        <p class="comprobacion ${d.verificacion.correcta ? "bien" : "mal"}">${esc(d.verificacion.resumen)}</p>` : ""}
      ${d.respuesta_llm_descartada ? `<h4>Redacción del LLM descartada</h4>
        <p class="traza-nota">${esc(d.aviso || "")}</p><pre>${esc(d.respuesta_llm_descartada)}</pre>` : ""}
      ${d.tiempos ? `<h4>Tiempos</h4><p class="traza-nota">Evidencias y cálculo: ${fmt(d.tiempos.evidencias, 0)} ms${d.tiempos.redaccion != null ? ` · redacción: ${fmt(d.tiempos.redaccion, 0)} ms` : ""} · total: ${fmt(d.tiempos.total, 0)} ms</p>` : ""}
      ${d.paquete_llm ? `<h4>Lo que recibe el LLM</h4>
        <p class="traza-nota">Unos ${fmt(d.paquete_llm.tokens_aproximados, 0)} tokens: las instrucciones fijas, la pregunta, las evidencias numeradas${d.cifras_texto ? " y las cifras calculadas [C]" : ""}. El modelo no busca ni calcula nada más.</p>
        <details><summary>Instrucciones (las mismas en todas las preguntas)</summary><pre>${esc(d.paquete_llm.instrucciones)}</pre></details>
        <details><summary>Mensaje de esta pregunta</summary><pre>${esc(d.paquete_llm.mensaje)}</pre></details>
        <button type="button" class="leer" data-copiar-paquete>Copiar lo que recibe el LLM</button>`
        : d.modo === "abstencion" ? `<h4>Lo que recibe el LLM</h4><p class="traza-nota">Nada: sin evidencia suficiente, el sistema se abstiene antes de llamar al modelo.</p>` : ""}
    </div></div>`;
}

// ── valoraciones: quedan en el historial y en eval/resultados/valoraciones.jsonl ──
async function valorar(boton) {
  const turnoEl = boton.closest(".turno");
  const conv = conversaciones.find((c) => c.id === actual);
  const turno = conv?.turnos[+turnoEl.dataset.turno];
  if (!turno) return;
  const valor = +boton.dataset.valorar;
  turno.datos.valoracion = turno.datos.valoracion === valor ? null : valor;
  turnoEl.querySelectorAll("[data-valorar]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.valorar === turno.datos.valoracion)));
  guardarHistorial();
  if (turno.datos.valoracion) {
    fetch("/api/valoracion", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pregunta: turno.pregunta, valoracion: valor, tipo: turno.datos.tipo }) }).catch(() => {});
  }
}

// ── el texto nuevo aparece palabra a palabra (como llegará del LLM) ─────────
function escribirPocoAPoco(contenedor) {
  if (!contenedor || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const palabras = [];
  const recorrer = (nodo) => {
    nodo.childNodes.forEach((hijo) => {
      if (hijo.nodeType === Node.TEXT_NODE && hijo.textContent.trim()) {
        const trozo = document.createDocumentFragment();
        hijo.textContent.split(/(\s+)/).forEach((p) => {
          if (!p) return;
          if (/^\s+$/.test(p)) { trozo.append(p); return; }
          const span = document.createElement("span");
          span.textContent = p;
          span.style.opacity = "0";
          palabras.push(span);
          trozo.append(span);
        });
        hijo.replaceWith(trozo);
      } else if (hijo.nodeType === Node.ELEMENT_NODE && !hijo.classList.contains("cita")) {
        recorrer(hijo);
      }
    });
  };
  recorrer(contenedor);
  contenedor.classList.add("escribiendo");
  let i = 0;
  const paso = () => {
    for (let k = 0; k < 3 && i < palabras.length; k++) palabras[i++].style.opacity = "1";
    if (i < palabras.length) setTimeout(paso, 28);
    else contenedor.classList.remove("escribiendo");
  };
  paso();
}

// ── gráfico SVG ────────────────────────────────────────────────────────────
function pasoRedondo(bruto) {
  const potencia = 10 ** Math.floor(Math.log10(bruto));
  const f = bruto / potencia;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * potencia;
}

function dibujarGrafico(svg) {
  const datos = JSON.parse(svg.dataset.cifras);
  const { medida, agregados } = datos;
  // con contexto, la línea son los años de alrededor y solo el año preguntado va resaltado
  const territorios = datos.territorios.map((t) => ((t.contexto || []).length > 1 ? { ...t, serie: t.contexto, enContexto: true } : t));
  // el ancho del dibujo sigue al real, para que el texto mida siempre lo mismo
  const W = Math.max(300, Math.round(svg.clientWidth || 640)), H = Math.round(Math.min(220, W * 0.5)), m = { l: 44, r: 10, t: 10, b: 26 };
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const periodos = [...new Set(territorios.flatMap((t) => t.serie.map((o) => o.periodo)))].sort();
  const valores = territorios.flatMap((t) => t.serie.map((o) => o.valor));
  let min = Math.min(...valores), max = Math.max(...valores);
  if (medida === "tasa" || min < 0) { min = Math.min(min, 0); max = Math.max(max, 0); }
  if (min === max) { min -= 1; max += 1; }
  const paso = pasoRedondo((max - min) / 4);
  min = Math.floor(min / paso) * paso;
  max = Math.ceil(max / paso) * paso;
  const dec = paso >= 1 ? 0 : paso >= 0.1 ? 1 : 2;
  const x = (p) => m.l + (periodos.length === 1 ? (W - m.l - m.r) / 2 : (periodos.indexOf(p) / (periodos.length - 1)) * (W - m.l - m.r));
  const y = (v) => m.t + (1 - (v - min) / (max - min)) * (H - m.t - m.b);

  let s = "";
  for (let v = min; v <= max + paso / 2; v += paso) {
    s += `<line class="rejilla" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end">${fmt(v, dec)}</text>`;
  }
  if (min < 0 && max > 0) s += `<line class="cero" x1="${m.l}" x2="${W - m.r}" y1="${y(0)}" y2="${y(0)}"/>`;
  const cada = Math.max(1, Math.ceil(periodos.length / Math.max(3, Math.floor(W / 80))));
  periodos.forEach((p, i) => { if (i % cada === 0 || i === periodos.length - 1) s += `<text x="${x(p)}" y="${H - 6}" text-anchor="middle">${p}</text>`; });
  territorios.forEach((t, i) => {
    const color = COLORES[i % COLORES.length];
    const calculado = (agregados || []).includes(t.id);   // agregado calculado por el sistema: línea discontinua
    if (t.enContexto) s += `<line class="marca-anio" x1="${x(t.fin.periodo)}" x2="${x(t.fin.periodo)}" y1="${m.t}" y2="${H - m.b}"/>`;
    s += `<polyline class="linea${t.enContexto ? " contexto" : ""}" stroke="${color}"${calculado ? ' stroke-dasharray="6 4"' : ""} points="${t.serie.map((o) => `${x(o.periodo).toFixed(1)},${y(o.valor).toFixed(1)}`).join(" ")}"/>`;
    t.serie.forEach((o) => {
      const clave = t.enContexto ? o.periodo === t.fin.periodo : [t.maximo.periodo, t.minimo.periodo, t.fin.periodo].includes(o.periodo);
      if (t.enContexto && !clave) return;
      if (t.serie.length <= 40 || clave) s += `<circle class="punto" cx="${x(o.periodo)}" cy="${y(o.valor)}" r="${clave ? (t.enContexto ? 6 : 4.5) : 3}" fill="${color}"><title>${esc(t.nombre)}, ${o.periodo}: ${fmt(o.valor)}</title></circle>`;
    });
  });
  svg.innerHTML = s + `<g class="interaccion"></g><rect x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H - m.b}" fill="transparent" class="captura"/>`;
  activarGlobo(svg, { periodos, territorios, x, y, W, m });
}

// Al pasar el ratón: línea guía y valores de todos los territorios en ese periodo.
function activarGlobo(svg, { periodos, territorios, x, y, W, m }) {
  const capa = $(".interaccion", svg);
  const captura = $(".captura", svg);
  const mover = (e) => {
    const caja = svg.getBoundingClientRect();
    const px = ((e.clientX - caja.left) / caja.width) * W;
    const periodo = periodos.reduce((a, b) => (Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a));
    const filas = territorios.map((t, i) => ({ t, i, o: t.serie.find((o) => o.periodo === periodo) })).filter((f) => f.o);
    const ancho = 24 + Math.max(periodo.length * 7, ...filas.map((f) => (f.t.nombre.length + 8) * 6.4));
    const alto = 22 + filas.length * 17;
    const gx = x(periodo) + 12 + ancho > W ? x(periodo) - 12 - ancho : x(periodo) + 12;
    capa.innerHTML = `<line class="guia" x1="${x(periodo)}" x2="${x(periodo)}" y1="${m.t}" y2="${svg.viewBox.baseVal.height - m.b}"/>
      ${filas.map((f) => `<circle cx="${x(periodo)}" cy="${y(f.o.valor)}" r="5" fill="${COLORES[f.i % COLORES.length]}" stroke="var(--panel)" stroke-width="2"/>`).join("")}
      <g class="globo" transform="translate(${gx},${m.t})"><rect width="${ancho}" height="${alto}" rx="7"/>
        <text x="10" y="16" font-weight="600">${periodo}</text>
        ${filas.map((f, k) => `<circle cx="14" cy="${30 + k * 17}" r="4" fill="${COLORES[f.i % COLORES.length]}"/><text x="24" y="${34 + k * 17}">${esc(f.t.nombre)}: ${fmt(f.o.valor)}</text>`).join("")}</g>`;
  };
  captura.addEventListener("pointermove", mover);
  captura.addEventListener("pointerleave", () => (capa.innerHTML = ""));
}

// ── interacción ────────────────────────────────────────────────────────────
function ajustarAltura() { campo.style.height = "auto"; campo.style.height = `${Math.min(campo.scrollHeight, 192)}px`; }
campo.addEventListener("input", ajustarAltura);
campo.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#redactor").requestSubmit(); }
});
$("#redactor").addEventListener("submit", (e) => {
  e.preventDefault();
  const texto = campo.value;
  campo.value = "";
  ajustarAltura();
  preguntar(texto);
});

document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-pregunta], [data-abrir], [data-borrar], [data-panel], [data-cita], [data-leer], [data-copiar], [data-copiar-paquete], [data-valorar], [data-repetir]");
  if (!el) return;
  if (el.dataset.pregunta) return preguntar(el.dataset.pregunta);
  if (el.dataset.abrir) { e.preventDefault(); return abrir(el.dataset.abrir); }
  if (el.dataset.borrar) return borrar(el.dataset.borrar);

  const cuerpo = el.closest(".ia-cuerpo");
  if (el.hasAttribute("data-repetir")) return preguntar(el.closest(".turno").dataset.preguntaOriginal);
  if (el.dataset.valorar) return valorar(el);
  if (el.dataset.panel) {
    const panel = $(`[data-contenido="${el.dataset.panel}"]`, cuerpo);
    const abrirlo = panel.hidden;
    panel.hidden = !abrirlo;
    el.setAttribute("aria-expanded", String(abrirlo));
  } else if (el.dataset.cita === "C") {
    const tarjeta = $(".tarjeta", cuerpo);
    if (!tarjeta) return;
    tarjeta.classList.add("resaltada");
    tarjeta.scrollIntoView({ block: "nearest", behavior: "smooth" });
    setTimeout(() => tarjeta.classList.remove("resaltada"), 1600);
  } else if (el.hasAttribute("data-copiar-paquete")) {
    const turno = conversaciones.find((c) => c.id === actual)?.turnos[+el.closest(".turno").dataset.turno];
    const p = turno?.datos.paquete_llm;
    if (!p) return;
    try { await navigator.clipboard.writeText(`INSTRUCCIONES\n${p.instrucciones}\n\nMENSAJE\n${p.mensaje}`); el.textContent = "Copiado"; }
    catch { el.textContent = "No se pudo copiar"; }
    setTimeout(() => (el.textContent = "Copiar lo que recibe el LLM"), 1500);
  } else if (el.dataset.cita) {
    const panel = $('[data-contenido="fuentes"]', cuerpo);
    panel.hidden = false;
    $('[data-panel="fuentes"]', cuerpo)?.setAttribute("aria-expanded", "true");
    const fuente = $(`[data-fuente="${el.dataset.cita}"]`, panel);
    fuente.classList.add("resaltada");
    fuente.scrollIntoView({ block: "nearest", behavior: "smooth" });
    setTimeout(() => fuente.classList.remove("resaltada"), 1600);
  } else if (el.hasAttribute("data-leer")) {
    const texto = el.previousElementSibling;
    texto.hidden = !texto.hidden;
    el.textContent = texto.hidden ? "Leer el fragmento" : "Ocultar el fragmento";
  } else if (el.hasAttribute("data-copiar")) {
    const textoPlano = [$(".texto", cuerpo)?.innerText,
      ...[...cuerpo.querySelectorAll(".fuente")].map((f) => `[${f.dataset.fuente}] ${$(".fuente-titulo", f).innerText} — ${$("a", f).href}`)]
      .filter(Boolean).join("\n");
    try { await navigator.clipboard.writeText(textoPlano); el.lastChild.textContent = "Copiado"; }
    catch { el.lastChild.textContent = "No se pudo copiar"; }
    setTimeout(() => (el.lastChild.textContent = "Copiar"), 1500);
  }
});

$("#nueva").addEventListener("click", nueva);
$("#nueva-barra").addEventListener("click", nueva);

// panel lateral: plegable en escritorio, desplegable encima en móvil
const movil = matchMedia("(max-width: 820px)");
function cerrarMenu() { app.classList.remove("menu-abierto"); $("#velo").hidden = true; }
$("#plegar").addEventListener("click", () => { app.classList.add("plegada"); escribir(CLAVE_PLEGADA, true); });
$("#desplegar").addEventListener("click", () => {
  if (movil.matches) { app.classList.add("menu-abierto"); $("#velo").hidden = false; }
  else { app.classList.remove("plegada"); escribir(CLAVE_PLEGADA, false); }
});
$("#velo").addEventListener("click", cerrarMenu);
if (leer(CLAVE_PLEGADA, false)) app.classList.add("plegada");

const hora = new Date().getHours();
$("#saludo").textContent = hora < 6 ? "Buenas noches" : hora < 14 ? "Buenos días" : hora < 21 ? "Buenas tardes" : "Buenas noches";
const esMac = /Mac|iPhone|iPad/.test(navigator.platform);
$("#atajo-nueva").textContent = esMac ? "⌘K" : "Ctrl K";

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); nueva(); }
  else if (e.key === "/" && document.activeElement !== campo && !e.target.closest("input, textarea")) { e.preventDefault(); campo.focus(); }
  else if (e.key === "Escape") cerrarMenu();
});

const alFinal = $("#al-final");
zona.addEventListener("scroll", () => {
  alFinal.hidden = !app.classList.contains("conversando") || zona.scrollHeight - zona.scrollTop - zona.clientHeight < 240;
});
alFinal.addEventListener("click", () => zona.scrollTo({ top: zona.scrollHeight, behavior: "smooth" }));

dibujarRosetas();
pintarHistorial();
cargarHistorial();
cargarEstado();
campo.focus();
