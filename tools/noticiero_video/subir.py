"""Sube el video de Brújula Diaria a YouTube (API de datos v3, subida reanudable). Sin dependencias externas.

Uso:  python3 tools/noticiero_video/subir.py DIR   (DIR con noticiero.mp4, guion.json y descripcion.txt)
      python3 tools/noticiero_video/subir.py --miniatura VIDEO_ID DIR   (solo pone DIR/miniatura.png a un video ya subido)
Variables de entorno (GitHub → Settings → Secrets; nunca en el código): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN.
El noticiero es solo para administración: los videos siempre se suben como privados (solo los ve la cuenta del canal). Si faltan las llaves, no hace nada y termina sin error.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from fecha_edicion import validar_edicion

TOKEN_URL = "https://oauth2.googleapis.com/token"
SUBIDA_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SUBIDA_URL_PATROCINIO = SUBIDA_URL + ",paidProductPlacementDetails"
MINIATURA_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId="
MINIATURA_MAX = 2 * 1024 * 1024  # límite de YouTube para miniaturas propias


def poner_miniatura(acceso, video_id, archivo, abrir=urllib.request.urlopen):
    """Miniatura propia (thumbnails.set, 50 unidades de cuota). Requiere el canal verificado por teléfono.
    Nunca detiene la corrida: si YouTube la rechaza, avisa y el video queda con la miniatura automática."""
    if not (video_id and os.path.exists(archivo)):
        return False
    if os.path.getsize(archivo) > MINIATURA_MAX:
        print("::warning title=Miniatura::La miniatura pesa más de 2 MB; YouTube no la acepta. Se queda la automática.")
        return False
    with open(archivo, "rb") as f:
        req = urllib.request.Request(MINIATURA_URL + urllib.parse.quote(video_id), data=f.read(), method="POST",
                                     headers={"Authorization": f"Bearer {acceso}", "Content-Type": "image/png"})
    try:
        with abrir(req, timeout=120):
            pass
    except urllib.error.HTTPError as e:
        motivo, texto = explicar_error(e.read().decode("utf-8", "replace"))
        extra = " Verifica el canal por teléfono en youtube.com/verify para poder usar miniaturas propias." if e.code == 403 else ""
        print(f"::warning title=YouTube no aceptó la miniatura (HTTP {e.code} {motivo})::{texto}{extra} El video sí se subió.")
        return False
    except (urllib.error.URLError, TimeoutError) as e:
        print(f"::warning title=Miniatura::No se pudo enviar la miniatura ({e}). El video sí se subió.")
        return False
    print("Miniatura propia puesta.")
    return True


def metadatos(g, descripcion, privacidad="private"):
    """Cuerpo de la petición: título, descripción, categoría Noticias y política (25), español, voz sintética declarada.
    El noticiero en video es solo para administración: siempre se sube como privado, sin importar lo que se pida."""
    privacidad = "private"
    return {
        "snippet": {"title": g["titulo"][:100], "description": descripcion[:4900], "categoryId": "25", "defaultLanguage": "es-419",
                    "defaultAudioLanguage": "es-419", "tags": ["Brújula Diaria", "noticias", "noticias de hoy", "noticias México", "México", "mundo", "economía", "mercados",
                             "tipo de cambio", "clima", "geopolítica", "resumen de noticias"]},
        "status": {"privacyStatus": privacidad, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
        # Con patrocinio, YouTube muestra «Incluye promoción pagada» al inicio del video (política de promociones pagadas).
        **({"paidProductPlacementDetails": {"hasPaidProductPlacement": True}} if g.get("patrocinio") else {}),
    }


AVISO_CADUCO = ("::error title=Permiso de YouTube caducado::El permiso para subir videos ya no es válido (la app de Google "
                "está en modo Prueba y el token dura 7 días, o se revocó). En tu computadora corre "
                "python3 tools/noticiero_video/autorizar.py y reemplaza el secreto YT_REFRESH_TOKEN en GitHub. "
                "El video de hoy quedó como artefacto de esta corrida.")


class PermisoCaducado(RuntimeError):
    pass


# Motivos frecuentes de HTTP 403 al subir (campo error.errors[].reason de la API de YouTube) → qué hacer.
MOTIVOS_403 = {
    "youtubeSignupRequired": "La cuenta que autorizó no tiene canal de YouTube. Corre autorizar.py y, al elegir cuenta, "
                             "elige la del canal (si es un canal de marca, elígelo en la lista de canales).",
    "accessNotConfigured": "La API «YouTube Data API v3» no está habilitada en el proyecto de Google Cloud donde creaste el "
                           "ID de cliente OAuth. Habilítala en APIs y servicios → Biblioteca, en ese mismo proyecto.",
    "SERVICE_DISABLED": "La API «YouTube Data API v3» no está habilitada en el proyecto del ID de cliente OAuth. "
                        "Habilítala en APIs y servicios → Biblioteca, en ese mismo proyecto.",
    "quotaExceeded": "Se agotó la cuota diaria de la API de YouTube del proyecto. Se reinicia a medianoche, hora del Pacífico; "
                     "si pasa seguido, usa un proyecto de Google Cloud aparte solo para el noticiero.",
    "insufficientPermissions": "El permiso concedido no incluye subir videos. Corre autorizar.py otra vez y acepta el permiso.",
    "forbidden": "YouTube no permite subir con esta cuenta (canal suspendido, sin verificar por teléfono o con límite de "
                 "subidas). Revisa youtube.com/verify y el estado del canal en YouTube Studio.",
}


def explicar_error(cuerpo):
    """Respuesta de error de Google (JSON) → (motivo, explicación en español)."""
    try:
        err = json.loads(cuerpo).get("error", {})
    except (ValueError, AttributeError):
        return "", ""
    motivos = [x.get("reason", "") for x in err.get("errors") or []] + [x.get("reason", "") for x in err.get("details") or []]
    for m in motivos:
        if m in MOTIVOS_403:
            return m, MOTIVOS_403[m]
    return (motivos[0] if motivos else ""), str(err.get("message", ""))[:300]


def token_de_acceso(cid, secreto, refresco, abrir=urllib.request.urlopen):
    datos = urllib.parse.urlencode({"client_id": cid, "client_secret": secreto, "refresh_token": refresco, "grant_type": "refresh_token"}).encode()
    try:
        with abrir(urllib.request.Request(TOKEN_URL, data=datos), timeout=60) as r:
            return json.load(r)["access_token"]
    except urllib.error.HTTPError as e:
        cuerpo = e.read()[:300].decode("utf-8", "replace") if hasattr(e, "read") else ""
        if e.code in (400, 401) and ("invalid_grant" in cuerpo or "unauthorized_client" in cuerpo):
            raise PermisoCaducado(cuerpo) from None
        raise


def subir(directorio):
    cid, secreto, refresco = (os.environ.get(k, "") for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and secreto and refresco):
        print("Sin llaves de YouTube (YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN): no se sube; el video queda como artefacto de la corrida.")
        return None
    with open(os.path.join(directorio, "guion.json"), encoding="utf-8") as f:
        g = json.load(f)
    with open(os.path.join(directorio, "descripcion.txt"), encoding="utf-8") as f:
        descripcion = f.read()
    try:
        validar_edicion(g, descripcion)
    except ValueError as exc:
        print(f"::error title=Fecha del video incoherente::{exc}")
        raise
    video = os.path.join(directorio, "noticiero.mp4")
    try:
        acceso = token_de_acceso(cid, secreto, refresco)
    except PermisoCaducado:
        print(AVISO_CADUCO)
        sys.exit(1)  # la corrida queda en rojo y GitHub avisa por correo; el artefacto ya se guardó
    cuerpo = json.dumps(metadatos(g, descripcion)).encode("utf-8")
    ini = urllib.request.Request(SUBIDA_URL_PATROCINIO if g.get("patrocinio") else SUBIDA_URL, data=cuerpo, method="POST", headers={
        "Authorization": f"Bearer {acceso}", "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(os.path.getsize(video))})
    try:
        with urllib.request.urlopen(ini, timeout=60) as r:
            destino = r.headers["Location"]
    except urllib.error.HTTPError as e:
        motivo, texto = explicar_error(e.read().decode("utf-8", "replace"))
        print(f"::error title=YouTube rechazó la subida (HTTP {e.code} {motivo})::{texto} El video quedó como artefacto de esta corrida.")
        sys.exit(1)
    with open(video, "rb") as f:
        put = urllib.request.Request(destino, data=f.read(), method="PUT", headers={"Authorization": f"Bearer {acceso}", "Content-Type": "video/mp4"})
    with urllib.request.urlopen(put, timeout=600) as r:
        res = json.load(r)
    print(f"Subido: https://youtu.be/{res.get('id')} ({res.get('status', {}).get('privacyStatus')})")
    poner_miniatura(acceso, res.get("id"), os.path.join(directorio, "miniatura.png"))
    if os.environ.get("GITHUB_OUTPUT") and res.get("id"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"video={res['id']}\n")  # el workflow guarda el guion para responder comentarios de este video
    return res.get("id")


def solo_miniatura(video_id, directorio):
    """Pone la miniatura a un video ya subido (p. ej. cuando YouTube la rechazó porque el canal no estaba verificado)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        print(f"::error title=Miniatura::«{video_id}» no es un identificador de video de YouTube (11 caracteres).")
        return False
    cid, secreto, refresco = (os.environ.get(k, "") for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and secreto and refresco):
        print("Sin llaves de YouTube (YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN): no se pone la miniatura.")
        return False
    try:
        acceso = token_de_acceso(cid, secreto, refresco)
    except PermisoCaducado:
        print(AVISO_CADUCO)
        return False
    return poner_miniatura(acceso, video_id, os.path.join(directorio, "miniatura.png"))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--miniatura":
        sys.exit(0 if solo_miniatura(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "salida") else 1)
    subir(sys.argv[1] if len(sys.argv) > 1 else "salida")
