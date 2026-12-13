// Pruebas integrales por rol con un navegador real (Playwright + Chromium).
//
// Para cada rol (admin = versión completa, y cada plan de config/planes.json en la versión de pago):
//   1. Abre el mapa y espera a que termine de arrancar; anota errores de JavaScript y datos propios que fallen.
//   2. Revisa que no se vea nada de solo administración ([data-solo-admin]) ni grupos de menú vacíos.
//   3. Prende y apaga cada casilla de amenazas y riesgos, trenes, anomalías y corporativo: anota cuántos objetos dice
//      la casilla («sin datos», 0 o el número) y si al apagarla quedan capas en el mapa.
//   4. Prende y apaga cada imagen satelital: debe aparecer su capa y, al apagarla, desaparecer (sin quedar pegada).
//   5. Prende y apaga cada categoría «en movimiento» (aviones, barcos, satélites…).
//   6. Abre cada página que el rol puede ver y anota errores.
// Salida: e2e/informe.json y e2e/informe.md (resumen por rol). Termina con código 1 si hay errores de JavaScript,
// imágenes que no se quitan o páginas que no cargan; capas vacías se informan sin fallar (pueden depender de la hora).
//
// Uso:  BASE=https://zoetzerlpetrov-gif.github.io/Geopolitica node tools/e2e/roles.mjs [rol ...]
//       (roles: admin demo recon analyst command; por omisión, todos)
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";

// Playwright: PLAYWRIGHT_MODULE (ruta instalada en el flujo, como en grabar.mjs) o el paquete global (NODE_PATH).
const { chromium } = process.env.PLAYWRIGHT_MODULE ? createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE) : createRequire(import.meta.url)("playwright");

const BASE = (process.env.BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
const RAIZ = new URL("../../", import.meta.url);
const planes = JSON.parse(readFileSync(new URL("config/planes.json", RAIZ), "utf8"));
const IDS_PLAN = planes.planes.map((p) => p.id);
const ROLES = process.argv.slice(2).length ? process.argv.slice(2) : ["admin", ...IDS_PLAN];
const ESPERA_CAPA_MS = Number(process.env.ESPERA_CAPA_MS || 25000);
const SALIDA = new URL("e2e/", RAIZ);

const consulta = (rol) => (rol === "admin" ? "?e2e=1" : `?vista=pago&plan=${rol}&e2e=1`);
const nivel = (id) => IDS_PLAN.indexOf(id);
const orden = (rol) => (rol === "admin" ? Infinity : nivel(rol));

/** Páginas que el rol puede abrir: admin, todas; pago, las de acceso_por_plan.paginas cuyo plan mínimo alcance. */
function paginasDe(rol) {
  const todas = readdirSync(RAIZ).filter((f) => f.endsWith(".html"));
  if (rol === "admin") return todas;
  const min = planes.acceso_por_plan?.paginas || {};
  return Object.entries(min).filter(([, p]) => nivel(p) <= orden(rol)).map(([f]) => f).filter((f) => todas.includes(f));
}

/** Errores de la página: JavaScript, consola y datos propios con HTTP ≥ 400 o sin respuesta. */
// 13-dic-2026: un error repetido en cada cuadro del mapa llenó 4 GB de memoria y la prueba se cayó sin informe.
// Cada mensaje se guarda una sola vez con cuántas veces se repitió, y como máximo MAX_ERRORES distintos.
const MAX_ERRORES = 400;
const CUENTA = { consola: 0, solicitudes: 0, errores: 0 };
/** Una línea por paso con la memoria de la prueba (13-dic-2026: se quedaba sin memoria sin decir dónde). */
const bitacora = (paso) => console.log(`   ${paso} · memoria ${Math.round(process.memoryUsage().heapUsed / 1e6)} MB · consola ${CUENTA.consola} · solicitudes ${CUENTA.solicitudes} · errores JS ${CUENTA.errores}`);
function vigilar(page, errores) {
  const propio = (u) => u.startsWith(BASE);
  const vistos = new Map();
  const anotar = (tipo, msg) => {
    const k = `${tipo}|${msg}`, e = vistos.get(k);
    if (e) { e.veces = (e.veces || 1) + 1; return; }
    if (vistos.size >= MAX_ERRORES) return;
    const nuevo = { tipo, msg };
    vistos.set(k, nuevo); errores.push(nuevo);
  };
  // Conteo de eventos de la página: si la memoria de la prueba crece, el registro por capa dice qué evento se dispara.
  page.on("console", () => { CUENTA.consola++; });
  page.on("request", () => { CUENTA.solicitudes++; });
  page.on("pageerror", () => { CUENTA.errores++; });
  page.on("pageerror", (e) => anotar("js", String(e.message || e).slice(0, 300)));
  page.on("console", (m) => { if (m.type() === "error" && !/favicon|ERR_BLOCKED_BY_CLIENT/.test(m.text())) anotar("consola", m.text().slice(0, 300)); });
  page.on("response", (r) => { if (propio(r.url()) && r.status() >= 400 && r.status() !== 304) anotar("datos", `HTTP ${r.status()} ${r.url().slice(BASE.length).replace(/([?&])t=\d+/, "$1t=…")}`); });
  page.on("requestfailed", (r) => { if (propio(r.url()) && !/aborted|ERR_ABORTED/.test(r.failure()?.errorText || "")) anotar("red", `${r.failure()?.errorText} ${r.url().slice(BASE.length)}`); });
}

/** Marca/desmarca una casilla aunque esté dentro de un <details> cerrado (sin depender de que sea visible). */
const alternar = (page, selector, valor) => page.evaluate(([s, v]) => {
  const cb = document.querySelector(s);
  if (!cb || cb.disabled) return false;
  cb.checked = v;
  cb.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
}, [selector, valor]);

/**
 * Toca en el mapa un objeto de la capa (zona de toque `capaToque`) y revisa que se abra su ficha (13-dic-2026: con MapLibre 6
 * la ficha de aviones y buques dejó de abrirse y ninguna prueba tocaba objetos). Solo puntos fuera de los paneles.
 * Devuelve «abre», «no abre», «sin objeto visible» o null si el sitio no expone el mapa.
 */
async function tocarObjeto(page, capasToque, fuente) {
  // Primero lo que ya se ve; si no (puntos agrupados o bajo los paneles), acerca el mapa a un objeto de la fuente.
  const buscar = () => page.evaluate((ls) => {
    const m = globalThis.__e2e?.map;
    if (!m) return null;
    const capas = ls.filter((l) => m.getLayer(l));
    if (!capas.length) return { sin: true };
    const c = m.getCanvas().getBoundingClientRect();
    for (const f of m.queryRenderedFeatures({ layers: capas })) {
      if (f.properties?.cluster || f.geometry?.type !== "Point") continue;
      const q = m.project(f.geometry.coordinates), x = q.x + c.left, y = q.y + c.top;
      if (x < c.left + 5 || y < c.top + 5 || x > c.right - 5 || y > c.bottom - 5) continue;
      if (document.elementFromPoint(x, y) === m.getCanvas()) return { x, y };
    }
    return { sin: true };
  }, capasToque).catch(() => null);
  // El contador del menú se llena antes de que el mapa dibuje los puntos: espera hasta 8 s a que haya alguno dibujado.
  await page.waitForFunction((ls) => { const m = globalThis.__e2e?.map; if (!m) return true; const c = ls.filter((l) => m.getLayer(l));
    return c.length > 0 && m.queryRenderedFeatures({ layers: c }).length > 0; }, capasToque, { timeout: 8000, polling: 250 }).catch(() => {});
  // La vista de antes se guarda siempre: al tocar un objeto la app acerca el mapa (p. ej. un sismo, a zoom 11) y al cerrar
  // la ficha no siempre regresa; sin esto las capas siguientes se probaban desde esa vista cerrada (13-dic-2026).
  const camara = await page.evaluate(() => { const m = globalThis.__e2e?.map; return m ? { center: m.getCenter().toArray(), zoom: m.getZoom(), pitch: m.getPitch(), bearing: m.getBearing() } : null; }).catch(() => null);
  let punto = await buscar();
  if (punto?.sin && fuente) {
    const acerco = await page.evaluate(async (src) => {
      const m = globalThis.__e2e.map;
      if (!m.getSource(src)) return null;
      const fs = m.querySourceFeatures(src);
      let coord = fs.find((f) => !f.properties?.cluster && f.geometry?.type === "Point")?.geometry.coordinates;
      const grupo = !coord && fs.find((f) => f.properties?.cluster);
      if (grupo) {
        const hojas = await m.getSource(src).getClusterLeaves(grupo.properties.cluster_id, 1, 0).catch(() => []);
        coord = hojas[0]?.geometry?.coordinates;
      }
      if (!coord) return false;
      m.jumpTo({ center: coord, zoom: 11, pitch: 0 });
      await new Promise((ok) => { m.once("idle", ok); setTimeout(ok, 6000); });
      return true;
    }, fuente).catch(() => false);
    if (acerco) punto = await buscar();
  }
  // Sin devolver nada: jumpTo regresa el mapa completo y Playwright lo copiaba a la prueba (2 a 4 GB por toque, 13-dic-2026).
  // Al cerrar la ficha la app regresa con una animación de 1 s: se espera a que termine antes de poner la cámara de antes.
  const volver = () => camara && page.evaluate(async (c) => {
    const m = globalThis.__e2e.map;
    await new Promise((ok) => setTimeout(ok, 1200));
    m.stop(); m.jumpTo(c);
    await new Promise((ok) => { m.once("idle", ok); setTimeout(ok, 5000); });
  }, camara).catch(() => {});
  if (!punto) { await volver(); return null; }
  if (punto.sin) { await volver(); return "sin objeto visible"; }
  await page.evaluate(() => { const f = document.getElementById("ficha"); if (f) { f.hidden = true; const t = document.getElementById("ficha-titulo"); if (t) t.textContent = ""; } });
  await page.mouse.click(punto.x, punto.y);
  const abre = await page.waitForFunction(() => { const f = document.getElementById("ficha"); return f && !f.hidden && (f.textContent || "").trim().length > 20; }, null, { timeout: 8000 })
    .then(() => true).catch(() => false);
  await page.evaluate(() => document.getElementById("ficha-cerrar")?.click()).catch(() => {});
  await volver();
  return abre ? "abre" : "no abre";
}

/** Capas del mapa cuyo id empieza con alguno de los prefijos. */
const capasMapa = (page, prefijos) => page.evaluate((p) => {
  const m = globalThis.__e2e?.map;
  return m ? m.getStyle().layers.map((l) => l.id).filter((id) => p.some((x) => id.startsWith(x))) : null;
}, prefijos);

/** Traducción: con el idioma inglés guardado, el menú «Secciones» debe decir «Sections». */
async function probarIdioma(navegador, rol) {
  const ctx = await navegador.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem("gp_idioma", "en"); } catch { /* sin almacenamiento */ } });
  const p = await ctx.newPage();
  await p.goto(`${BASE}/index.html${consulta(rol)}`, { waitUntil: "load", timeout: 90000 }).catch(() => {});
  const ok = await p.waitForFunction(() => /Sections/.test(document.querySelector("#menu-secciones > summary")?.textContent || ""), null, { timeout: 30000 }).then(() => true).catch(() => false);
  const texto = await p.evaluate(() => document.querySelector("#menu-secciones > summary")?.textContent.trim() || "").catch(() => "");
  await ctx.close();
  return { nombre: "Traducción al inglés del menú", ok, detalle: texto };
}

async function probarRol(navegador, rol) {
  const r = { rol, errores: [], capas: [], imagenes: [], movimiento: [], paginas: [], solo_admin_visible: [], grupos_vacios: [], comprobaciones: [] };
  const comprobar = (nombre, ok, detalle = "") => r.comprobaciones.push({ nombre, ok: Boolean(ok), detalle: String(detalle).slice(0, 200) });
  const page = await navegador.newPage({ viewport: { width: 1440, height: 900 } });
  vigilar(page, r.errores);
  // Archivos de data/ que pide este rol (para config/datos_por_plan.json: lo que solo piden planes superiores se protege).
  const datos = new Set();
  page.on("request", (q) => { const u = q.url(); if (u.startsWith(BASE + "/data/")) datos.add(u.slice(BASE.length + 1).split(/[?#]/)[0]); });
  const t0 = Date.now();
  await page.goto(`${BASE}/index.html${consulta(rol)}`, { waitUntil: "domcontentloaded", timeout: 90000 });
  // Con ?e2e=1 la app expone el mapa (globalThis.__e2e); un sitio publicado sin ese acceso se prueba igual, sin revisar capas.
  await page.waitForFunction(() => document.querySelector("[data-riesgo]") && (!globalThis.__e2e || globalThis.__e2e.arranque?.mapaListo), null, { timeout: 120000 })
    .catch(() => r.errores.push({ tipo: "arranque", msg: "el mapa o el menú de amenazas no terminó de cargar en 2 min" }));
  r.arranque_s = Math.round((Date.now() - t0) / 1000);
  r.datos = datos;

  if (rol !== "admin") {
    // Candados del menú: durante 6 s ya cargado no deben ponerse y quitarse (parpadeo).
    r.parpadeo_candados = await page.evaluate(() => new Promise((ok) => {
      // El candado se dibuja con CSS (::before del título): se cuenta cuántas veces un título lo pierde después de tenerlo.
      const con = new WeakSet(); let n = 0; const t0 = performance.now();
      const paso = () => {
        for (const s of document.querySelectorAll("#panel details > summary")) {
          const tiene = getComputedStyle(s, "::before").content.includes("🔒");
          if (tiene) con.add(s); else if (con.has(s)) { n++; con.delete(s); }
        }
        if (performance.now() - t0 < 6000) setTimeout(paso, 100); else ok(n);
      };
      paso();
    }));
    r.solo_admin_visible = await page.evaluate(() => [...document.querySelectorAll("[data-solo-admin]")].map((e) => (e.textContent || e.id).trim().slice(0, 80)));
    // Ningún enlace ni texto visible debe llevar a una sección de solo administración (p. ej. «Caja del analista»).
    const soloAdmin = (planes.solo_admin || []).map((x) => [x.href || x.id, x.nombre]).filter(([h]) => h);
    r.solo_admin_visible.push(...await page.evaluate((lista) => {
      const abiertos = [...document.querySelectorAll("details:not([open])")];
      for (const d of abiertos) d.open = true;
      const hrefs = new Set(lista.map(([h]) => h)), nombres = lista.map(([, n]) => n).filter((n) => n && n.length > 8);
      const out = [];
      for (const a of document.querySelectorAll("a[href]")) {
        const h = (a.getAttribute("href") || "").split(/[?#]/)[0].split("/").pop();
        if (hrefs.has(h) && a.checkVisibility()) out.push(`enlace a ${h}: ${a.textContent.trim().slice(0, 60)}`);
      }
      const w = document.createTreeWalker(document.querySelector("#panel") || document.body, NodeFilter.SHOW_TEXT);
      for (let n; (n = w.nextNode());) for (const nom of nombres) {
        if (n.textContent.includes(nom) && n.parentElement?.checkVisibility()) out.push(`texto «${nom}»: ${n.textContent.trim().slice(0, 60)}`);
      }
      for (const d of abiertos) d.open = false;
      return [...new Set(out)];
    }, soloAdmin));
    r.grupos_vacios = await page.evaluate(() => [...document.querySelectorAll("details.subgrupo-d")]
      .filter((d) => !d.querySelector("input[type=checkbox]")).map((d) => d.querySelector("summary")?.textContent.trim().slice(0, 80)));
  }

  // Comprobaciones de interfaz: tema claro/oscuro, candados por plan y botón «Mejorar plan».
  const tema = await page.evaluate(async () => {
    // Se compara el color de fondo real (el tema «automático» y el explícito equivalente se ven igual).
    const b = document.getElementById("btn-tema"), fondo = () => getComputedStyle(document.body).backgroundColor, antes = fondo();
    if (!b) return { hay: false };
    b.click(); await new Promise((ok) => setTimeout(ok, 300));
    const despues = fondo();
    b.click(); await new Promise((ok) => setTimeout(ok, 300));
    return { hay: true, cambia: antes !== despues, vuelve: fondo() === antes };
  });
  comprobar("Tema claro/oscuro cambia y regresa", tema.hay && tema.cambia && tema.vuelve, JSON.stringify(tema));
  if (rol !== "admin") {
    const req = planes.acceso_por_plan?.grupos || {};
    const grupos = await page.evaluate(() => [...document.querySelectorAll("summary.grupo-tit[data-grupo]")]
      .map((s) => ({ g: s.dataset.grupo, libre: /en Demo/.test(s.querySelector(".chip.candado")?.textContent || ""),
        candado: Boolean(s.querySelector(".chip.candado")) && !/en Demo/.test(s.querySelector(".chip.candado")?.textContent || "") })));
    // Un grupo con parte libre en Demo (satélites, humedad) muestra «… en Demo» en lugar del candado: es lo esperado.
    const mal = grupos.filter(({ g, candado, libre }) => req[g] && !(libre && rol === "demo") && candado !== (nivel(req[g]) > orden(rol)));
    comprobar("Candados del menú según el plan", !mal.length, mal.map((x) => `${x.g}: ${x.candado ? "con candado sin deber" : "sin candado debiendo"}`).join(", "));
    const ultimo = nivel(rol) === IDS_PLAN.length - 1;
    const mejorar = await page.evaluate(async () => {
      const b = document.getElementById("plan-mejorar");
      if (!b) return { hay: false };
      b.click(); await new Promise((ok) => setTimeout(ok, 400));
      const v = document.querySelector(".plan-ventana, dialog[open]");
      const botones = v ? v.querySelectorAll("a[href], button").length : 0;
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      return { hay: true, abre: Boolean(v), botones };
    });
    comprobar("Botón «Mejorar plan»", ultimo ? !mejorar.hay : mejorar.hay && mejorar.abre && mejorar.botones > 0, JSON.stringify(mejorar));
  }

  // Casillas de capas (amenazas y riesgos, trenes, anomalías, corporativo).
  const ids = await page.evaluate(() => [...document.querySelectorAll("[data-riesgo]")].map((c) => ({ id: c.dataset.riesgo, nombre: c.closest("label")?.textContent.trim().slice(0, 120) })));
  for (const { id, nombre } of ids) {
    const antes = r.errores.length;
    if (!(await alternar(page, `[data-riesgo="${id}"]`, true))) { r.capas.push({ id, nombre, resultado: "deshabilitada" }); continue; }
    const marca = await page.waitForFunction((i) => { const t = document.getElementById(`rg-n-${i}`)?.textContent || ""; return t && t !== "cargando…" ? t : null; },
      id, { timeout: ESPERA_CAPA_MS }).then((h) => h.jsonValue()).catch(() => "sin respuesta en " + ESPERA_CAPA_MS / 1000 + " s");
    // Solo Admin (tiene todas las capas): tocar un objeto y ver que abre su ficha.
    const ficha = rol === "admin" ? await tocarObjeto(page, [`rg-${id}-toque`], `rg-${id}`) : null;
    await alternar(page, `[data-riesgo="${id}"]`, false);
    await page.waitForTimeout(150);
    const restos = await capasMapa(page, [`rg-${id}`, `riesgo-${id}`, `${id}-`]);
    bitacora(`capa ${id}: ${marca}${ficha ? ` · ficha ${ficha}` : ""}`);
    r.capas.push({ id, nombre, resultado: marca, ...(ficha ? { ficha } : {}), ...(restos?.length ? { quedaron: restos } : {}), ...(r.errores.length > antes ? { errores: r.errores.slice(antes).map((e) => e.msg) } : {}) });
  }

  // Imágenes satelitales: deben aparecer y desaparecer.
  const imgs = await page.evaluate(() => [...document.querySelectorAll("[data-img]")].map((c) => c.dataset.img));
  for (const id of imgs) {
    await alternar(page, `[data-img="${id}"]`, true);
    const conMapa = await page.evaluate(() => !!globalThis.__e2e?.map);
    const puesta = !conMapa ? null : await page.waitForFunction((i) => !!globalThis.__e2e?.map?.getLayer(`img-${i}`), id, { timeout: 30000 }).then(() => true).catch(() => false);
    await alternar(page, `[data-img="${id}"]`, false);
    await page.waitForTimeout(400);
    const restos = await capasMapa(page, [`img-${id}`]);
    // Desmarcar en seco (sin esperar a que termine de buscar el día): no debe quedar pegada.
    await alternar(page, `[data-img="${id}"]`, true);
    await alternar(page, `[data-img="${id}"]`, false);
    await page.waitForTimeout(8000);
    const restosRapido = await capasMapa(page, [`img-${id}`]);
    r.imagenes.push({ id, aparece: puesta, quedo_al_quitar: restos || [], quedo_al_quitar_rapido: restosRapido || [] });
  }

  // En movimiento.
  const movs = await page.evaluate(() => [...document.querySelectorAll("[data-mov]")].map((c) => ({ id: c.dataset.mov, habilitada: !c.disabled })));
  for (const { id, habilitada } of movs) {
    if (!habilitada) { r.movimiento.push({ id, resultado: "deshabilitada (plan)" }); continue; }
    const antes = r.errores.length;
    await alternar(page, `[data-mov="${id}"]`, true);
    await page.waitForTimeout(6000);
    const ficha = await tocarObjeto(page, [`mov-${id}-toque`], `mov-${id}`);
    await alternar(page, `[data-mov="${id}"]`, false);
    bitacora(`movimiento ${id}${ficha ? `: ficha ${ficha}` : ""}`);
    r.movimiento.push({ id, resultado: r.errores.length > antes ? "con errores" : "ok", ...(ficha ? { ficha } : {}), ...(r.errores.length > antes ? { errores: r.errores.slice(antes).map((e) => e.msg) } : {}) });
  }
  await page.close();

  // Páginas del rol.
  for (const f of paginasDe(rol)) {
    if (f === "index.html") continue;
    const p = await navegador.newPage();
    const errs = [];
    vigilar(p, errs);
    p.on("request", (q) => { const u = q.url(); if (u.startsWith(BASE + "/data/")) datos.add(u.slice(BASE.length + 1).split(/[?#]/)[0]); });
    const resp = await p.goto(`${BASE}/${f}${consulta(rol).replace("&e2e=1", "").replace("?e2e=1", "")}`, { waitUntil: "load", timeout: 60000 }).catch((e) => ({ status: () => 0, e }));
    await p.waitForTimeout(2500);
    const bloqueada = await p.evaluate(() => /Sección no disponible|Disponible desde el plan/.test(document.body?.innerText || "")).catch(() => false);
    r.paginas.push({ pagina: f, http: resp.status(), bloqueada, errores: errs.map((e) => `${e.tipo}: ${e.msg}`) });
    await p.close();
  }
  r.datos = [...datos].sort();
  return r;
}

function resumen(r) {
  const vacias = r.capas.filter((c) => /^0\b|sin datos|sin respuesta/.test(String(c.resultado)));
  const pegadas = r.imagenes.filter((i) => i.quedo_al_quitar.length || i.quedo_al_quitar_rapido.length);
  const sinImagen = r.imagenes.filter((i) => i.aparece === false);
  const paginasMal = r.paginas.filter((p) => p.http >= 400 || p.http === 0 || p.errores.some((e) => e.startsWith("js")));
  const js = r.errores.filter((e) => e.tipo === "js" || e.tipo === "arranque");
  const parpadeo = (r.parpadeo_candados || 0) > 0 ? 1 : 0;
  const fallidas = (r.comprobaciones || []).filter((c) => !c.ok);
  // Objetos tocados cuya ficha no se abrió (capas y «en movimiento»).
  const sinFicha = [...r.capas.map((c) => ({ ...c, n: c.nombre })), ...(r.movimiento || []).map((m) => ({ ...m, n: m.id }))].filter((x) => x.ficha === "no abre");
  return { vacias, pegadas, sinImagen, paginasMal, js, parpadeo, fallidas, sinFicha,
    grave: js.length + pegadas.length + paginasMal.length + r.solo_admin_visible.length + parpadeo + fallidas.length + sinFicha.length };
}

function markdown(resultados, inicio) {
  const l = [`# Pruebas integrales por rol`, ``, `Sitio: ${BASE} · inicio ${inicio} · fin ${new Date().toISOString()}`, ``];
  l.push(`| Rol | Arranque | Capas probadas | Vacías o sin datos | Imágenes (pegadas / sin imagen) | Páginas con error | Errores JS | Solo admin visible | Fichas que no abren (tocadas) |`, `|---|---|---|---|---|---|---|---|---|`);
  for (const r of resultados) {
    const s = resumen(r);
    const tocadas = [...r.capas, ...(r.movimiento || [])].filter((x) => x.ficha === "abre" || x.ficha === "no abre").length;
    l.push(`| ${r.rol} | ${r.arranque_s} s | ${r.capas.length} | ${s.vacias.length} | ${s.pegadas.length} / ${s.sinImagen.length} | ${s.paginasMal.length} | ${s.js.length} | ${r.solo_admin_visible.length} | ${s.sinFicha.length} (${tocadas}) |`);
  }
  for (const r of resultados) {
    const s = resumen(r);
    l.push(``, `## ${r.rol}`);
    if (s.js.length) l.push(``, `Errores de JavaScript:`, ...s.js.map((e) => `- ${e.msg}${e.veces > 1 ? ` (×${e.veces})` : ""}`));
    if (s.vacias.length) l.push(``, `Capas vacías o sin datos:`, ...s.vacias.map((c) => `- ${c.nombre} → ${c.resultado}`));
    if (s.sinFicha.length) l.push(``, `Objetos tocados cuya ficha no se abrió:`, ...s.sinFicha.map((x) => `- ${x.n}`));
    if (s.pegadas.length) l.push(``, `Imágenes que no se quitaron:`, ...s.pegadas.map((i) => `- ${i.id}`));
    if (s.sinImagen.length) l.push(``, `Imágenes que no aparecieron en 30 s:`, ...s.sinImagen.map((i) => `- ${i.id}`));
    if (s.paginasMal.length) l.push(``, `Páginas con error:`, ...s.paginasMal.map((p) => `- ${p.pagina} (HTTP ${p.http}) ${p.errores.slice(0, 2).join(" · ")}`));
    if (r.solo_admin_visible.length) l.push(``, `Elementos de solo admin visibles:`, ...r.solo_admin_visible.map((x) => `- ${x}`));
    if (s.parpadeo) l.push(``, `Candados del menú que parpadean: ${r.parpadeo_candados} cambios en 6 s`);
    if ((r.comprobaciones || []).length) l.push(``, `Comprobaciones:`, ...r.comprobaciones.map((c) => `- ${c.ok ? "✅" : "❌"} ${c.nombre}${c.ok ? "" : ` (${c.detalle})`}`));
    if (r.grupos_vacios.length) l.push(``, `Grupos del menú sin casillas:`, ...r.grupos_vacios.map((x) => `- ${x}`));
    const datos = [...new Set(r.errores.filter((e) => e.tipo === "datos" || e.tipo === "red").map((e) => e.msg))];
    if (datos.length) l.push(``, `Datos propios que fallaron:`, ...datos.slice(0, 40).map((m) => `- ${m}`));
  }
  return l.join("\n") + "\n";
}

const inicio = new Date().toISOString();
const navegador = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
const resultados = [];
for (const rol of ROLES) {
  console.log(`== ${rol}`);
  try {
    const r = await probarRol(navegador, rol);
    if (rol === "admin" || rol === "demo") r.comprobaciones.push(await probarIdioma(navegador, rol));
    resultados.push(r);
  }
  catch (e) { resultados.push({ rol, errores: [{ tipo: "arranque", msg: String(e.message || e) }], capas: [], imagenes: [], movimiento: [], paginas: [], solo_admin_visible: [], grupos_vacios: [], arranque_s: null }); }
  const s = resumen(resultados.at(-1));
  console.log(`   capas ${resultados.at(-1).capas.length} (vacías ${s.vacias.length}) · imágenes pegadas ${s.pegadas.length} · páginas con error ${s.paginasMal.length} · JS ${s.js.length}`);
}
await navegador.close();
mkdirSync(SALIDA, { recursive: true });
writeFileSync(new URL("informe.json", SALIDA), JSON.stringify({ base: BASE, inicio, fin: new Date().toISOString(), resultados }, null, 1));
writeFileSync(new URL("informe.md", SALIDA), markdown(resultados, inicio));
const graves = resultados.reduce((n, r) => n + resumen(r).grave, 0);
console.log(graves ? `${graves} problema(s) grave(s): ver e2e/informe.md` : "Sin problemas graves.");
process.exit(graves ? 1 : 0);
