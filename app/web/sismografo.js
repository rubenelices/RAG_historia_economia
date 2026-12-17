// La marca de la web es un sismógrafo de la economía mundial: un anillo con el crecimiento
// de cada año de 1900 a 2022. Hacia fuera, los años en que se creció; hacia dentro, las
// crisis (1914, 1930-1932, 1945, 2009 y 2020 son los picos más hondos).
//
// Dato: mediana del crecimiento anual del PIB real por habitante de los 35 países con serie
// completa en Maddison Project Database (maddison:gdppc en economia.db), en %. Se calcula en
// Python y se copia aquí redondeado a un decimal, para no recalcularlo en el navegador.
//
// Mientras el sistema piensa, la línea se va trazando año a año con una aguja en la punta y el
// anillo gira despacio, como el tambor de un sismógrafo; al llegar la respuesta se detiene.
const CRECIMIENTO_1900_2022 = [
  1, 0.7, 0.5, 0.9, 0.5, 1.1, 3, 1.9, 0, 1.3, 1.8, 1.8, 2.3, 1.6, -4, -1.4, 2.3, -1.8, -2.5, 2,
  3.4, -0.4, 7.3, 3.5, 3.6, 2.8, 2.2, 2.7, 3.7, 2.7, -3.1, -4.1, -3.5, 2.8, 3.9, 3.5, 3.3, 4.5, 0.1, 3.4,
  -0.3, 2.1, -0.5, 2.1, 2.1, -2.8, 5.6, 2.2, 4.1, 3.1, 4.5, 4.4, 1.9, 2.9, 4, 4.7, 2.9, 2.7, 1.4, 3.3,
  4.8, 4.3, 3.4, 3.2, 4.8, 3.7, 3.7, 2.6, 3.6, 4.3, 3.8, 3.1, 3.6, 4.3, 2.6, 0.7, 3.4, 2.2, 2.8, 3.3,
  2, 0.5, -0.2, 1.2, 2.5, 2.4, 2.3, 2.2, 2.2, 1.9, 1, 1.6, 1.3, 0.9, 3.3, 2.7, 2.8, 3.6, 3.2, 3.2,
  3.7, 1.6, 1.2, 1.3, 3.7, 2.7, 4, 3.7, 1.6, -3.6, 2.4, 2.4, 1, 0.6, 1.1, 1.5, 1.1, 1.8, 1.4, 0.8,
  -6.2, 4.8, 2.4,
];

// Empieza arriba (1900) y avanza en el sentido de las agujas del reloj hasta 2022.
const TRAZA_SISMOGRAFO = CRECIMIENTO_1900_2022.map((v, i, todos) => {
  const angulo = -Math.PI / 2 + (i / todos.length) * 2 * Math.PI;
  const radio = 31 + Math.max(-6.5, Math.min(6, v)) * 2.4;
  return `${i ? "L" : "M"}${(radio * Math.cos(angulo)).toFixed(2)} ${(radio * Math.sin(angulo)).toFixed(2)}`;
}).join("") + "Z";

function sismografo(grosor) {
  return `<circle class="sismo-base" r="31" fill="none" stroke="currentColor" stroke-width="${grosor * 0.45}"/>`
    + `<path class="sismo-linea" d="${TRAZA_SISMOGRAFO}" pathLength="1" fill="none" stroke="currentColor" stroke-width="${grosor}" stroke-linejoin="round"/>`
    + `<circle class="sismo-aguja" r="${grosor * 1.6}" fill="currentColor" style="offset-path: path('${TRAZA_SISMOGRAFO}')"/>`;
}
