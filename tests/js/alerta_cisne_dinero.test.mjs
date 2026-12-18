import { test } from "node:test";
import assert from "node:assert/strict";
import { htmlAlertas } from "../../js/alerta_cisne.js";

test("el aviso rojo separa los llamados sobre dinero, bancos e IA (18-dic-2026)", () => {
  const f = (p) => ({ properties: { fecha: "2026-12-01", emisor: "X", ...p } });
  const html = htmlAlertas([
    f({ tipo: "registro", titulo: "FORTRESS America", iso3: "USA" }),
    f({ tipo: "registro", grupo: "dinero", titulo: "Riesgo de retiros masivos hechos por agentes de IA", iso3: "MEX" }),
  ]);
  assert.match(html, /Llamados oficiales excepcionales <span>\(1\)/);
  assert.match(html, /Dinero, bancos y ataques digitales \(IA\) <span>\(1\)/);
  const i = html.indexOf("Dinero, bancos");
  assert.ok(html.indexOf("agentes de IA") > i && html.indexOf("FORTRESS") < i);
});
