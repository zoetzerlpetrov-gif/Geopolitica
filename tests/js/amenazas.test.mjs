// Amenazas: severidad, país, enjambres, tsunami, auroras, Hoy No Circula, nuevos y filtros.
// Ejecutar:  node --test "tests/js/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { clasificar, paisDeLugar, indicePaises, paisEn, enjambres, radiosTsunami, lineasAurora, latAurora, hoyNoCircula,
  registrarVistos, claveDe, filtrar, ordenar, distanciaKm } from "../../js/amenazas.js";

const FRONTERAS = JSON.parse(readFileSync(new URL("../../data/base/countries-110m.geojson", import.meta.url)));
const pt = (props, c) => ({ type: "Feature", geometry: { type: "Point", coordinates: c }, properties: props });

test("severidad por capa", () => {
  assert.equal(clasificar("sismos", { mag: 7.2 }).sev, 5);
  assert.equal(clasificar("sismos", { mag: 4.6 }).ic, "");  // los sismos se ven como círculos por magnitud; ícono solo tsunami y enjambre
  assert.equal(clasificar("sismos", { mag: 3, tsunami: 1 }).tipo, "Tsunami");
  assert.equal(clasificar("ciclones", { layer: "storm", intensity_kt: 120 }).sev, 5);
  assert.equal(clasificar("ciclones", { layer: "storm", intensity_kt: 40 }).sev, 2);
  assert.equal(clasificar("gdacs", { alertlevel: "Orange", eventtype: "FL" }).sev, 4);
  assert.equal(clasificar("pronostico", { level: 0, temp_level: 2, temp_kind: "calor" }).tipo, "Calor extremo");
  assert.equal(clasificar("seguridad", { kind: "BLOQUEO" }).ic, "🚧");
  assert.equal(clasificar("nws", { severity: "Extreme", event: "Tornado Warning" }).sev, 5);
});

test("país: por nombre de USGS y por polígono", () => {
  assert.equal(paisDeLugar("12 km SW of Tecpan, Mexico"), "Mexico");
  assert.equal(paisDeLugar("Southern East Pacific Rise"), null);
  const idx = indicePaises(FRONTERAS);
  assert.equal(paisEn(idx, -99.13, 19.43), "MEX");
  assert.equal(paisEn(idx, 2.35, 48.85), "FRA");
  assert.equal(paisEn(idx, -140, 0), null); // océano
});

test("enjambre: 5 sismos en la misma celda de México; fuera de México no cuenta", () => {
  const cerca = [0, 1, 2, 3, 4].map((i) => pt({ mag: 3 + i * 0.2, time: i }, [-98.1 + i * 0.01, 16.5]));
  const e = enjambres([...cerca, pt({ mag: 5 }, [140, 35])]);
  assert.equal(e.length, 1);
  assert.equal(e[0].properties.eventos, 5);
  assert.equal(e[0].properties.mag_max, 3.8);
  assert.equal(enjambres([0, 1, 2, 3, 4].map(() => pt({ mag: 3 }, [140, 35]))).length, 0);
});

test("tsunami: tres anillos de 700, 1400 y 2100 km", () => {
  const r = radiosTsunami(pt({ place: "Chile", time: 0 }, [-72, -33]));
  assert.deepEqual(r.map((f) => f.properties._tsunami_radio), [1, 2, 3]);
  const [lon, lat] = r[0].geometry.coordinates[0];
  assert.ok(Math.abs(distanciaKm(-33, -72, lat, lon) - 700) < 5);
});

test("auroras: Kp 5 → 54.5°; líneas norte y sur, actual marcada", () => {
  assert.equal(latAurora(5), 54.5);
  const fc = lineasAurora(5.67);
  assert.ok(fc.features.some((f) => f.properties.actual && f.properties.hemisferio === "sur"));
  assert.equal(fc.features.length, 8);
});

test("Hoy No Circula en hora de la CDMX", () => {
  assert.match(hoyNoCircula(new Date("2026-10-05T18:00:00Z")).texto, /Amarillo: placas con terminación 5 y 6/); // lunes
  assert.match(hoyNoCircula(new Date("2026-10-09T18:00:00Z")).texto, /Azul/); // viernes
  assert.equal(hoyNoCircula(new Date("2026-10-11T18:00:00Z")).aplica, false); // domingo
  assert.match(hoyNoCircula(new Date("2026-10-06T03:00:00Z")).texto, /Amarillo/); // martes 03:00 UTC = lunes 21:00 en CDMX
});

test("nuevos: la primera carga no marca nada; lo que aparece después sí", () => {
  let r = registrarVistos({}, "sismos", ["a", "b"], 1000);
  assert.equal(r.nuevas.size, 0);
  r = registrarVistos(r.vistos, "sismos", ["a", "b", "c"], 2000);
  assert.deepEqual([...r.nuevas], ["c"]);
  r = registrarVistos(r.vistos, "sismos", ["a", "c"], 3000);
  assert.equal(r.nuevas.size, 0);
  const viejo = registrarVistos({ "_capa:x": 1, z: 1 }, "x", [], 8 * 86400000);
  assert.ok(!("z" in viejo.vistos)); // se olvida tras 7 días
});

test("clave estable, filtros y orden", () => {
  assert.equal(claveDe("sismos", { code: "us7000" }, { type: "Point", coordinates: [-99.123, 19.456] }), "sismos|us7000|-99.12,19.46");
  const L = [{ k: "a", sev: 2, pais: "MEX", tipo: "Sismo", lat: 19, lon: -99, t: 1 }, { k: "b", sev: 5, pais: "USA", tipo: "Tornado", lat: 35, lon: -97, t: 2 },
    { k: "c", sev: 3, pais: "MEX", tipo: "Sismo", lat: 17, lon: -96, t: 3 }];
  assert.deepEqual(filtrar(L, { sevMin: 3 }).map((a) => a.k), ["b", "c"]);
  assert.deepEqual(filtrar(L, { pais: "MEX", tipo: "Sismo" }).map((a) => a.k), ["a", "c"]);
  assert.deepEqual(filtrar(L, { zona: { lat: 19.4, lon: -99.1, radio_km: 100 } }).map((a) => a.k), ["a"]);
  assert.deepEqual(ordenar(L, new Set(["a"])).map((a) => a.k), ["a", "b", "c"]);
});

test("titulares del feed → lugar en México (ciudad antes que estado; apellidos no cuentan)", async () => {
  const { ubicarTitulo, feedAPuntos } = await import("../../js/amenazas.js");
  const est = JSON.parse(readFileSync(new URL("../../config/mx_estados.json", import.meta.url)));
  assert.equal(ubicarTitulo("Deslave bloquea la carretera Acapulco-Zihuatanejo", est).lugar, "Acapulco, Guerrero");
  assert.equal(ubicarTitulo("Bloqueo en la México-Toluca", est).lugar, "Toluca, Estado de México");
  assert.equal(ubicarTitulo("Balacera en Michoacán deja tres heridos", est).precision, "estado");
  assert.equal(ubicarTitulo("Miguel Hidalgo inauguró la obra", est), null);
  assert.equal(ubicarTitulo("Enfrentamiento en Hidalgo", est).lugar, "Hidalgo");
  const pts = feedAPuntos([{ title: "Secuestran a comerciante en Celaya", url: "https://x" }, { title: "Sin lugar", url: "https://y" }], est);
  assert.equal(pts.length, 1);
  assert.equal(pts[0].properties.kind, "SECUESTRO");
});

test("auroras: cuatro tramos de 90° que cubren una vuelta completa sin huecos", () => {
  const g = lineasAurora(5).features[0].geometry;
  assert.equal(g.type, "MultiLineString");
  assert.equal(g.coordinates.length, 4);
  assert.equal(g.coordinates[0][0][0], -180); assert.equal(g.coordinates[3].at(-1)[0], 180);
  for (let i = 1; i < 4; i++) assert.equal(g.coordinates[i][0][0], g.coordinates[i - 1].at(-1)[0]);  // tramos contiguos
});
test("ataques: ícono y tipo por arma", async () => {
  const { iconoArma } = await import("../../js/amenazas.js");
  assert.equal(iconoArma("Misiles o cohetes"), "🚀");
  assert.equal(iconoArma("Drones"), "🛸");
  assert.equal(iconoArma("Coche bomba"), "🚗");
  assert.equal(iconoArma("Bomba en carretera (IED)"), "💣");
  assert.equal(iconoArma(null), "");
  assert.deepEqual(clasificar("ataques", { arma: "Drones", severidad: 4 }), { sev: 4, tipo: "Ataque: Drones", ic: "🛸" });
  assert.equal(clasificar("crimen", { tipo: "Narcotráfico", arma: "Drones" }).ic, "🛸");
});

test("red y ciberseguridad: severidad de cortes, C2 y avisos ICS", () => {
  assert.equal(clasificar("cortes_internet", { en_curso: true, n_senales: 2 }).sev, 4);
  assert.equal(clasificar("cortes_internet", { en_curso: true, n_senales: 1 }).sev, 3);
  assert.equal(clasificar("cortes_internet", { en_curso: false }).sev, 2);
  assert.equal(clasificar("c2_botnets", { n: 536 }).sev, 4);
  assert.equal(clasificar("c2_botnets", { n: 3 }).sev, 1);
  assert.equal(clasificar("avisos_ics", { explotados: 1 }).sev, 4);
  assert.equal(clasificar("avisos_ics", { criticos: 2, explotados: 0 }).sev, 3);
});

test("índice oficial del SIMAT: bloque con categoría y estaciones; vacío si es viejo", async () => {
  const { simatHTML } = await import("../../js/amenazas.js");
  const d = { generado_utc: "2026-12-04T16:10:00Z", indice: "Mala", nivel: 2, contaminantes: "PM10,PM2.5", riesgo: "Alto", hora_reporte: "10:00 h",
    estaciones: [{ entidad: "CDMX", nivel: 2, categoria: "Mala" }, { entidad: "CDMX", nivel: 1, categoria: "Aceptable" }, { entidad: "CDMX", nivel: null }, { entidad: "Estado de México", nivel: 3 }] };
  const h = simatHTML(d, Date.parse("2026-12-04T16:30:00Z"));
  assert.match(h, /Mala/);
  assert.match(h, /1 de 2 estaciones con dato en «Mala»/);
  assert.equal(simatHTML(d, Date.parse("2026-12-04T20:00:00Z")), "");
  assert.equal(simatHTML({ ...d, indice: "<b>x" }, Date.parse("2026-12-04T16:30:00Z")).includes("<b>x"), false);
});

test("contingencia: aviso con boletín si está vigente; línea simple si no", async () => {
  const { contingenciaHTML } = await import("../../js/amenazas.js");
  const base = { generado_utc: "2026-12-04T19:00:00Z", hoy_no_circulan: "9 y 0" };
  const ahora = Date.parse("2026-12-04T19:30:00Z");
  const vig = contingenciaHTML({ ...base, contingencia: { vigente: true, fase: "Fase I", contaminante: "ozono", titulo: "SE MANTIENE…", boletin: 54, url: "https://www.aire.cdmx.gob.mx/x.pdf" } }, ahora);
  assert.match(vig, /Contingencia ambiental vigente: Fase I por ozono/);
  assert.match(vig, /Doble Hoy No Circula/);
  assert.match(vig, /9 y 0/);
  assert.match(contingenciaHTML({ ...base, contingencia: { vigente: false } }, ahora), /Sin contingencia/);
  assert.equal(contingenciaHTML(base, Date.parse("2026-12-05T19:30:00Z")), "");
});

test("concentraciones oficiales por estación: máximo, mediana y estaciones sobre el límite de ozono", async () => {
  const { concentracionesHTML } = await import("../../js/amenazas.js");
  const d = { generado_utc: "2026-12-04T21:00:00Z", estaciones: [{ clave: "TLI", lugar: "Tultitlán" }],
    concentraciones: { o3: { nombre: "Ozono (O₃)", unidad: "ppb", fecha: "2026-12-04", hora: 15, valores: { TLI: 155, ACO: 91, AJM: 80, BJU: 60 } },
      pm2: { nombre: "PM2.5", unidad: "µg/m³", fecha: "2026-12-04", hora: 15, valores: { PED: 43, MER: 20, UIZ: 30 } } } };
  const h = concentracionesHTML(d, Date.parse("2026-12-04T21:30:00Z"));
  assert.match(h, /máximo <b>155 ppb<\/b> \(muy mala\) en Tultitlán \(TLI\)/);
  assert.match(h, /mediana 86 ppb/);
  assert.match(h, /<b>2 de 4<\/b> sobre el límite de 1 h de la NOM-020 \(90 ppb\)/);
  assert.match(h, /PM2\.5<\/b>: máximo <b>43 µg\/m³<\/b> \(aceptable\) en Pedregal \(PED\) · mediana 30/);
  // Agrupado por entidad, CDMX primero, con nombre, municipio y color por categoría.
  assert.ok(h.indexOf("Ciudad de México") < h.indexOf("Estado de México"));
  assert.match(h, /<b>AJM<\/b><\/th><td>Ajusco Medio<br><span class="meta">Tlalpan<\/span>/);
  assert.match(h, /background:#ed2124;color:#fff" title="Muy mala">155</);
  assert.match(h, /class="conc-sd">—</);
  assert.match(h, /Extremadamente mala/);
  assert.match(h, /IMECA/);
  assert.equal(concentracionesHTML(d, Date.parse("2026-12-05T02:00:00Z")), "");
  assert.equal(concentracionesHTML({ generado_utc: d.generado_utc }), "");
  assert.ok(!concentracionesHTML({ ...d, estaciones: [{ clave: "TLI", lugar: "<img src=x>" }] }, Date.parse("2026-12-04T21:30:00Z")).includes("<img"));
  // Sigla fuera del catálogo: usa el lugar y la entidad del SIMAT, escapados.
  const raro = concentracionesHTML({ ...d, estaciones: [{ clave: "ZZZ", lugar: "<b>x</b>", entidad: "Hidalgo" }],
    concentraciones: { o3: { ...d.concentraciones.o3, valores: { ZZZ: 40 } } } }, Date.parse("2026-12-04T21:30:00Z"));
  assert.match(raro, /&lt;b&gt;x&lt;\/b&gt; \(ZZZ\)/);
  assert.match(raro, /<b>Hidalgo<\/b>/);
});

test("categoría de concentración según la NOM-172", async () => {
  const { categoriaConcentracion } = await import("../../js/amenazas.js");
  assert.equal(categoriaConcentracion("o3", 51), 0);
  assert.equal(categoriaConcentracion("o3", 52), 1);
  assert.equal(categoriaConcentracion("o3", 155), 3);
  assert.equal(categoriaConcentracion("o3", 200), 4);
  assert.equal(categoriaConcentracion("pm2", 43), 1);
  assert.equal(categoriaConcentracion("pm10", 116), 2);
  assert.equal(categoriaConcentracion("co", 3), null);
});

test("COVID-19: nivel, listas de la OMS, CDC y noticias traducidas, con todo escapado", async () => {
  const { covidHTML, covidResumen } = await import("../../js/amenazas.js");
  const d = { generado_utc: "2026-12-04T22:00:00Z", nivel: "atención", motivos: ["La OMS agregó PJ.2.1 a sus variantes bajo monitoreo (VUM) el 2026-11-19."],
    oms: { voc: [], voi: [{ linaje: "JN.1", designada: "2023-12-18", url: "https://www.who.int/a" }], vum: [{ linaje: "PJ.2.1", designada: "2026-11-19", url: "https://www.who.int/b" }] },
    cdc: { periodo: "2026-10-24", anterior: "2026-09-26", linajes: [{ linaje: "PJ.2.1", pct: 19.6, cambio: 11.1, estatus_oms: "VUM" }, { linaje: "TA.1", pct: 5.8, nuevo: true }] },
    variantes_en_noticias: [{ linaje: "PJ.2.1", notas: 3, estatus_oms: "VUM" }],
    noticias: [{ titulo: "La actividad de COVID-19 sube <script>", original: "COVID-19 activity rising", traducido: true, idioma: "en", medio: "a.com", fecha: "2026-12-04T10:00:00Z", url: "https://a/1", explicacion: "Reporta un aumento." }] };
  const h = covidHTML(d, Date.parse("2026-12-04T23:00:00Z"));
  assert.match(h, /Nivel: atención/);
  assert.match(h, /PJ\.2\.1<\/a> <span class="meta">\(2026-11-19\)<\/span> <span class="chip">nueva<\/span>/);
  assert.match(h, /<td>PJ\.2\.1<\/td><td>19\.6<\/td><td>▲ 11\.1<\/td><td>VUM<\/td>/);
  assert.match(h, /<td>TA\.1<\/td><td>5\.8<\/td><td><span class="chip">nuevo<\/span><\/td><td>—<\/td>/);
  assert.match(h, /traducido del inglés/);
  assert.ok(!h.includes("<script>") && h.includes("&lt;script&gt;"));
  assert.match(h, /De preocupación \(VOC\):<\/b> ninguna/);
  assert.match(covidHTML(d, Date.parse("2026-12-06T00:00:00Z")), /dato del 2026-12-04 22:00 UTC/);
  assert.match(covidHTML(null), /Sin datos/);
  assert.match(covidResumen(d), /^atención/);
});

test("COVID-19: el bloque del mapa importa sus funciones (antes usaba una «A» de otra función y fallaba para todos)", async () => {
  const fs = await import("node:fs");
  const app = fs.readFileSync(new URL("../../js/app.js", import.meta.url), "utf8");
  const bloque = app.slice(app.indexOf('$("b-covid")'), app.indexOf("iniciarAireVDM().catch"));
  assert.match(bloque, /import\("\.\/amenazas\.js"\)/);
  assert.match(bloque, /tu plan no incluye/);  // el aviso de plan solo sale con un 403 real
});
