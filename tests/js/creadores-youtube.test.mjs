import test from "node:test";
import assert from "node:assert/strict";
import { metadatosYouTube, explicarError, subirVideo } from "../../js/creadores-youtube.js";

test("los metadatos siempre son privados y respetan los límites de YouTube", () => {
  const m = metadatosYouTube({ titulo: "  <b>Ahorro</b>   en " + "x".repeat(200), descripcion: "a<b>c", etiquetas: ["finanzas", "", "méxico"] });
  assert.equal(m.status.privacyStatus, "private");
  assert.equal(m.status.selfDeclaredMadeForKids, false);
  assert.ok(m.snippet.title.length <= 100);
  assert.ok(!/[<>]/.test(m.snippet.title + m.snippet.description));
  assert.deepEqual(m.snippet.tags, ["finanzas", "méxico"]);
  assert.equal(metadatosYouTube({ titulo: "" }).snippet.title, "Video");
});

test("errores comunes con mensaje claro", () => {
  assert.match(explicarError(401, null), /expiró/);
  assert.match(explicarError(403, { error: { errors: [{ reason: "quotaExceeded" }] } }), /límite/);
  assert.match(explicarError(401 + 2, { error: { errors: [{ reason: "youtubeSignupRequired" }] } }), /canal/);
});

test("si YouTube rechaza la sesión de subida, no se envía el archivo", async () => {
  const antes = globalThis.fetch;
  globalThis.fetch = async (url, op) => {
    assert.match(url, /uploadType=resumable/);
    assert.equal(JSON.parse(op.body).status.privacyStatus, "private");
    return { ok: false, status: 403, json: async () => ({ error: { errors: [{ reason: "forbidden" }] } }), headers: new Map() };
  };
  try {
    await assert.rejects(subirVideo({ token: "t", blob: new Blob(["x"], { type: "video/mp4" }), meta: metadatosYouTube({ titulo: "a" }) }), /YouTube Studio/);
  } finally { globalThis.fetch = antes; }
});
