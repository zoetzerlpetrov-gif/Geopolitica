import { ICONOS_SITIO } from "./polos.js";
// Lógica pura de las capas de riesgo:
// severidad 1–5, tipo, ícono y país de cada objeto; enjambres sísmicos, radios de tsunami, óvalo de
// auroras, Hoy No Circula y registro de eventos nuevos. Sin DOM ni mapa: se prueba en node.

export const SEVERIDADES = [
  [1, "Informativa"], [2, "Baja"], [3, "Media"], [4, "Alta"], [5, "Extrema"],
];
export const COLOR_SEV = { 1: "#6f8a82", 2: "#2E9E6E", 3: "#E0A100", 4: "#E2711D", 5: "#D23B3B" };

const lim = (n) => Math.max(1, Math.min(5, Math.round(n)));

// Fenómenos anómalos (nunca cuentan como amenaza): las noticias y los casos históricos llevan ícono; el catálogo
// curado va en círculos con el color de su nivel de respaldo.
export function iconoAnomalia(capaId, p = {}) {
  const fauna = {prehistoric:"🦖", mythical:"🐉", cryptid:"🐾"}[p.tipo];
  if (fauna && (capaId === "anom_recientes" || capaId === "anom_archivo" || capaId === "anom_historicos" || /^anom_t_(prehistoric|mythical|cryptid)$/.test(capaId))) return fauna;
  if (capaId !== "anom_recientes" && capaId !== "anom_historicos") return "";
  return p.tipo === "crop" ? "🌾" : /lights/.test(p.tipo || "") ? "✨" : "🛸";
}

/** Severidad, tipo e ícono de un objeto según su capa. */
export function clasificar(capa, p = {}, geom = null) {
  if (p.es_area) return { sev: 0, tipo: "Área aproximada", ic: "" };  // el área acompaña a sus puntos: no es otra alerta
  if (capa.startsWith("corp_")) { const n = Number(p.n_7d || 0); return { sev: n >= 6 ? 3 : n >= 2 ? 2 : 1, tipo: `Corporativo: ${p.cat_nombre || "nota"}`, ic: p.icono || "🏢" }; }
  if (capa.startsWith("anom_")) return { sev: 1, tipo: "Fenómeno anómalo (reporte)", ic: iconoAnomalia(capa, p) };
  if (capa === "cortes") return { sev: p.programado ? 1 : p.severe ? 3 : 2, tipo: /AGUA/.test(p.kind || "") && !/LUZ/.test(p.kind || "") ? "Corte de agua" : "Apagón", ic: /LUZ/.test(p.kind || "") ? "⚡" : "💧" };
  if (capa.startsWith("polos_")) return { sev: 1, tipo: "Polos", ic: capa === "polos_sitios" ? ICONOS_SITIO[p.kind] || "" : capa === "polos_icebergs" ? "🧊" : "" };
  if (capa.startsWith("vial_")) return { sev: Math.max(1, Math.min(5, p.severidad || 2)), tipo: p.tipo || "Carreteras y calles",
    ic: { robo_carga: "🚛", robo_publico: "🚌", robo_vehiculo: "🚗", caseta: "🎫", bloqueo: "🚧", protesta: "📢", paro: "✊", protesta_violenta: "🔥" }[p.st] || "" };
  if (capa.startsWith("trenes")) return { sev: (p.retraso_min ?? 0) >= 30 ? 2 : 1, tipo: "Tren en circulación", ic: "" };
  switch (capa) {
    case "sismos": {
      const m = p.mag || 0;
      if (p._enjambre) return { sev: 3, tipo: "Enjambre sísmico", ic: "🔁" };
      if (p._tsunami_radio) return { sev: 4, tipo: "Tsunami (alcance estimado)", ic: "" };
      return { sev: p.tsunami ? 5 : m >= 7 ? 5 : m >= 6 ? 4 : m >= 5 ? 3 : m >= 4 ? 2 : 1, tipo: p.tsunami ? "Tsunami" : "Sismo", ic: p.tsunami ? "🌊" : "" };
    }
    case "ciclones": {
      if (p.kind === "cono") return { sev: 3, tipo: "Ciclón tropical", ic: "" };
      if (p.kind === "aviso_costa") return { sev: lim(1 + (p.aviso_nivel || 2)), tipo: "Ciclón tropical", ic: "" };
      const kt = Number(p.intensity_kt || p.wind_kt || 0);
      const sev = kt >= 113 ? 5 : kt >= 83 ? 4 : kt >= 64 ? 3 : kt >= 34 ? 2 : 1;  // Saffir-Simpson: cat. 4+ (113 kt) = 5, cat. 2-3 = 4, cat. 1 = 3, tormenta tropical = 2
      const ic = p.layer === "storm" ? "🌀" : "";
      return { sev: p.layer === "storm" ? Math.max(sev, 2) : sev, tipo: "Ciclón tropical", ic };
    }
    case "incendios": {
      const frp = Number(p.frp || 0);
      return { sev: frp >= 300 ? 4 : frp >= 100 ? 3 : frp >= 20 ? 2 : 1, tipo: "Incendio", ic: "" };
    }
    case "gdacs": {
      const l = String(p.alertlevel || "green").toLowerCase();
      const ics = { EQ: "🫨", TC: "🌀", FL: "🌊", VO: "🌋", DR: "🏜️", WF: "🔥", TS: "🌊" };
      return { sev: l === "red" ? 5 : l === "orange" ? 4 : 2, tipo: `Desastre: ${p.type_label || p.eventtype || "GDACS"}`, ic: ics[String(p.eventtype || "").toUpperCase()] || "⚠️" };
    }
    case "pronostico": {
      const lv = Number(p.level || 0), tl = Number(p.temp_level || 0);
      const sev = lim(1 + Math.max(lv, tl));
      const tipo = tl > lv ? (p.temp_kind === "calor" ? "Calor extremo" : "Frío extremo") : "Lluvia y viento";
      return { sev, tipo, ic: lv >= 1 ? ["🌤️", "🌧️", "⛈️", "🔴", "🟣"][Math.min(4, lv)] : "" };
    }
    case "aire": return { sev: lim(1 + Math.min(4, Number(p.level || 0))), tipo: "Calidad del aire", ic: "" };
    case "volcanes": return { sev: Math.max(p.ash_active ? 4 : 1, sevAlertaVolcan(p) || 2), tipo: "Volcán", ic: "🌋" };
    case "seguridad": {
      const k = String(p.kind || "OTRO").toUpperCase();
      const ics = { BLOQUEO: "🚧", SECUESTRO: "❗", VIOLENCIA: "💥", ASALTO: "🛑", EXTORSION: "💰" };
      return { sev: ["VIOLENCIA", "SECUESTRO"].includes(k) ? 4 : 3, tipo: `Seguridad: ${k.toLowerCase()}`, ic: ics[k] || "📍" };
    }
    case "severo": {
      const k = String(p.kind || "").toUpperCase();
      if (k === "TORNADO" || k === "TROMBA MARINA") return { sev: p.severe ? 4 : 3, tipo: k === "TORNADO" ? "Tornado" : "Tromba marina", ic: "🌪️" };
      return { sev: p.severe ? 4 : 2, tipo: "Granizo y tormenta", ic: "🧊" };
    }
    case "deslaves": return { sev: 3, tipo: "Deslave", ic: "⛰️" };
    case "tsunamis": {
      if (p.k === "epicentro") return { sev: Math.max(2, Math.min(5, p.nivel ?? 2)), tipo: `Tsunami: ${p.categoria || "boletín"}`, ic: "🌊" };
      if (p.k === "observacion") return { sev: p.amplitud_m >= 1 ? 5 : p.amplitud_m >= 0.3 ? 4 : 3, tipo: "Tsunami: ola medida", ic: "" };
      return { sev: 3, tipo: p.k === "llegada" ? "Tsunami: llegada estimada" : "Tsunami", ic: "" };
    }
    case "nws": {
      const s = { Extreme: 5, Severe: 4, Moderate: 3, Minor: 2 }[p.severity] || 1;
      return { sev: s, tipo: `Alerta EUA: ${p.event || "aviso"}`, ic: "" };
    }
    case "cortes_internet": return { sev: p.en_curso ? (p.n_senales >= 2 ? 4 : 3) : 2, tipo: "Corte de internet", ic: p.en_curso ? "📵" : "" };
    case "c2_botnets": { const n = Number(p.n || 0); return { sev: n >= 100 ? 4 : n >= 25 ? 3 : n >= 5 ? 2 : 1, tipo: "Servidores C2 de botnets", ic: "" }; }
    case "radiacion": return p.k === "sitio" ? { sev: 1, tipo: "Sitio con radiación histórica", ic: p.tipo === "pruebas" ? "💥" : "☢️" }
      : { sev: { muy_alto: 4, alto: 3, elevado: 2 }[p.nivel] || 1, tipo: "Radiación medida (sensor)", ic: "" };
    case "estafas": return { sev: 1, tipo: "Estafas: alertas y prevención", ic: "🛡️" };
    case "ciberataques": { const n = Number(p.n_7d || 0); return { sev: n >= 6 ? 4 : n >= 3 ? 3 : n >= 1 ? 2 : 1, tipo: `Ciberataque: ${p.tipo_nombre || "reporte"}`, ic: p.icono || "💻" }; }
    case "avisos_ics": return { sev: p.explotados ? 4 : p.criticos ? 3 : 2, tipo: "Avisos ICS/SCADA", ic: "" };
    case "avisos_europa": return { sev: { 2: 2, 3: 4, 4: 5 }[p.nivel] || 2, tipo: `Aviso Europa: ${(Array.isArray(p.tipos) ? p.tipos[0] : "") || "clima"}`, ic: "" };
    case "lanzamientos": return { sev: 1, tipo: "Lanzamiento espacial", ic: "🚀" };
    case "frentes": return { sev: (p.kind === "frio" || (p.kind === "zona" && p.de === "frio")) && p.toca_mexico ? 2 : 1,
      tipo: { frio: "Frente frío", calido: "Frente cálido", estacionario: "Frente estacionario", ocluido: "Frente ocluido", alta: "Alta presión", baja: "Baja presión",
        zona: "Zona de influencia de un frente", tentativo_12h: "Posición tentativa de un frente" }[p.kind] || "Vaguada", ic: "" };
    case "nortes": return { sev: 1 + (p.nivel || 0), tipo: p.nivel ? "Evento de Norte" : "Sin Norte", ic: "" };
    case "calor": return { sev: p.onda_calor ? 1 + (p.calor_nivel || 1) : 2, tipo: p.onda_calor ? "Onda de calor" : "Índice de calor alto", ic: p.calor_nivel >= 3 ? "🌡️" : "" };
    case "frio": return { sev: 1 + (p.frio_nivel || 0), tipo: p.ola_frio ? "Ola de frío" : "Helada", ic: p.frio_nivel >= 3 ? "🥶" : "" };
    case "niebla": return { sev: 2, tipo: "Niebla", ic: "" };
    case "anticiclones": return { sev: p.kind === "domo" ? 3 : p.kind === "bloqueo" ? 2 : 1, tipo: p.kind === "domo" ? "Domo de calor" : p.kind === "bloqueo" ? "Bloqueo atmosférico" : "Anticiclón en altura", ic: "" };
    case "mar_fondo": return { sev: 1 + (p.nivel || 0), tipo: p.nivel ? "Mar de fondo" : "Oleaje normal", ic: "" };
    case "enso": return { sev: 1, tipo: "El Niño / La Niña", ic: "" };
    case "neo": return { sev: p.dist_ld < 1 ? 2 : 1, tipo: "Asteroide cercano", ic: "" };
    case "cielo": return { sev: 1, tipo: p.kind === "cometa" ? "Cometa" : "Lluvia de estrellas", ic: "" };
    case "bolidos": return { sev: 1, tipo: "Bólido", ic: "" };
    case "auroras": return { sev: p.actual ? 2 : 1, tipo: "Aurora", ic: "" };
    case "crimen": return { sev: lim(p.severidad || 3), tipo: p.tipo || "Crimen organizado", ic: iconoArma(p.arma) || { Terrorismo: "💣", "Crimen organizado": "🕴️", Narcotráfico: "💊", Mafia: "🎩" }[p.tipo] || "🕴️" };
    case "ataques": return { sev: lim(p.severidad || 3), tipo: `Ataque: ${p.arma || "armado"}`, ic: iconoArma(p.arma) || "💥" };
    case "zonas_afectadas": return { sev: lim(p.sev_max || 3), tipo: "Zona posiblemente afectada", ic: "" };
    case "emergencias_aereas": {
      if (p.kind === "rastro") return { sev: 3, tipo: "Emergencia aérea", ic: "" };
      if (p.kind === "prensa") return { sev: 3, tipo: "Emergencia aérea (reporte de prensa)", ic: "📰" };
      const s = p.squawk === "7500" ? 5 : p.squawk === "7700" ? 4 : 3;
      return { sev: p.activo ? s : Math.max(2, s - 1), tipo: `Emergencia aérea: ${p.codigo_texto || p.squawk}`, ic: p.squawk === "7500" ? "🚨" : "✈️" };
    }
    case "avisos_nauticos": return { sev: lim(p.sev || 2), tipo: `Aviso náutico: ${p.categoria_texto || "seguridad"}`,
      ic: p.kind === "punto" ? { pirateria: "🏴‍☠️", minas_misiles: "💣", rescate: "🛟", gnss: "📡", militar_espacial: "🎯" }[p.categoria] || "⚓" : "" };
    case "gfw_apagados": return { sev: p.alerta ? 4 : p.horas >= 72 ? 3 : 2, tipo: "Barco con AIS apagado", ic: "" };
    case "gfw_encuentros": return { sev: p.alerta ? 4 : p.riesgo ? 3 : 2, tipo: p.transbordo ? "Posible transbordo en el mar" : "Encuentro entre barcos", ic: "" };
    case "conflictos_zonas": return { sev: p.intensidad === "alta" ? 4 : 3, tipo: "Zona de conflicto", ic: "" };
    case "desplazamiento_origen": return { sev: 1, tipo: "Desplazamiento forzado (origen)", ic: "" };
    case "desplazamiento_acogida": return { sev: 1, tipo: "Refugiados acogidos", ic: "" };
    case "creadores": return { sev: 1, tipo: "Creadores de contenido", ic: "" };
    case "zonas_horarias": return { sev: 1, tipo: `Zona horaria ${p.utc || ""}`.trim(), ic: "" };
    case "salud_oficial": return { sev: p.nivel >= 4 || p.grupo === "grave" ? 4 : (p.nivel || 2), tipo: `Brote: ${p.enfermedad}`, ic: "🦠" };
    case "salud_noticias": return { sev: p.grupo === "grave" || p.grupo === "laboratorio" || p.severe ? 3 : 2, tipo: `Señal de brote: ${p.enfermedad}`, ic: "" };
    case "gfw_merodeo": return { sev: p.alerta ? 3 : 2, tipo: "Buque refrigerado merodeando", ic: "" };
    case "gfw_pesca_mx": return { sev: p.anp_sin_pesca ? 4 : p.extranjero ? 3 : 1, tipo: p.anp_sin_pesca ? "Pesca en área protegida sin pesca" : p.extranjero ? "Pesca de barco extranjero en aguas de México" : "Pesca aparente", ic: "" };
    case "gfw_puertos_mx": return { sev: 1, tipo: "Puerto: visitas de barcos de pesca y carga refrigerada", ic: "" };
    case "trafico_maritimo": return { sev: 1, tipo: p.tipo === "estrecho" ? "Estrecho: barcos contados" : "Puerto: barcos contados", ic: "" };
    case "gfw_radar_mx": return { sev: p.detecciones >= 10 ? 3 : 2, tipo: "Barcos sin AIS vistos por radar", ic: "" };
    case "perturbaciones": {
      const n = p.nivel_7d || p.nivel_2d;
      return { sev: n === "alta" ? 4 : n === "media" ? 3 : 2, tipo: "Perturbación tropical", ic: p.kind.startsWith("ubicacion") ? "🌀" : "" };
    }
    default: return { sev: 1, tipo: capa, ic: "" };
  }
}

// ---------------------------------------------------------------- sismos, ciclones y volcanes
/** Escala visual de sismos por magnitud: [desde, color, radio px, etiqueta]. La energía crece ~32 veces por grado. */
export const ESCALA_SISMO = [
  [7, "#6A1B9A", 26, "M7+ · mayor"], [6, "#C62828", 19, "M6–6.9 · fuerte"], [5, "#EF6C00", 13, "M5–5.9 · moderado"],
  [4, "#F9A825", 9, "M4–4.9 · ligero"], [3, "#9CCC65", 6, "M3–3.9 · menor"], [-9, "#B0BEC5", 4, "M<3 · micro"],
];
export function estiloSismo(mag) {
  const m = Number(mag) || 0;
  const [, c, r] = ESCALA_SISMO.find(([desde]) => m >= desde);
  return { c, r };
}

/** Categoría Saffir-Simpson por viento sostenido (nudos). n: 0 depresión, 0.5 tormenta, 1–5 categoría. */
export function categoriaCiclon(kt) {
  const v = Number(kt) || 0;
  if (!v) return null;
  if (v >= 137) return { n: 5, texto: "Categoría 5" };
  if (v >= 113) return { n: 4, texto: "Categoría 4" };
  if (v >= 96) return { n: 3, texto: "Categoría 3" };
  if (v >= 83) return { n: 2, texto: "Categoría 2" };
  if (v >= 64) return { n: 1, texto: "Categoría 1" };
  if (v >= 34) return { n: 0.5, texto: "Tormenta tropical" };
  return { n: 0, texto: "Depresión tropical" };
}

/**
 * Severidad 1–5 a partir de la alerta oficial del volcán: semáforo de CENAPRED (Verde, Amarillo Fase 1–3,
 * Rojo Fase 1–2) o nivel de USGS (NORMAL, ADVISORY, WATCH, WARNING). null si no hay alerta.
 */
export function sevAlertaVolcan(p = {}) {
  const sem = String(p.semaforo || "").toLowerCase(), fase = Number(p.fase) || 1;
  if (sem === "verde") return 1;
  if (sem === "amarillo") return fase >= 3 ? 4 : fase === 2 ? 3 : 2;
  if (sem === "rojo") return 5;
  return { NORMAL: 1, ADVISORY: 2, WATCH: 4, WARNING: 5 }[String(p.nivel_usgs || "").toUpperCase()] || null;
}

/** Punto a `km` de [lon, lat] con rumbo `grados` (0 = norte, 90 = este), sobre la esfera. */
export function destino([lon, lat], grados, km) {
  const d = km / 6371, b = (grados * Math.PI) / 180, f1 = (lat * Math.PI) / 180, l1 = (lon * Math.PI) / 180;
  const f2 = Math.asin(Math.sin(f1) * Math.cos(d) + Math.cos(f1) * Math.sin(d) * Math.cos(b));
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(f1), Math.cos(d) - Math.sin(f1) * Math.sin(f2));
  return [+((l2 * 180) / Math.PI).toFixed(4), +((f2 * 180) / Math.PI).toFixed(4)];
}

/** Rumbo hacia donde va el viento (el viento meteorológico se reporta «desde»). */
export const haciaDonde = (desde) => (Number(desde) + 180) % 360;
const RUMBOS = ["norte", "noreste", "este", "sureste", "sur", "suroeste", "oeste", "noroeste"];
export const nombreRumbo = (g) => RUMBOS[Math.round((((g % 360) + 360) % 360) / 45) % 8];

/**
 * Cono por donde se movería la ceniza si llega a esa altura: desde el cráter, hacia donde sopla el viento,
 * con abertura de ±`abertura`° y largo = velocidad × horas. Es una aproximación de trayectoria, no un modelo
 * de dispersión (no considera cambios de viento en el tiempo, caída de partículas ni mezcla entre capas).
 */
export function conoCeniza(origen, vientoDesde, kmh, horas, abertura = 15) {
  const rumbo = haciaDonde(vientoDesde), largo = Math.max(1, kmh * horas);
  const arco = [];
  for (let a = -abertura; a <= abertura; a += 5) arco.push(destino(origen, rumbo + a, largo));
  return { type: "Polygon", coordinates: [[origen, ...arco, origen]], rumbo, largo };
}

/** Ícono según el tipo de arma detectado (misiles, drones, bombas…). */
export function iconoArma(arma) {
  if (!arma) return "";
  const a = arma.toLowerCase();
  return a.includes("misil") ? "🚀" : a.includes("dron") ? "🛸" : a.includes("suicida") ? "💥" : a.includes("coche") ? "🚗" : a.includes("bomba") || a.includes("explosivo") || a.includes("ied") ? "💣"
    : a.includes("aéreo") ? "✈️" : a.includes("artiller") ? "🎯" : a.includes("nuclear") || a.includes("química") || a.includes("destrucción") ? "☢️" : "💥";
}

/** País de una descripción de USGS («12 km SW of Tecpan, Mexico» → «Mexico»). */
export function paisDeLugar(place) {
  const m = /,\s*([^,]+)$/.exec(place || "");
  return m ? m[1].trim() : null;
}

// ---------------------------------------------------------------- país por coordenada
function enAnillo(x, y, anillo) {
  let dentro = false;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
    const [xi, yi] = anillo[i], [xj, yj] = anillo[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) dentro = !dentro;
  }
  return dentro;
}

/** Índice de países (GeoJSON con properties.iso3) con cajas para descartar rápido. */
export function indicePaises(fc) {
  return fc.features.map((f) => {
    const polis = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    let o = 180, s = 90, e = -180, n = -90;
    for (const p of polis) for (const [x, y] of p[0]) { o = Math.min(o, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
    return { iso3: f.properties.iso3, polis, caja: [o, s, e, n] };
  });
}

/** ISO3 del país que contiene [lon, lat], o null (mar). */
export function paisEn(indice, lon, lat) {
  for (const p of indice) {
    const [o, s, e, n] = p.caja;
    if (lon < o || lon > e || lat < s || lat > n) continue;
    for (const poli of p.polis) {
      if (enAnillo(lon, lat, poli[0]) && !poli.slice(1).some((h) => enAnillo(lon, lat, h))) return p.iso3;
    }
  }
  return null;
}

// ---------------------------------------------------------------- sismos: enjambres y tsunami
const R = 6371;
export function distanciaKm(lat1, lon1, lat2, lon2) {
  const r = Math.PI / 180;
  const a = Math.sin(((lat2 - lat1) * r) / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

/** Posibles enjambres sísmicos en México: 5 o más sismos en una celda de ~50 km (heurística propia). */
export function enjambres(features, { celda = 0.45, minimo = 5, caja = [-119, 14, -85, 33] } = {}) {
  const celdas = new Map();
  for (const f of features) {
    const [lon, lat] = f.geometry.coordinates;
    if (lon < caja[0] || lon > caja[2] || lat < caja[1] || lat > caja[3]) continue;
    const k = `${Math.round(lat / celda)}_${Math.round(lon / celda)}`;
    if (!celdas.has(k)) celdas.set(k, []);
    celdas.get(k).push(f);
  }
  return [...celdas.values()].filter((c) => c.length >= minimo).map((c) => {
    const lat = c.reduce((s, f) => s + f.geometry.coordinates[1], 0) / c.length;
    const lon = c.reduce((s, f) => s + f.geometry.coordinates[0], 0) / c.length;
    const max = Math.max(...c.map((f) => f.properties.mag || 0));
    return { type: "Feature", geometry: { type: "Point", coordinates: [+lon.toFixed(3), +lat.toFixed(3)] },
      properties: { _enjambre: true, eventos: c.length, mag_max: max, place: `Posible enjambre sísmico (${c.length} eventos)`, time: Math.max(...c.map((f) => f.properties.time || 0)) } };
  });
}

/** Círculo geodésico (LineString) de `km` alrededor de [lon, lat]. */
export function circuloKm([lon, lat], km, n = 64) {
  const d = km / R, f1 = (lat * Math.PI) / 180, l1 = (lon * Math.PI) / 180, pts = [];
  for (let i = 0; i <= n; i++) {
    const b = (2 * Math.PI * i) / n;
    const f2 = Math.asin(Math.sin(f1) * Math.cos(d) + Math.cos(f1) * Math.sin(d) * Math.cos(b));
    const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(f1), Math.cos(d) - Math.sin(f1) * Math.sin(f2));
    pts.push([+((l2 * 180) / Math.PI).toFixed(3), +((f2 * 180) / Math.PI).toFixed(3)]);
  }
  return pts;
}

/** Radios de alcance de un tsunami a 1, 2 y 3 h (~700 km/h en aguas profundas; estimación gruesa). */
export function radiosTsunami(f) {
  return [1, 2, 3].map((h) => ({ type: "Feature", geometry: { type: "LineString", coordinates: circuloKm(f.geometry.coordinates, 700 * h) },
    properties: { _tsunami_radio: h, place: `Alcance estimado de tsunami a ${h} h (${700 * h} km)`, origen: f.properties.place, time: f.properties.time } }));
}

// ---------------------------------------------------------------- auroras
/** Latitud mínima aproximada donde puede verse la aurora para un Kp (fórmula aproximada). */
export const latAurora = (kp) => 67 - kp * 2.5;

/** Líneas del borde de la aurora (norte y sur) para el Kp actual y para Kp 5, 7 y 9 de referencia. */
export function lineasAurora(kpActual) {
  const niveles = [...new Set([Math.round(kpActual * 10) / 10, 5, 7, 9])];
  const feats = [];
  for (const kp of niveles) {
    const lat = latAurora(kp);
    for (const signo of [1, -1]) {
      // Cuatro tramos de 90° (una vuelta): MapLibre los repite en cada copia del mundo. Probado en el navegador:
      // una sola línea de −180° a 180° (o de −540° a 540°) se recorta en las teselas y deja huecos.
      const tramos = [-180, -90, 0, 90].map((a) => { const c = []; for (let lon = a; lon <= a + 90; lon += 2.5) c.push([lon, signo * lat]); return c; });
      feats.push({ type: "Feature", geometry: { type: "MultiLineString", coordinates: tramos },
        properties: { kp, actual: kp === niveles[0], hemisferio: signo > 0 ? "norte" : "sur", lat_min: Math.round(lat), place: `Borde de aurora con Kp ${kp} (~${Math.round(lat)}° ${signo > 0 ? "N" : "S"})` } });
    }
  }
  return { type: "FeatureCollection", features: feats };
}

// ---------------------------------------------------------------- Valle de México
const HNC = { 1: ["Amarillo", "5 y 6"], 2: ["Rosa", "7 y 8"], 3: ["Rojo", "3 y 4"], 4: ["Verde", "1 y 2"], 5: ["Azul", "9 y 0"] };

/** Hoy No Circula (programa normal, sin contingencia) para una fecha, en hora de la Ciudad de México. */
export function hoyNoCircula(fecha = new Date()) {
  const wd = fecha.toLocaleString("en-US", { timeZone: "America/Mexico_City", weekday: "short" });
  const d = { Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6, Sun: 0 }[wd];
  if (HNC[d]) return { aplica: true, engomado: HNC[d][0], placas: HNC[d][1], texto: `Engomado ${HNC[d][0]}: placas con terminación ${HNC[d][1]} (holograma 1 y 2; exentos 0 y 00).` };
  if (d === 6) return { aplica: true, texto: "Sábado: aplica según holograma y semana del mes; consulta el calendario oficial." };
  return { aplica: false, texto: "Domingo: no aplica." };
}

/** Colores de los engomados (para dibujarlos); `claro` = texto oscuro encima (el que da ≥ 4.5:1 de contraste: con blanco,
 *  rosa y verde quedan en 3.3:1). */
export const COLOR_ENGOMADO = { Amarillo: ["#F2C200", true], Rosa: ["#E8609E", true], Rojo: ["#D23B3B", false], Verde: ["#2E9E6E", true], Azul: ["#2471A3", false] };

/** Semana del programa (lunes a viernes) con el día de hoy marcado. */
export function semanaHNC(fecha = new Date()) {
  const hoy = hoyNoCircula(fecha);
  return [1, 2, 3, 4, 5].map((d) => ({ dia: ["", "Lun", "Mar", "Mié", "Jue", "Vie"][d], engomado: HNC[d][0], placas: HNC[d][1],
    color: COLOR_ENGOMADO[HNC[d][0]][0], claro: COLOR_ENGOMADO[HNC[d][0]][1], hoy: hoy.engomado === HNC[d][0] }));
}

/** Bandas del índice US AQI (EPA): [máximo, etiqueta, color, texto claro]. */
export const BANDAS_AQI = [
  [50, "Buena", "#00E400", false], [100, "Moderada", "#FFFF00", false], [150, "Dañina para grupos sensibles", "#FF7E00", false],
  [200, "Dañina", "#FF0000", true], [300, "Muy dañina", "#8F3F97", true], [Infinity, "Peligrosa", "#7E0023", true],
];
export function bandaAQI(aqi) {
  const v = Number(aqi);
  if (!Number.isFinite(v)) return null;
  const i = BANDAS_AQI.findIndex(([max]) => v <= max);
  const [, etiqueta, color, textoClaro] = BANDAS_AQI[i];
  return { i, etiqueta, color, texto: textoClaro ? "#fff" : "#1a1a1a", pos: Math.min(v, 350) / 350 };
}

// ---------------------------------------------------------------- consola de zona
export const RADIO_ZONA_KM = 200;
export const normalizar = (x) => String(x || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
const TIPO_CIUDAD = { capital: "capital del país", capital_estatal: "capital estatal o provincial", principal: "ciudad principal", ciudad: "ciudad" };

/**
 * Candidatos de zona para un texto: estados de México, países y ciudades (las de México primero, luego
 * capitales, capitales estatales y ciudades por población). Acepta «Ciudad, País» para desambiguar.
 * @param {object} fuentes {estados, ciudadesMx, ciudades (filas de config/ciudades.json), paises (gazetteer)}
 * @returns {Array<{nombre, etiqueta, lat?, lon?, iso3?, radio_km?}>}
 */
export function candidatosZona(q, { estados = [], ciudadesMx = [], ciudades = [], paises = {} } = {}, max = 10) {
  const [qc, qp] = String(q).split(",").map(normalizar);
  if (!qc) return [];
  const isoDe = (txt) => Object.entries(paises).find(([iso, p]) => normalizar(p.es) === txt || normalizar(p.en) === txt || normalizar(iso) === txt)?.[0];
  const isoFiltro = qp ? isoDe(qp) : null;
  const nombreP = (iso) => paises[iso]?.es || iso;
  const exacto = [], parcial = [];
  const meter = (c, nombres) => {
    const ns = nombres.map(normalizar);
    if (ns.includes(qc)) exacto.push(c); else if (qc.length >= 3 && ns.some((n) => n.startsWith(qc))) parcial.push(c);
  };
  if (!qp || isoFiltro === "MEX") {
    for (const e of estados) meter({ nombre: e.nombre, etiqueta: `${e.nombre} (entidad de México)`, lat: e.lat, lon: e.lon, radio_km: RADIO_ZONA_KM, clase: "estado" }, [e.nombre, ...(e.alias || [])]);
    for (const c of ciudadesMx) meter({ nombre: c.nombre, etiqueta: `${c.nombre}, ${c.estado} (México)`, lat: c.lat, lon: c.lon, radio_km: RADIO_ZONA_KM, clase: "ciudad" }, [c.nombre]);
  }
  if (!qp) for (const [iso, p] of Object.entries(paises)) meter({ nombre: p.es || iso, etiqueta: `${p.es || iso} (país completo)`, iso3: iso, clase: "pais" }, [p.es, p.en].filter(Boolean));
  for (const [n, es, iso, lat, lon, tipo] of ciudades) {
    if (isoFiltro && iso !== isoFiltro) continue;
    meter({ nombre: es || n, etiqueta: `${es || n}, ${nombreP(iso)} · ${TIPO_CIUDAD[tipo] || "ciudad"}`, lat, lon, radio_km: RADIO_ZONA_KM, clase: "ciudad" }, [n, es].filter(Boolean));
  }
  // Sin duplicados (la misma ciudad puede venir de la lista de México y de Natural Earth).
  const vistos = new Set();
  return [...exacto, ...parcial].filter((c) => {
    const k = c.iso3 ? `p:${c.iso3}` : `${normalizar(c.nombre)}:${Math.round(c.lat)}:${Math.round(c.lon)}`;
    if (vistos.has(k)) return false;
    vistos.add(k);
    return true;
  }).slice(0, max);
}

// ---------------------------------------------------------------- clima espacial (escalas de NOAA SWPC)
/** Colores por nivel 0–5 (0 = sin evento). */
export const COLOR_ESCALA = ["#2E9E6E", "#E0B000", "#F39C12", "#E2711D", "#D23B3B", "#7B1E1E"];
/**
 * Efectos por nivel según las escalas oficiales de NOAA (swpc.noaa.gov/noaa-scales-explanation), resumidos.
 * G: tormenta geomagnética · R: apagón de radio por llamarada · S: tormenta de radiación solar.
 */
export const ESCALAS_NOAA = {
  G: { nombre: "Tormenta geomagnética", niveles: [
    { n: "sin tormenta", ef: ["Sin efectos en tecnología. Aurora solo en zonas polares."] },
    { n: "menor (Kp 5)", ef: ["Fluctuaciones débiles en redes eléctricas.", "Impacto menor en operación de satélites.", "Aurora visible en latitudes altas (norte de EUA, Canadá, Escandinavia)."] },
    { n: "moderada (Kp 6)", ef: ["Alarmas de voltaje en redes eléctricas de latitudes altas; si dura mucho, posible daño a transformadores.", "Satélites requieren correcciones de orientación.", "La radio de onda corta (HF) se desvanece en latitudes altas.", "Aurora hasta latitudes como Nueva York o Idaho."] },
    { n: "fuerte (Kp 7)", ef: ["Correcciones de voltaje y falsas alarmas en protecciones de la red eléctrica.", "Carga eléctrica en satélites y más frenado de los de órbita baja.", "Fallas intermitentes en navegación por satélite (GPS) y radio HF.", "Aurora hasta Illinois u Oregón."] },
    { n: "severa (Kp 8)", ef: ["Problemas de control de voltaje generalizados; algunas protecciones desconectan equipos.", "Corrientes inducidas en ductos (oleoductos, gasoductos).", "GPS degradado por horas; radio HF esporádica.", "Aurora hasta Alabama o el norte de California."] },
    { n: "extrema (Kp 9)", ef: ["Posibles apagones y colapso de partes de la red eléctrica; daño a transformadores.", "Corrientes de cientos de amperes en ductos.", "Radio HF imposible en muchas zonas por 1–2 días; GPS degradado por días.", "Aurora hasta Florida o el sur de Texas (y posiblemente el norte de México)."] },
  ] },
  R: { nombre: "Apagón de radio (llamarada)", niveles: [
    { n: "sin apagón", ef: ["Sin efectos."] },
    { n: "menor (llamarada M1)", ef: ["Degradación débil de radio HF en el lado de día; pérdidas ocasionales de contacto."] },
    { n: "moderado (M5)", ef: ["Apagón limitado de radio HF en el lado de día; pérdida de contacto por decenas de minutos.", "Navegación por baja frecuencia degradada."] },
    { n: "fuerte (X1)", ef: ["Apagón amplio de radio HF por ~1 hora en el lado de día.", "Navegación por baja frecuencia degradada ~1 hora."] },
    { n: "severo (X10)", ef: ["Apagón de radio HF en casi todo el lado de día por 1–2 horas.", "Errores menores de GPS en el lado de día."] },
    { n: "extremo (X20)", ef: ["Apagón total de radio HF en el lado de día por horas.", "Pérdida de navegación por baja frecuencia; errores de GPS."] },
  ] },
  S: { nombre: "Radiación solar", niveles: [
    { n: "sin tormenta", ef: ["Sin efectos."] },
    { n: "menor", ef: ["Efectos menores en radio HF de las regiones polares."] },
    { n: "moderada", ef: ["Más radiación para pasajeros y tripulación en vuelos polares.", "Fallas aisladas en electrónica de satélites."] },
    { n: "fuerte", ef: ["Se recomienda a astronautas evitar caminatas espaciales.", "Más riesgo de radiación en vuelos a gran altitud y latitud.", "Fallas en satélites y ruido en sus cámaras."] },
    { n: "severa", ef: ["Riesgo de radiación para astronautas y en vuelos polares.", "Problemas de memoria y orientación en satélites.", "Apagón de radio HF en zonas polares por días."] },
    { n: "extrema", ef: ["Riesgo alto de radiación incluso dentro de aviones a gran altitud y latitud.", "Satélites pueden quedar inutilizables.", "Sin radio HF en zonas polares por días."] },
  ] },
};
/** Lo que no afecta, para despejar dudas frecuentes. */
export const NO_AFECTA = "No afecta a personas en tierra, autos, teléfonos ni electrodomésticos. Las fibras ópticas no se afectan; sí los cables largos de energía, los ductos y los equipos que dependen de GPS o radio de onda corta.";

/** Nivel G que corresponde a un Kp (Kp 5 = G1 … Kp 9 = G5). */
export const gDeKp = (kp) => Math.max(0, Math.min(5, Math.floor(Number(kp) || 0) - 4));

/** Nivel R por clase de llamarada (M1 = R1, M5 = R2, X1 = R3, X10 = R4, X20 = R5). */
export function rDeLlamarada(clase) {
  const m = /^([ABCMX])(\d+(?:\.\d+)?)/i.exec(clase || "");
  if (!m) return 0;
  const v = { A: 1e-8, B: 1e-7, C: 1e-6, M: 1e-5, X: 1e-4 }[m[1].toUpperCase()] * Number(m[2]);
  return v >= 2e-3 ? 5 : v >= 1e-3 ? 4 : v >= 1e-4 ? 3 : v >= 5e-5 ? 2 : v >= 1e-5 ? 1 : 0;
}

// ---------------------------------------------------------------- feed de seguridad por tipo
/** Grupos del feed de titulares: [id, nombre, ícono, patrón]. El primero que coincide gana; el orden importa. */
export const GRUPOS_FEED = [
  ["deslave", "Deslaves y derrumbes", "⛰️", /\b(deslaves?|derrumbes?|desgajamientos?|desprendimientos?|socav[oó]n|aludes?|landslides?|mudslides?)\b/i],
  ["clima", "Clima: lluvias, inundaciones, tormentas, calor", "🌧️", /\b(lluvias?|inundaci[oó]n|inundaciones|tormentas?|hurac[aá]n|cicl[oó]n|granizo|tornado|nevadas?|heladas?|ola de calor|frente fr[ií]o|flood|storm|hurricane|typhoon|tif[oó]n|heatwave)\b/i],
  ["ataque", "Ataques, bombardeos y terrorismo", "💥", /\b(ataques?|bombardeos?|misil(es)?|drones?|explosi[oó]n|explosivos?|bomba|terroris\w*|strikes?|airstrikes?|missiles?|attacks?|bombing)\b/i],
  ["violencia", "Violencia, homicidios y enfrentamientos", "🔫", /\b(asesin\w*|homicidios?|balacera|balean|enfrentamientos?|ejecutad\w*|muertos?|disparos?|killing|killed|murder|shooting)\b/i],
  ["secuestro", "Secuestros y desapariciones", "❗", /\b(secuestr\w*|desaparecid\w*|desaparici[oó]n|privad\w* de la libertad|kidnap\w*)\b/i],
  ["bloqueo", "Bloqueos, cierres y protestas", "🚧", /\b(bloque\w*|cierres?|cierre total|protestas?|manifestaci\w*|marchas?|paros?|huelgas?|protest\w*|blockade)\b/i],
  ["crimen", "Crimen: robos, extorsión, cárteles", "🕴️", /\b(robos?|asaltos?|extorsi\w*|c[aá]rtel\w*|narco\w*|huachicol\w*|crimen|delincuen\w*|detenid\w*|detien\w*|arrest\w*)\b/i],
];

/** Agrupa titulares por tipo; los que no coinciden van a «Otros». Devuelve [[grupo, items]] sin grupos vacíos. */
export function agruparFeed(items) {
  const grupos = new Map([...GRUPOS_FEED.map((g) => [g[0], []]), ["otro", []]]);
  for (const it of items) {
    const g = GRUPOS_FEED.find(([, , , rx]) => rx.test(it.title || ""));
    grupos.get(g ? g[0] : "otro").push(it);
  }
  const info = Object.fromEntries([...GRUPOS_FEED.map(([id, n, ic]) => [id, { id, nombre: n, ic }]), ["otro", { id: "otro", nombre: "Otros titulares", ic: "📰" }]]);
  return [...grupos].filter(([, l]) => l.length).map(([id, l]) => [info[id], l]);
}

// ---------------------------------------------------------------- eventos nuevos
export const PARPADEO_MS = 60000;
export const NUEVO_MS = 3600000;
const RETENCION_MS = 7 * 86400000;

/**
 * Compara las claves actuales de una capa con lo ya visto en este navegador.
 * Devuelve {vistos (actualizado), nuevas: Set}. La primera vez que se ve una capa no hay «nuevas»
 * (todo sería nuevo); a partir de ahí, lo que aparezca parpadea 1 min y lleva la marca NUEVO 1 h.
 */
export function registrarVistos(vistos, capa, claves, ahora = Date.now()) {
  const v = { ...vistos };
  const primera = !v[`_capa:${capa}`];
  v[`_capa:${capa}`] = v[`_capa:${capa}`] || ahora;
  const nuevas = new Set();
  for (const k of claves) {
    if (!v[k]) { v[k] = ahora; if (!primera) nuevas.add(k); }
  }
  for (const [k, t] of Object.entries(v)) if (!k.startsWith("_capa:") && ahora - t > RETENCION_MS) delete v[k];
  return { vistos: v, nuevas };
}

/** Clave estable de un objeto: capa + identificador o título + coordenada redondeada. */
export function claveDe(capa, p, geom) {
  const c = geom?.type === "Point" ? geom.coordinates : null;
  const id = p.id || p.code || p.url || p.title || p.name || p.storm_id || p.place || "";
  return `${capa}|${id}|${c ? `${c[0].toFixed(2)},${c[1].toFixed(2)}` : p.kind || ""}`;
}

/** Filtro de la lista de amenazas. */
export function filtrar(lista, { pais = "", tipo = "", sevMin = 1, zona = null } = {}) {
  return lista.filter((a) => a.sev >= sevMin && (!pais || a.pais === pais) && (!tipo || a.tipo === tipo)
    && (!zona || (zona.iso3 ? a.pais === zona.iso3 : distanciaKm(zona.lat, zona.lon, a.lat, a.lon) <= zona.radio_km)));
}

/** Orden de la lista: nuevas primero, luego severidad y lo más reciente. */
export function ordenar(lista, nuevas = new Set()) {
  return [...lista].sort((a, b) => (nuevas.has(b.k) - nuevas.has(a.k)) || (b.sev - a.sev) || ((b.t || 0) - (a.t || 0)));
}

// ---------------------------------------------------------------- titulares → lugar en México
const normal = (t) => ` ${String(t).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim()} `;
const AMBIGUOS = new Set(["Hidalgo", "Morelos", "Guerrero", "Colima", "Durango", "Campeche", "Tabasco", "Zacatecas"]);

/**
 * Ubica un titular en México por ciudad o estado mencionado (config/mx_estados.json).
 * Nombres que también son apellidos (Hidalgo, Morelos…) solo cuentan tras «en», «de» o «estado de».
 * Devuelve {lon, lat, lugar, precision} o null.
 */
export function ubicarTitulo(titulo, estados) {
  const t = normal(titulo);
  for (const c of estados.ciudades || []) if (t.includes(normal(c.nombre))) return { lon: c.lon, lat: c.lat, lugar: `${c.nombre}, ${c.estado}`, precision: "ciudad" };
  for (const e of estados.estados || []) {
    for (const n of [e.nombre, ...(e.alias || [])]) {
      const nn = normal(n).trim();
      const ok = AMBIGUOS.has(n) ? new RegExp(` (en|de|del estado de|estado de) ${nn} `).test(t) : t.includes(` ${nn} `);
      if (ok) return { lon: e.lon, lat: e.lat, lugar: e.nombre, precision: "estado" };
    }
  }
  return null;
}

/** Titulares del feed de seguridad (sin coordenadas) → puntos aproximados en México. */
export function feedAPuntos(items, estados) {
  const out = [];
  for (const it of items || []) {
    const u = ubicarTitulo(it.title || "", estados);
    if (!u) continue;
    const kind = /bloqueo/i.test(it.title) ? "BLOQUEO" : /secuestr/i.test(it.title) ? "SECUESTRO" : /asalt|robo/i.test(it.title) ? "ASALTO"
      : /extorsi|cobro de piso/i.test(it.title) ? "EXTORSION" : /balacera|ataque|enfrentamiento|asesin|ejecut|homicid/i.test(it.title) ? "VIOLENCIA" : "OTRO";
    out.push({ type: "Feature", geometry: { type: "Point", coordinates: [u.lon, u.lat] },
      properties: { title: it.title, url: it.url, source: it.source || "", date: it.date || it.published || "", state: u.lugar, kind, precision: u.precision, via: "Feed de seguridad (ubicado por el título)" } });
  }
  return out;
}

const escAire = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Colores del índice AIRE Y SALUD (NOM-172-SEMARNAT-2019), de Buena a Peligrosa.
const COLOR_AIRE_SALUD = ["#9aca3c", "#f7ec0f", "#f8991d", "#ed2124", "#7d287d", "#7e0023"];

/** Bloque del índice oficial del SIMAT (vacío si no hay dato o tiene más de 3 h). */
export function simatHTML(d, ahora = Date.now()) {
  if (!d?.indice || !d.generado_utc || ahora - Date.parse(d.generado_utc) > 3 * 3600e3) return "";
  const color = COLOR_AIRE_SALUD[d.nivel] || "#9aa5a0";
  const texto = d.nivel == null || d.nivel <= 2 ? "#111" : "#fff";
  const cdmx = (d.estaciones || []).filter((e) => e.entidad === "CDMX" && e.nivel != null);
  const peor = cdmx.length ? Math.max(...cdmx.map((e) => e.nivel)) : null;
  const enPeor = cdmx.filter((e) => e.nivel === peor).length;
  const detalle = peor != null ? ` · en la CDMX, ${enPeor} de ${cdmx.length} estaciones con dato en «${escAire(cdmx.find((e) => e.nivel === peor).categoria)}»` : "";
  return `<div class="aqi-principal"><span class="aqi-num aqi-texto" style="background:${color};color:${texto}">${escAire(d.indice)}</span>
      <span><b>Índice oficial AIRE Y SALUD</b><br><span class="meta">${escAire(d.contaminantes || "—")} · riesgo ${escAire((d.riesgo || "—").toLowerCase())}${detalle}</span></span></div>
    <p class="meta">Fuente: <a href="https://www.aire.cdmx.gob.mx/" target="_blank" rel="noopener noreferrer">SIMAT, SEDEMA</a> · reporte de las ${escAire(d.hora_reporte || "—")} (se consulta cada hora).</p>`;
}

// NOM-020-SSA1-2021: límite de ozono para el promedio de 1 hora (0.090 ppm = 90 ppb).
export const LIMITE_O3_1H = 90;

// Catálogo de estaciones de la Red Automática de Monitoreo Atmosférico (RAMA) del SIMAT: sigla → nombre, alcaldía o municipio y entidad.
export const ESTACIONES_SIMAT = {
  ACO: ["Acolman", "Acolman", "Estado de México"], AJM: ["Ajusco Medio", "Tlalpan", "CDMX"], AJU: ["Ajusco", "Tlalpan", "CDMX"],
  ATI: ["Atizapán", "Atizapán de Zaragoza", "Estado de México"], BJU: ["Benito Juárez", "Benito Juárez", "CDMX"],
  CAM: ["Camarones", "Azcapotzalco", "CDMX"], CCA: ["Centro de Ciencias de la Atmósfera (UNAM)", "Coyoacán", "CDMX"],
  CHO: ["Chalco", "Chalco", "Estado de México"], CUA: ["Cuajimalpa", "Cuajimalpa de Morelos", "CDMX"],
  CUT: ["Cuautitlán", "Tepotzotlán", "Estado de México"], FAC: ["FES Acatlán", "Naucalpan de Juárez", "Estado de México"],
  FAR: ["FES Aragón", "Nezahualcóyotl", "Estado de México"], GAM: ["Gustavo A. Madero", "Gustavo A. Madero", "CDMX"],
  HGM: ["Hospital General de México", "Cuauhtémoc", "CDMX"], INN: ["Investigaciones Nucleares (ININ)", "Ocoyoacac", "Estado de México"],
  IZT: ["Iztacalco", "Iztacalco", "CDMX"], LLA: ["Los Laureles", "Ecatepec de Morelos", "Estado de México"],
  LPR: ["La Presa", "Tlalnepantla de Baz", "Estado de México"], MER: ["Merced", "Venustiano Carranza", "CDMX"],
  MGH: ["Miguel Hidalgo", "Miguel Hidalgo", "CDMX"], MON: ["Montecillo", "Texcoco", "Estado de México"],
  MPA: ["Milpa Alta", "Milpa Alta", "CDMX"], NEZ: ["Nezahualcóyotl", "Nezahualcóyotl", "Estado de México"],
  PED: ["Pedregal", "Álvaro Obregón", "CDMX"], SAC: ["Santiago Acahualtepec", "Iztapalapa", "CDMX"],
  SAG: ["San Agustín", "Ecatepec de Morelos", "Estado de México"], SFE: ["Santa Fe", "Cuajimalpa de Morelos", "CDMX"],
  SJA: ["San Juan de Aragón", "Gustavo A. Madero", "CDMX"], TAH: ["Tláhuac", "Tláhuac", "CDMX"],
  TLA: ["Tlalnepantla", "Tlalnepantla de Baz", "Estado de México"], TLI: ["Tultitlán", "Tultitlán", "Estado de México"],
  TPN: ["Tlalpan", "Tlalpan", "CDMX"], UAX: ["UAM Xochimilco", "Coyoacán", "CDMX"], UIZ: ["UAM Iztapalapa", "Iztapalapa", "CDMX"],
  VIF: ["Villa de las Flores", "Coacalco de Berriozábal", "Estado de México"], XAL: ["Xalostoc", "Ecatepec de Morelos", "Estado de México"]
};

// Bandas de concentración del Índice AIRE Y SALUD (NOM-172-SEMARNAT-2019): límite superior de Buena, Aceptable, Mala y Muy mala.
// O₃ en ppb (promedio de 1 h); PM2.5 y PM10 en µg/m³ (la norma usa promedio móvil ponderado de 12 h; aquí se compara el dato horario).
export const BANDAS_NOM172 = { o3: [51, 95, 135, 175], pm2: [25, 45, 79, 147], pm10: [50, 75, 155, 235] };
export const CATEGORIAS_AIRE = ["Buena", "Aceptable", "Mala", "Muy mala", "Extremadamente mala"];

/** Categoría (0 = Buena … 4 = Extremadamente mala) de una concentración horaria; null si el contaminante no tiene bandas. */
export function categoriaConcentracion(clave, valor) {
  const b = BANDAS_NOM172[clave];
  if (!b || typeof valor !== "number") return null;
  const i = b.findIndex((lim) => valor <= lim);
  return i < 0 ? 4 : i;
}

const celdaConc = (clave, v) => {
  if (v == null) return '<td class="conc-sd">—</td>';
  const cat = categoriaConcentracion(clave, v);
  if (cat == null) return `<td>${v}</td>`;
  const texto = cat <= 1 ? "#111" : "#fff";
  return `<td><span class="conc-chip" style="background:${COLOR_AIRE_SALUD[cat]};color:${texto}" title="${CATEGORIAS_AIRE[cat]}">${v}</span></td>`;
};

/** Concentraciones oficiales por estación (promedio horario del SIMAT): resumen, tabla por entidad con nombres y colores por categoría. */
export function concentracionesHTML(d, ahora = Date.now()) {
  const c = d?.concentraciones;
  if (!c || !d.generado_utc || ahora - Date.parse(d.generado_utc) > 3 * 3600e3) return "";
  const vivo = Object.fromEntries((d.estaciones || []).map((e) => [e.clave, e]));
  const ficha = (k) => {
    const cat = ESTACIONES_SIMAT[k];
    if (cat) return { nombre: cat[0], municipio: cat[1], entidad: cat[2] };
    const e = vivo[k];
    return { nombre: e?.lugar || k, municipio: e?.lugar || "", entidad: e?.entidad || "Sin entidad registrada" };
  };
  const nombre = (k) => `${escAire(ficha(k).nombre)} (${escAire(k)})`;
  const claves = Object.keys(c).filter((k) => Object.keys(c[k].valores || {}).length);
  if (!claves.length) return "";
  const filas = [];
  for (const clave of claves) {
    const x = c[clave];
    const vals = Object.entries(x.valores).sort((a, b) => b[1] - a[1]);
    const orden = vals.map((v) => v[1]).sort((a, b) => a - b), mitad = orden.length >> 1;
    const mediana = orden.length % 2 ? orden[mitad] : Math.round((orden[mitad - 1] + orden[mitad]) / 2);
    const sobre = clave === "o3" ? vals.filter((v) => v[1] > LIMITE_O3_1H).length : 0;
    const nota = clave === "o3" ? (sobre ? ` · <b>${sobre} de ${vals.length}</b> sobre el límite de 1 h de la NOM-020 (${LIMITE_O3_1H} ppb)` : ` · ninguna sobre el límite de 1 h de la NOM-020 (${LIMITE_O3_1H} ppb)`) : "";
    const cat = categoriaConcentracion(clave, vals[0][1]);
    const etiqueta = cat == null ? "" : ` (${CATEGORIAS_AIRE[cat].toLowerCase()})`;
    filas.push(`<li><b>${escAire(x.nombre)}</b>: máximo <b>${vals[0][1]} ${escAire(x.unidad)}</b>${etiqueta} en ${nombre(vals[0][0])} · mediana ${mediana} ${escAire(x.unidad)} (${vals.length} estaciones)${nota}</li>`);
  }
  // Tabla por entidad (CDMX primero, luego el resto en orden alfabético) y, dentro, por sigla.
  const porEntidad = new Map();
  for (const k of new Set(claves.flatMap((cl) => Object.keys(c[cl].valores)))) {
    const ent = ficha(k).entidad;
    if (!porEntidad.has(ent)) porEntidad.set(ent, []);
    porEntidad.get(ent).push(k);
  }
  const entidades = [...porEntidad.keys()].sort((a, b) => (a === "CDMX" ? -1 : b === "CDMX" ? 1 : a.localeCompare(b, "es")));
  const cab = claves.map((cl) => `<th>${escAire(c[cl].nombre)}<br><span class="meta">${escAire(c[cl].unidad)}</span></th>`).join("");
  const tablas = entidades.map((ent) => {
    const ks = porEntidad.get(ent).sort();
    const cuerpo = ks.map((k) => { const f = ficha(k);
      return `<tr><th scope="row"><b>${escAire(k)}</b></th><td>${escAire(f.nombre)}${f.municipio && f.municipio !== f.nombre ? `<br><span class="meta">${escAire(f.municipio)}</span>` : ""}</td>${claves.map((cl) => celdaConc(cl, c[cl].valores[k])).join("")}</tr>`; }).join("");
    const titulo = ent === "CDMX" ? "Ciudad de México" : ent;
    return `<details class="conc-entidad" open><summary><b>${escAire(titulo)}</b> <span class="meta">· ${ks.length} estaciones</span></summary>
      <div class="tabla-scroll"><table class="tabla-mini conc-tabla"><thead><tr><th>Sigla</th><th>Estación · alcaldía o municipio</th>${cab}</tr></thead><tbody>${cuerpo}</tbody></table></div></details>`;
  }).join("");
  const leyenda = CATEGORIAS_AIRE.map((n, i) => `<span class="conc-chip" style="background:${COLOR_AIRE_SALUD[i]};color:${i <= 1 ? "#111" : "#fff"}">${n}</span>`).join(" ");
  const x0 = c[claves[0]];
  return `<div class="aire-conc"><p><b>Concentraciones oficiales por estación</b> <span class="meta">(promedio horario, hora ${escAire(x0.hora)} del ${escAire(x0.fecha)})</span></p>
    <ul>${filas.join("")}</ul>
    <p class="conc-leyenda">${leyenda}</p>
    ${tablas}
    <p class="meta">Colores según las bandas de concentración del Índice AIRE Y SALUD (NOM-172-SEMARNAT-2019): O₃ ≤51 / ≤95 / ≤135 / ≤175 ppb;
    PM2.5 ≤25 / ≤45 / ≤79 / ≤147 µg/m³; PM10 ≤50 / ≤75 / ≤155 / ≤235 µg/m³. Para partículas la norma usa el promedio móvil de 12 h,
    así que el color del dato horario es una referencia. «—» = la estación no mide ese contaminante o no reportó.
    Son mediciones de cada estación, no un índice. Los «puntos IMECA» ya no son el índice oficial: desde la NOM-172-SEMARNAT-2019 se usa el Índice AIRE Y SALUD.
    Fuente: <a href="https://www.aire.cdmx.gob.mx/estadisticas-consultas/concentraciones/" target="_blank" rel="noopener noreferrer">consulta de concentraciones del SIMAT</a>.</p></div>`;
}

/** Aviso de contingencia ambiental de la CAMe (boletín vigente) o línea «sin contingencia»; vacío si el dato es viejo. */
export function contingenciaHTML(d, ahora = Date.now()) {
  if (!d?.generado_utc || ahora - Date.parse(d.generado_utc) > 3 * 3600e3) return "";
  const c = d.contingencia;
  const hnc = d.hoy_no_circulan ? ` Hoy no circulan (SIMAT): <b>${escAire(d.hoy_no_circulan)}</b>.` : "";
  if (c?.vigente) {
    const que = [c.fase, c.contaminante && `por ${c.contaminante}`].filter(Boolean).join(" ");
    return `<div class="aviso-contingencia" role="alert"><b>⚠️ Contingencia ambiental vigente${que ? `: ${escAire(que)}` : ""}</b><br>
      ${escAire(c.titulo)}. Aplica el <b>Doble Hoy No Circula</b>: las restricciones exactas del día (hologramas, placas y horarios) están en el
      <a href="${escAire(c.url)}" target="_blank" rel="noopener noreferrer">boletín ${escAire(c.boletin)} de la CAMe</a>.${hnc}</div>`;
  }
  const p = d.pronostico || {};
  const pron = p.hoy || p.manana ? ` Pronóstico del SIMAT: hoy ${escAire(p.hoy || "N/D")}, mañana ${escAire(p.manana || "N/D")}.` : "";
  return `<p class="meta">Sin contingencia ambiental vigente según el SIMAT.${hnc}${pron}</p>`;
}

// ---- COVID-19: variantes (OMS y CDC) y noticias explicadas (data/covid.json, tools/salud/covid.py) ----
export const COLOR_NIVEL_COVID = { bajo: "#2e9e5b", "atención": "#e0a100", alto: "#ed2124" };
const IDIOMA_NOMBRE = { en: "inglés", pt: "portugués", fr: "francés", it: "italiano", de: "alemán" };

/** Tarjeta completa: nivel con motivos, listas de la OMS, proporciones de los CDC y noticias con explicación. */
export function covidHTML(d, ahora = Date.now()) {
  if (!d?.generado_utc) return '<p class="meta">Sin datos de COVID-19 por ahora.</p>';
  const e = escAire, color = COLOR_NIVEL_COVID[d.nivel] || "#9aa5a0";
  const viejo = ahora - Date.parse(d.generado_utc) > 12 * 3600e3 ? ` <span class="meta">(dato del ${e(d.generado_utc.slice(0, 16).replace("T", " "))} UTC)</span>` : "";
  const reciente = (f) => f && ahora - Date.parse(f) <= 60 * 864e5;
  const lista = (tipo, nombre) => {
    const xs = d.oms?.[tipo] || [];
    return xs.length ? `<li><b>${nombre}:</b> ${xs.map((v) => `<a href="${e(v.url)}" target="_blank" rel="noopener noreferrer">${e(v.linaje)}</a>${v.designada ? ` <span class="meta">(${e(v.designada)})</span>` : ""}${reciente(v.designada) ? ' <span class="chip">nueva</span>' : ""}`).join(", ")}</li>`
      : `<li><b>${nombre}:</b> ninguna</li>`;
  };
  const c = d.cdc;
  const flecha = (x) => (x.nuevo ? '<span class="chip">nuevo</span>' : x.cambio == null ? "" : x.cambio > 0 ? `▲ ${x.cambio}` : x.cambio < 0 ? `▼ ${Math.abs(x.cambio)}` : "=");
  const cdc = c?.linajes?.length ? `<p><b>Variantes que circulan en EUA</b> <span class="meta">(CDC, % de casos secuenciados en 4 semanas al ${e(c.periodo)}; cambio contra el ${e(c.anterior || "—")})</span></p>
    <table class="tabla-mini"><thead><tr><th>Linaje</th><th>%</th><th>Cambio (puntos)</th><th>OMS</th></tr></thead><tbody>${c.linajes.slice(0, 8).map((x) =>
      `<tr><td>${e(x.linaje)}</td><td>${e(x.pct)}</td><td>${flecha(x)}</td><td>${e(x.estatus_oms || "—")}</td></tr>`).join("")}</tbody></table>
    <p class="meta">«—» en OMS: el linaje no está en sus listas por ese nombre (puede descender de una variante vigilada con otro alias).</p>` : "";
  const notas = d.noticias || [];
  const nota = (n) => `<li><a href="${e(n.url)}" target="_blank" rel="noopener noreferrer">${e(n.titulo)}</a>
    <span class="meta">· ${e(n.medio)} · ${e(String(n.fecha).slice(0, 10))}${n.traducido ? ` · traducido del ${e(IDIOMA_NOMBRE[n.idioma] || "original")}` : n.idioma && n.idioma !== "es" && n.idioma !== "?" ? ` · en ${e(IDIOMA_NOMBRE[n.idioma] || n.idioma)}` : ""}</span>
    <br><span class="meta">💡 ${e(n.explicacion)}</span></li>`;
  const menciones = (d.variantes_en_noticias || []).length ? `<p class="meta">Variantes que más citan las noticias: ${d.variantes_en_noticias.map((v) => `${e(v.linaje)} (${e(v.notas)}${v.estatus_oms ? `, ${e(v.estatus_oms)}` : ""})`).join(", ")}.</p>` : "";
  return `<div class="covid-nivel" style="--c:${color}"><b>Nivel: ${e(d.nivel)}</b>${viejo}<ul>${(d.motivos || []).map((m) => `<li>${e(m)}</li>`).join("")}</ul></div>
    <p><b>Variantes que vigila la OMS</b></p><ul>${lista("voc", "De preocupación (VOC)")}${lista("voi", "De interés (VOI)")}${lista("vum", "Bajo monitoreo (VUM)")}</ul>
    ${cdc}${menciones}
    <p><b>Noticias de los últimos 7 días</b> <span class="meta">(${notas.length}; primero las que hablan de variantes)</span></p>
    <ul class="covid-notas">${notas.slice(0, 8).map(nota).join("")}</ul>
    ${notas.length > 8 ? `<details><summary class="meta">Ver ${notas.length - 8} noticias más</summary><ul class="covid-notas">${notas.slice(8).map(nota).join("")}</ul></details>` : ""}
    <p class="meta">El nivel es una guía con reglas fijas, no un aviso oficial. Fuentes: <a href="${e(d.oms_url || "https://www.who.int/activities/tracking-SARS-CoV-2-variants")}" target="_blank" rel="noopener noreferrer">OMS</a>,
    <a href="https://covid.cdc.gov/covid-data-tracker/#variant-proportions" target="_blank" rel="noopener noreferrer">CDC</a> y noticias (GDELT). En México, consulta a la Secretaría de Salud.</p>`;
}

/** Texto corto para el encabezado del bloque. */
export function covidResumen(d) {
  if (!d?.nivel) return "";
  const vum = (d.oms?.vum || []).length, nuevas = (d.oms?.vum || []).concat(d.oms?.voi || []).filter((v) => v.designada && Date.now() - Date.parse(v.designada) <= 60 * 864e5).map((v) => v.linaje);
  return `${d.nivel}${nuevas.length ? ` · nueva: ${nuevas.join(", ")}` : ` · ${vum} VUM`}`;
}
