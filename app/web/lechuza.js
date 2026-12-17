// La marca de la web es la lechuza de Atenea, la del tetradracma de Atenas (siglo V a. C.), la
// moneda más famosa de la Antigüedad: la lechuza era el símbolo de la sabiduría y la moneda, el
// dinero que circulaba por todo el Mediterráneo. Conocimiento y economía en una sola imagen.
// Está dibujada aquí en SVG: disco azul, greca griega alrededor y la lechuza arcaica en relieve
// (corona de bolitas, ojos concéntricos, ala a rayas, pecho de plumas redondas y rama de olivo).
// En tamaños pequeños se oculta la greca (estilos.css) y queda el canto de la moneda.
function moneda() {
  const C = (x, y, r, cls) => `<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="${r}" class="${cls}"/>`;
  let s = `<circle r="49.5" class="m-fondo"/>`;
  // greca: anillos interior y exterior y una llave por tramo, en coordenadas polares
  const N = 18, rin = 38.6, rout = 46.6, llave = [[0,0],[0,.82],[.8,.82],[.8,.2],[.32,.2],[.32,.58],[.56,.58]];
  s += `<circle r="${rout + 1.2}" class="m-linea" stroke-width="1.6"/><circle r="${rin - 0.9}" class="m-linea" stroke-width="1.4"/>`;
  for (let i = 0; i < N; i++) {
    let d = "";
    for (let k = 0; k < llave.length; k++) {
      const [a0, r0] = llave[k], [a1, r1] = llave[Math.min(k + 1, llave.length - 1)];
      const pasos = k + 1 < llave.length && r0 === r1 ? 6 : 1;
      for (let p = 0; p < (k + 1 < llave.length ? pasos : 1); p++) {
        const a = a0 + (a1 - a0) * p / pasos, r = r0 + (r1 - r0) * p / pasos;
        const t = -Math.PI / 2 + (i + a) * 2 * Math.PI / N, R = rin + r * (rout - rin);
        d += `${d ? "L" : "M"}${(R * Math.cos(t)).toFixed(2)} ${(R * Math.sin(t)).toFixed(2)}`;
      }
    }
    s += `<path d="${d}" class="m-linea m-greca" stroke-width="1.5"/>`;
  }
  // olivo a la derecha
  s += `<path d="M14 31 C21 22 24 12 23 2" class="m-linea" stroke-width="1.6"/>`;
  [[23.2, 1, -10], [26.5, 8, 40], [20.5, 10.5, -45], [25.5, 16, 50], [19.2, 19.5, -50]].forEach(([x, y, a]) => {
    s += `<ellipse cx="${x}" cy="${y}" rx="1.9" ry="4.4" transform="rotate(${a} ${x} ${y})" class="m-relieve"/>`;
  });
  // cola y patas
  s += `<path d="M-13 20 L-20 33 L-16.5 34 Z M-9 22 L-14 35 L-10.5 35.5 Z M-5 24 L-8 36 L-4.6 36 Z" class="m-relieve"/>`;
  s += `<rect x="-6.5" y="23" width="4.4" height="12" rx="2" class="m-relieve"/><rect x="3.5" y="23" width="4.4" height="12" rx="2" class="m-relieve"/>`;
  s += `<path d="M-6 29.5 h3.4 M4 29.5 h3.4" class="m-corte" stroke-width="0.9"/>`;
  s += `<path d="M-10 36.5 q5.6 -3.4 10 0 z M1 36.5 q5.6 -3.4 10 0 z" class="m-relieve"/>`;
  // cuerpo y ala rayada (la espalda, a la izquierda)
  s += `<path d="M-15 0 C-17 12 -12 24 1 26 C12 27 17 17 15 4 C13 -3 6 -5 0 -5 C-7 -5 -13 -4 -15 0 Z" class="m-relieve"/>`;
  s += `<path d="M-15 0 C-16 9 -14 17 -9 22 C-5 14 -2 6 3 -2 C-3 -4 -10 -4 -15 0 Z" class="m-corte" stroke-width="1.2" fill="none"/>`;
  s += `<path d="M-14 6 L-1 0 M-14.5 11 L-3 5 M-13 16 L-5 11 M-11 20 L-7 17" class="m-corte" stroke-width="1.1"/>`;
  // pecho de plumas redondas
  [[4,2],[9,3.5],[2,7],[7,8],[12,9],[0,12.5],[5,13],[10,14.5],[3,18.5],[8,19.5],[12.5,19.5],[6,24]].forEach(([x, y]) => { s += C(x, y, 2.15, "m-pluma"); });
  // cabeza con corona de bolitas
  for (let k = 0; k <= 10; k++) {
    const t = Math.PI * (1.05 + 0.9 * k / 10);
    s += C(2 + 17.5 * Math.cos(t), -13 + 14.5 * Math.sin(t), 2.7, "m-relieve");
  }
  s += `<ellipse cx="2" cy="-12" rx="16.5" ry="12.5" class="m-relieve"/>`;
  // ojos concéntricos y pico
  for (const x of [-5, 9]) s += C(x, -13, 6.4, "m-hueco") + C(x, -13, 4.7, "m-relieve") + C(x, -13, 2.9, "m-hueco") + C(x, -13, 1.2, "m-relieve");
  s += `<path d="M2 -9.5 C4.5 -9.5 5 -5.5 3 -2.5 C1.5 -4 0 -6.5 2 -9.5 Z" class="m-relieve m-borde"/>`;
  return s;
}
