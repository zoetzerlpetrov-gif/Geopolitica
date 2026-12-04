import test from "node:test";
import assert from "node:assert/strict";
import { firmaValida, planDeSuscripcion, planCreadorDeSuscripcion, aplicarSuscripcion, avisoMercadoPago } from "../../cloudflare/planes/mercadopago.js";

const SECRETO = "secreto-de-prueba";
async function firmar(id, reqId, ts) {
  const llave = await crypto.subtle.importKey("raw", new TextEncoder().encode(SECRETO), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const f = await crypto.subtle.sign("HMAC", llave, new TextEncoder().encode(`id:${id};request-id:${reqId};ts:${ts};`));
  return [...new Uint8Array(f)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
const db = () => { const q = []; return { q, prepare: (s) => ({ run: async () => q.push([s]), bind: (...v) => ({ run: async () => q.push([s, v]) }) }) }; };

test("firma de Mercado Pago: válida, alterada y vencida", async () => {
  const ts = Math.floor(Date.now() / 1000), url = new URL("https://admin.dominusosint.com/cuenta/mercadopago/aviso?data.id=ABC123&type=subscription_preapproval");
  const v1 = await firmar("abc123", "req-1", ts);
  const req = (firma) => new Request(url, { method: "POST", headers: { "x-signature": firma, "x-request-id": "req-1" } });
  assert.equal(await firmaValida(req(`ts=${ts},v1=${v1}`), url, SECRETO), true);
  assert.equal(await firmaValida(req(`ts=${ts},v1=${"0".repeat(64)}`), url, SECRETO), false);
  assert.equal(await firmaValida(req(`ts=${ts - 3600},v1=${await firmar("abc123", "req-1", ts - 3600)}`), url, SECRETO), false, "aviso viejo: se rechaza");
  assert.equal(await firmaValida(req("basura"), url, SECRETO), false);
});

test("el plan se deduce del nombre del plan de Mercado Pago", () => {
  assert.equal(planDeSuscripcion({ reason: "DOMINUS OSINT · Recon" }), "recon");
  assert.equal(planDeSuscripcion({ reason: "dominus analyst mensual" }), "analyst");
  assert.equal(planDeSuscripcion({ reason: "Plan Command" }), "command");
  assert.equal(planDeSuscripcion({ reason: "Otro producto" }), null);
});

test("alta con autorizada, baja con cancelada, nada sin correo", async () => {
  const d = db();
  const alta = await aplicarSuscripcion(d, { status: "authorized", payer_email: "Cliente@Ejemplo.com", reason: "DOMINUS · Analyst", next_payment_date: "2026-12-20T00:00:00Z" });
  assert.deepEqual([alta.estado, alta.email, alta.plan], ["activado", "cliente@ejemplo.com", "analyst"]);
  assert.match(d.q[0][0], /ON CONFLICT\(email\) DO UPDATE/);
  assert.deepEqual(d.q[0][1].slice(0, 2), ["cliente@ejemplo.com", "analyst"], "valores como parámetros");
  const baja = await aplicarSuscripcion(d, { status: "cancelled", payer_email: "cliente@ejemplo.com", reason: "DOMINUS · Analyst" });
  assert.equal(baja.estado, "cancelado");
  assert.equal((await aplicarSuscripcion(d, { status: "authorized", payer_email: "", reason: "Recon" })).estado, "sin-correo");
});

test("el aviso sin firma válida se rechaza sin tocar la base", async () => {
  const d = db(), url = new URL("https://admin.dominusosint.com/cuenta/mercadopago/aviso?data.id=1");
  const r = await avisoMercadoPago(new Request(url, { method: "POST", body: "{}" }), url, { MP_ACCESS_TOKEN: "x", MP_WEBHOOK_SECRET: SECRETO, OSINT_PLANS_DB: d }, "CREATE");
  assert.equal(r.status, 401);
  assert.equal(d.q.length, 0);
  assert.equal((await avisoMercadoPago(new Request(url, { method: "POST" }), url, {}, "CREATE")).status, 503, "sin secretos: no disponible");
});

test("«Simular notificación» (id de ejemplo inexistente): se registra y se responde 200, sin reintentos", async (t) => {
  const SEC = "secreto-de-prueba", ts = Math.floor(Date.now() / 1000);
  const llave = await crypto.subtle.importKey("raw", new TextEncoder().encode(SEC), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const f = await crypto.subtle.sign("HMAC", llave, new TextEncoder().encode(`id:123456;request-id:r1;ts:${ts};`));
  const v1 = [...new Uint8Array(f)].map((b) => b.toString(16).padStart(2, "0")).join("");
  const url = new URL("https://admin.dominusosint.com/cuenta/mercadopago/aviso?data.id=123456&type=subscription_preapproval");
  const q = []; const d = { prepare: (s) => ({ run: async () => q.push([s]), bind: (...v) => ({ run: async () => q.push([s, v]) }) }) };
  t.mock.method(globalThis, "fetch", async () => new Response("{}", { status: 404 }));
  const req = new Request(url, { method: "POST", headers: { "x-signature": `ts=${ts},v1=${v1}`, "x-request-id": "r1" }, body: JSON.stringify({ type: "subscription_preapproval", data: { id: "123456" } }) });
  const r = await avisoMercadoPago(req, url, { MP_ACCESS_TOKEN: "x", MP_WEBHOOK_SECRET: SEC, OSINT_PLANS_DB: d }, "CREATE TABLE x");
  assert.equal(r.status, 200);
  assert.ok(q.some(([s, v]) => /INSERT INTO dominus_pagos/.test(s) && v?.[2] === "no-encontrada"));
});

test("Estudio para creadores: el plan se reconoce y se activa o da de baja como cortesía de Mercado Pago", async () => {
  assert.equal(planCreadorDeSuscripcion({ reason: "DOMINUS · Creador inicial" }), "inicial");
  assert.equal(planCreadorDeSuscripcion({ reason: "DOMINUS · Creador" }), "creador");
  assert.equal(planCreadorDeSuscripcion({ reason: "DOMINUS · Analyst" }), null);
  const q = [];
  const d = { prepare: (s) => ({ run: async () => q.push([s]), bind: (...v) => ({ run: async () => q.push([s, v]), _s: s, _v: v }) }),
    batch: async (xs) => { for (const x of xs) q.push([x._s, x._v]); } };
  const alta = await aplicarSuscripcion(d, { id: "sus1", status: "authorized", payer_email: "Ana@Ejemplo.com", reason: "DOMINUS · Creador inicial", next_payment_date: "2027-01-04T00:00:00Z" });
  assert.deepEqual([alta.estado, alta.email, alta.plan], ["activado", "ana@ejemplo.com", "creadores:inicial"]);
  const ins = q.find(([s]) => /INSERT INTO dominus_cortesias/.test(s));
  assert.ok(ins, "alta en dominus_cortesias");
  assert.deepEqual(ins[1].slice(0, 2), ["ana@ejemplo.com", "inicial"]);
  assert.ok(ins[1][2] > Date.parse("2027-01-04T00:00:00Z") / 1000, "vence después del siguiente cobro (gracia)");
  assert.ok(q.some(([s]) => /DELETE FROM dominus_cortesias .*creada_por = 'mercadopago'/.test(s)), "reemplaza solo su propia fila, no cortesías manuales");
  const baja = await aplicarSuscripcion(d, { status: "cancelled", payer_email: "ana@ejemplo.com", reason: "DOMINUS · Creador inicial" });
  assert.equal(baja.estado, "cancelado");
  assert.ok(q.some(([s]) => /UPDATE dominus_cortesias SET vence/.test(s)));
});
