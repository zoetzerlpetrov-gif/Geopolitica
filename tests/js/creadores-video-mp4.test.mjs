import test from "node:test";
import assert from "node:assert/strict";
import { codecsMP4 } from "../../js/creadores-video.js";

test("sin WebCodecs no se ofrece MP4 por esa vía (se usa MediaRecorder)", async () => {
  assert.equal(await codecsMP4(1080, 1920), null);
});

test("elige el primer H.264 soportado y AAC si existe", async () => {
  globalThis.VideoFrame = class {};
  globalThis.VideoEncoder = { isConfigSupported: async (c) => ({ supported: c.codec === "avc1.4d0028" }) };
  globalThis.AudioEncoder = { isConfigSupported: async (c) => ({ supported: true }) };
  try {
    assert.deepEqual(await codecsMP4(1080, 1920), { video: "avc1.4d0028", audio: "mp4a.40.2" });
    globalThis.AudioEncoder = { isConfigSupported: async (c) => ({ supported: c.codec === "opus" }) };
    assert.deepEqual(await codecsMP4(1080, 1920), { video: "avc1.4d0028", audio: "opus" });
  } finally { delete globalThis.VideoFrame; delete globalThis.VideoEncoder; delete globalThis.AudioEncoder; }
});

test("el muxer MP4 está en vendor y exporta Muxer", async () => {
  const m = await import("../../vendor/mp4-muxer/mp4-muxer.js");
  assert.equal(typeof m.Muxer, "function");
  assert.equal(typeof m.ArrayBufferTarget, "function");
});
