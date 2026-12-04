// Publicar el video del creador en SU canal de YouTube, desde su navegador.
// - El creador inicia sesión con Google (Google Identity Services) y autoriza solo «subir videos» (youtube.upload).
// - El token vive en memoria de la pestaña: no se guarda ni pasa por nuestro servidor.
// - El video siempre se sube PRIVADO; el creador lo revisa y lo hace público desde YouTube Studio.
// Requiere un «ID de cliente OAuth» de tipo Aplicación web (público, no es secreto) en config/creadores.json → youtube.client_id.

export const ALCANCE = "https://www.googleapis.com/auth/youtube.upload";
const SUBIDA = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status";

/** Metadatos válidos para YouTube: título ≤100 caracteres y descripción ≤5000, sin «<» ni «>»; siempre privado. */
export function metadatosYouTube({ titulo, descripcion = "", etiquetas = [] }) {
  const limpio = (s) => String(s || "").replace(/[<>]/g, "").trim();
  const t = limpio(titulo).replace(/\s+/g, " ").slice(0, 100) || "Video";
  const tags = []; let largo = 0;
  for (const e of etiquetas.map(limpio).filter(Boolean)) { if (largo + e.length > 450) break; tags.push(e); largo += e.length + 1; }
  return { snippet: { title: t, description: limpio(descripcion).slice(0, 5000), tags, categoryId: "22" },
    status: { privacyStatus: "private", selfDeclaredMadeForKids: false } };
}

/** Mensaje claro para los errores más comunes de la API. */
export function explicarError(status, cuerpo) {
  const razon = cuerpo?.error?.errors?.[0]?.reason || "";
  if (status === 401) return "La sesión de Google expiró. Vuelve a pulsar «Subir a mi YouTube».";
  if (razon === "quotaExceeded" || razon === "uploadLimitExceeded") return "YouTube alcanzó el límite de subidas de hoy. Intenta mañana o súbelo desde YouTube Studio.";
  if (razon === "youtubeSignupRequired") return "Esa cuenta de Google no tiene canal de YouTube. Crea tu canal en youtube.com y vuelve a intentar.";
  if (status === 403) return "Google no permitió la subida (permiso o verificación de la app pendiente). Súbelo desde YouTube Studio mientras tanto.";
  return `YouTube respondió ${status}${cuerpo?.error?.message ? `: ${cuerpo.error.message}` : ""}.`;
}

let gis = null;
function cargarGIS() {
  gis ||= new Promise((ok, mal) => {
    if (globalThis.google?.accounts?.oauth2) return ok();
    const s = document.createElement("script"); s.src = "https://accounts.google.com/gsi/client"; s.async = true;
    s.onload = () => ok(); s.onerror = () => { gis = null; mal(new Error("No se pudo cargar el inicio de sesión de Google.")); };
    document.head.append(s);
  });
  return gis;
}

/** Abre la ventana de Google y devuelve un token de acceso de corta duración (solo para subir videos). */
export async function pedirPermiso(clientId) {
  await cargarGIS();
  return new Promise((ok, mal) => {
    const cliente = google.accounts.oauth2.initTokenClient({
      client_id: clientId, scope: ALCANCE,
      callback: (r) => (r.error ? mal(new Error("No se concedió el permiso para subir a YouTube.")) : ok(r.access_token)),
      error_callback: () => mal(new Error("Se cerró la ventana de Google antes de autorizar.")),
    });
    cliente.requestAccessToken({ prompt: "" });
  });
}

/** Subida reanudable: 1) se crea la sesión con los metadatos; 2) se envía el archivo con avance. Devuelve el id del video. */
export async function subirVideo({ token, blob, meta, alProgreso = () => {} }) {
  const r = await fetch(SUBIDA, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json; charset=UTF-8",
    "X-Upload-Content-Type": blob.type || "video/mp4", "X-Upload-Content-Length": String(blob.size) }, body: JSON.stringify(meta) });
  if (!r.ok) throw new Error(explicarError(r.status, await r.json().catch(() => null)));
  const destino = r.headers.get("Location");
  if (!destino) throw new Error("YouTube no devolvió la dirección de subida.");
  return new Promise((ok, mal) => {
    const x = new XMLHttpRequest();
    x.open("PUT", destino); x.setRequestHeader("Authorization", `Bearer ${token}`); x.setRequestHeader("Content-Type", blob.type || "video/mp4");
    x.upload.onprogress = (e) => e.lengthComputable && alProgreso(e.loaded / e.total);
    x.onload = () => {
      let cuerpo = null; try { cuerpo = JSON.parse(x.responseText); } catch { /* sin cuerpo */ }
      return x.status >= 200 && x.status < 300 && cuerpo?.id ? ok(cuerpo.id) : mal(new Error(explicarError(x.status, cuerpo)));
    };
    x.onerror = () => mal(new Error("Se cortó la conexión durante la subida."));
    x.send(blob);
  });
}
