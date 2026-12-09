// Toma una captura 1280×720 de la miniatura de Brújula Diaria (miniatura.py escribe el HTML).
// Uso: node miniatura.mjs PAGINA.html SALIDA.png
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const [, , pagina, salida] = process.argv;
const nav = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const p = await nav.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
await p.goto("file://" + path.resolve(pagina));
await p.evaluate(() => document.fonts.ready);
await p.screenshot({ path: salida });
await nav.close();
