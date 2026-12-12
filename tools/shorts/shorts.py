#!/usr/bin/env python3
"""Shorts temáticos de DOMINUS para YouTube (vertical 1080×1920, menos de 60 s).

Cada día un tema distinto (config/shorts.json) que no repite Brújula Diaria: 3 titulares recientes en español de esa
sección del Noticiero, con su medio. Paleta distinta en cada short (tools/shorts/paletas.py), voz sintética (Kokoro,
como Brújula Diaria), música y efectos propios sintetizados con ffmpeg (sin licencias de terceros).

Uso:  python3 tools/shorts/shorts.py SALIDA [--noticiero ARCHIVO_O_URL] [--tema SECCION] [--fecha AAAA-MM-DD]
Salida: SALIDA/short.mp4, guion.json, descripcion.txt, miniatura.png. Con --sin-video solo escribe el guion.
Solo título, enlace, medio y fecha de cada nota: nunca el texto del artículo.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import html
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import date, datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(RAIZ, "tools", "noticiero_video"))
from paletas import paleta_del_dia  # noqa: E402
# Mismas reglas de pronunciación que Brújula Diaria: cifras a la mexicana (12,000 = doce mil; 12.00 = doce punto cero cero;
# 12,01 = doce punto cero uno; 12.000 de España = doce mil), fechas, palabras en inglés como en inglés y nombres de medios.
from guion import para_voz, voz_titular, medio_para_voz  # noqa: E402
from mapa import mapa_de  # noqa: E402
sys.path.insert(0, os.path.join(RAIZ, "tools", "salud"))
import vigilancia as V  # noqa: E402
sys.path.insert(0, os.path.join(RAIZ, "tools", "red"))
from estafas_prevencion import perfil_estafa  # noqa: E402
import precios as PRECIOS  # noqa: E402

# Titulares que prometen consejos («cómo identificar…», «qué hacer si…»): el público espera oírlos.
PROMETE_CONSEJOS = re.compile(r"\bc[oó]mo (identificar|evitar|detectar|reconocer|protegerte|protegerse|prevenir|cuidarte)|qu[eé] hacer|"
                              r"consejos|recomendaciones|se[ñn]ales|tips\b|claves para|evita (caer|ser)", re.I)


def con_consejos(items, seccion):
    """En estafas: si el titular promete consejos, se agregan señales para reconocerla y qué hacer si ya ocurrió
    (orientación general propia, no del caso)."""
    if seccion != "ciberseguridad":
        return items
    out = []
    for it in items:
        p = perfil_estafa(it["titulo"]) if PROMETE_CONSEJOS.search(it["titulo"]) else None
        out.append({**it, "detalle": f"{p['senales']}. {p['si_te_paso']}", "orientacion": True} if p else it)
    return out

# Short de alerta: virus, bacterias o enfermedades nuevas en el mundo (datos de tools/salud/salud.py vía SALUD_DIR).
TEMA_BROTES = {"seccion": "salud", "nombre": "Vigilancia de brotes", "gancho": "Brotes que hay que tener en la mira", "icono": "🦠",
               "hashtags": ["Salud", "Brotes", "Epidemiología"],
               # Tono informativo: no se pregunta «cuál te gustó más» de una enfermedad ni se pide «like si te sirvió».
               "sub": "{n} brotes que hay que tener en la mira 👇", "intro": "{gancho}. Estos son {n} brotes que vigilan hoy las autoridades y los medios.",
               "cierre_titulo": "Infórmate y cuídate", "cta": ["🏥 Centro de salud", "📢 Fuentes oficiales", "🔁 Comparte"], "cierre": "Ante cualquier síntoma, acude a tu centro de salud. Para avisos oficiales, consulta a la Secretaría de Salud o a la autoridad sanitaria de tu país. Comparte para que más personas estén informadas."}


def leer_salud(carpeta=None):
    carpeta = carpeta or os.environ.get("SALUD_DIR", "")
    out = {}
    for k, archivo in (("oficial", "salud_oficial.geojson"), ("noticias", "salud_noticias.geojson")):
        try:
            with open(os.path.join(carpeta, archivo), encoding="utf-8") as f:
                out[k] = json.load(f)
        except (OSError, ValueError):
            pass
    return out


# Una alerta desplaza al tema del día solo si apareció en las últimas 26 h: un foco «nuevo» lo es durante 72 h y,
# sin este límite, el mismo short de brotes salía tres días seguidos (3 y 4-dic-2026).
ALERTA_HORAS = 26


def items_brotes(salud, n=3, ahora=None):
    """Titulares propios («Ébola en Uganda: aviso de OMS») de los focos a vigilar; la alerta va primero.
    «alerta» marca solo las alertas que aparecieron en las últimas ALERTA_HORAS (las que cambian el tema del día)."""
    ahora = ahora or datetime.now(timezone.utc)
    lista = V.focos(salud.get("oficial"), salud.get("noticias"), ahora=ahora, horas=72, n=8)
    alertas = V.alerta(lista)
    orden = alertas + [x for x in lista if x not in alertas]
    reciente = lambda x: (x.get("inicio") or x["fecha"]) >= ahora - timedelta(hours=ALERTA_HORAS)  # noqa: E731
    return [{"titulo": V.frase(x), "detalle": V.descripcion(x), "medio": x["fuente"] or "OMS", "url": x["url"], "seccion": "salud",
             "alerta": x in alertas and reciente(x)} for x in orden[:n]]

NOTICIERO = "https://dominusosint.com/data/vivos/noticiero.json"
PALABRAS_ES = {"el", "la", "de", "que", "en", "los", "las", "y", "del", "un", "una", "por", "con", "para", "se", "su", "al", "es", "más"}
ORDINALES = ["Uno", "Dos", "Tres", "Cuatro", "Cinco"]
# Temas ligeros (viajes, espectáculos, moda…): se saltan titulares de muertes, violencia o accidentes.
# Todos los temas: se descarta la violencia (el canal es para público general).
VIOLENTO = re.compile(r"\b(asesin|homicid|balacera|balea|disparo|ejecutad|secuestr|narco|cartel|c[áa]rtel|violaci|feminicid|masacre|fosa|cad[áa]ver|desmembr|tortur|ataque armado|sicari)", re.I)
TRAGICO = re.compile(r"\b(muer[et]|muri[óo]|fallec|asesin|homicid|matan|cad[áa]ver|accidente|choque|balacera|disparo|ataque|violaci|secuestr|desaparec|tragedia|herid[oa]s?|v[íi]ctima|incendio|explosi[óo]n|narco|extorsi|abuso|robo|asalt|fraude|denuncia|critican|polémica)", re.I)


def config():
    with open(os.path.join(RAIZ, "config", "shorts.json"), encoding="utf-8") as f:
        return json.load(f)


# Palabras funcionales y letras propias de cada idioma: los acentos solos no bastan (el francés también lleva «é»).
_IDIOMAS = {
    "es": ({"el", "la", "de", "que", "en", "los", "las", "y", "del", "un", "una", "por", "con", "para", "se", "su", "al", "es",
            "más", "como", "tras", "sobre", "ya", "suma", "cómo", "qué", "hoy", "sus", "este", "esta"}, r"[¿¡]|ción\b|ciones\b"),
    # Solo palabras que no existen (o casi no se usan) en español, para que no empaten con él.
    "fr": ({"le", "les", "des", "du", "et", "est", "une", "aux", "au", "pour", "sur", "dans", "avec", "qui", "ce", "ça", "à",
            "comment", "pas", "plus", "ses", "été", "arrivée"}, r"[çèêàùœâîôû]|\b(l|d|qu)'|\s[:?!]"),
    "pt": ({"os", "do", "das", "em", "é", "um", "uma", "com", "não", "ao", "pelo", "pela", "seu", "sua", "mais", "cumpre",
            "também", "já", "após", "contra", "dois", "são", "foi", "está", "hora", "diz", "dizem", "da", "deve", "devem", "pode",
            "podem", "ainda", "isso", "essa", "esse", "você", "aos", "às", "muito", "nova", "novo", "pelos", "pelas", "diretor"},
     # Terminaciones con acento que el español escribe sin él: litígio, bancário, memória, ciência, distância (8-dic-2026).
     r"[ãõ]|ção\b|ções\b|(?<!\w)é(?!\w)|ário\b|ários\b|ória\b|ório\b|ência\b|ância\b|ígio\b"),
    "en": ({"the", "of", "and", "to", "in", "for", "on", "with", "is", "are", "at", "by", "from", "how", "after", "new", "says", "his", "her",
            "has", "have", "was", "will", "be", "an", "its", "their", "who", "what", "why", "over", "into", "up", "out", "so", "pays",
            "amid", "back", "gets", "years", "risks", "as", "that", "this", "not", "but", "more", "than", "been", "were", "takes",
            "grips", "toll", "nations", "south", "north", "island", "drought"},
     # «El Nino» suma una palabra al español («el»): sin más palabras del inglés, el empate lo ganaba el español (12-dic-2026).
     r"\b\w+'s\b|[‘’]"),
    "it": ({"il", "gli", "della", "di", "che", "per", "non", "nella", "sono", "alla", "come", "dei", "delle", "nel", "sul",
            "questo", "anche", "sopra", "volte", "dopo", "ancora", "oggi", "nessun", "nessuno", "nessuna", "meglio", "più",
            "perché", "molto", "sempre", "degli", "dalla", "anni", "ecco"},
     # «cc» antes de a/o/u, «zz» y «vv» casi no existen en español («accordo», «avvelenato», «prezzi»).
     r"\b(dell|nell|all|un)'|zion[ei]\b|ersi\b|\bgli\b|[ìò]|\w[àù](?!\w)|cc[aou]|zz|vv"),
}

def idioma(texto):
    """«es», «fr», «pt», «en» o «it» según palabras funcionales y letras propias (la más probable)."""
    t = str(texto or "").lower()
    palabras = re.findall(r"[a-záéíóúñüçèêàùœâîôûãõ']+", t)
    # Otro alfabeto (hindi, árabe, chino, cirílico…): no es español.
    letras = re.findall(r"[^\W\d_]", t)
    if letras and sum(1 for c in letras if c <= "ɏ") < 0.7 * len(letras):
        return "otro"
    puntos = {k: sum(1 for w in palabras if w in fun) + 2 * len(re.findall(rx, t)) for k, (fun, rx) in _IDIOMAS.items()}
    puntos["es"] += t.count("ñ")  # la «ñ» suma poco: aparece en nombres propios dentro de otros idiomas («El Niño»)
    # En empate gana el español; las listas de cada idioma solo llevan palabras que no comparte con el español.
    mejor = max(puntos, key=lambda k: (puntos[k], k == "es"))
    if puntos[mejor]:
        return mejor
    # Sin palabras funcionales («Firma Maru Paquete Económico 2027»): acentos del español y ninguna letra de otro idioma.
    if re.search(r"[áéíóúñ]", t) and not re.search(r"[ěščřžůťňďľĺôäăâđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", t):
        return "es"
    return "otro"  # sin ninguna señal: no se da por español


def es_espanol(texto):
    return idioma(texto) == "es"


INSTRUCCIONES_TRADUCIR = """Traduce al español de México este titular de noticia, como lo escribiría un periódico mexicano: natural y
claro, no palabra por palabra (por ejemplo «scammers» = «estafadores», «aggrieved» = «inconformes»). Conserva los nombres
propios, cifras y monedas (cifras en formato de México: coma para miles, punto para decimales). No agregues nada que no
diga el titular. Responde solo JSON: {"titulo": "<titular en español>"}"""


def traductor_ia(url, timeout=90):
    """Función titular → titular en español con la IA local (llama.cpp del workflow) o None si no hay IA."""
    if not url:
        return None
    def traducir(titulo):
        cuerpo = {"model": "local", "temperature": 0.1, "max_tokens": 120, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": INSTRUCCIONES_TRADUCIR}, {"role": "user", "content": titulo}]}
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                texto = json.loads(r.read())["choices"][0]["message"]["content"]
            t = re.sub(r"\s+", " ", str(json.loads(re.search(r"\{.*\}", texto, re.S).group(0)).get("titulo") or "")).strip().strip('"«»“”')
        except Exception:  # noqa: BLE001  sin traducción: el titular se descarta
            return None
        return t if 3 <= len(t.split()) <= 30 and es_espanol(t) and not re.search(r"https?://", t) else None
    return traducir


# Contexto de cada nota (8-dic-2026): el titular solo no siempre explica nada, y uno en primera persona («Probé el
# Google Watch 5») sonaba como si lo hubiera probado el canal. Se usa el resumen corto que el propio medio publica para
# compartir la nota (og:description), respetando robots.txt; NO se guarda: solo sirve para que la IA local escriba una o
# dos frases propias, en tercera persona y sin inventar datos.
AGENTE = "DOMINUS-shorts/1.0 (+https://dominusosint.com)"
PRIMERA_PERSONA = re.compile(r"^[¿¡«\"']?\s*(prob[ée]|probamos|us[ée]\b|usamos|viaj[ée]|com[íi]\b|estuve|fui\b|me\s|mi\s|mis\s|nos\s|nuestr|"
                             r"lo prob|la prob|los prob|las prob|as[íi] (fue|es) mi|he\s|hemos\s|compr[ée]\b|vi\b|le[íi]\b|jugu[ée]|escuch[ée])", re.I)
INSTRUCCIONES_CONTEXTO = """Eres editor de un canal de noticias en español de México para público general. Recibes el titular de una
nota, el nombre del medio y el resumen breve que el propio medio publica. Responde SOLO un JSON {"titular": "...", "contexto": "..."}.
- titular: el mismo hecho, en tercera persona, claro y neutral, de 6 a 16 palabras. Si el titular original está en primera persona
  («Probé…», «Mi experiencia con…»), atribúyelo al medio («Una reseña de <medio> pone a prueba…»). Nunca escribas en primera persona.
- contexto: una o dos frases, de 12 a 24 palabras en total, que expliquen de qué trata la nota y por qué le importa a alguien,
  usando SOLO datos del titular y del resumen. No inventes cifras, fechas, precios ni opiniones; no repitas el titular.
  Si el resumen no aporta nada nuevo, deja «contexto» vacío."""


def leer_url(url, timeout=10, limite=300_000):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept-Language": "es-MX,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limite).decode(r.headers.get_content_charset() or "utf-8", "replace")


def permitido(url, leer=leer_url):
    """robots.txt del sitio: si lo prohíbe o no se puede leer (salvo que no exista), la nota se queda sin resumen."""
    u = urllib.parse.urlsplit(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(leer(f"{u.scheme}://{u.netloc}/robots.txt").splitlines())
    except urllib.error.HTTPError as e:
        return e.code == 404
    except Exception:  # noqa: BLE001
        return False
    return rp.can_fetch(AGENTE, url)


def resumen_del_medio(url, leer=leer_url):
    """og:description o description de la página (máximo 400 caracteres) o «» si robots.txt no lo permite o no hay."""
    try:
        if not permitido(url, leer):
            return ""
        pagina = leer(url)
    except Exception:  # noqa: BLE001
        return ""
    for patron in (r'<meta[^>]+property=["\']og:description["\'][^>]*content=["\']([^"\']+)', r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*property=["\']og:description',
                   r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']+)', r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*name=["\']description'):
        m = re.search(patron, pagina, re.I)
        if m:
            return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:400]
    return ""


def titular_en_tercera(titulo, medio):
    """Sin IA: un titular en primera persona se cita como reseña del medio para que no parezca del canal."""
    citado = titulo.strip(' «»"')
    return f"Reseña de {medio}: «{citado}»" if PRIMERA_PERSONA.search(titulo) else titulo


def contextualizador(url, timeout=90, resumen=resumen_del_medio):
    """Función item → item con «titular» en tercera persona y «detalle» de contexto (IA local); sin IA solo corrige la
    primera persona."""
    def ia(it, res):
        cuerpo = {"model": "local", "temperature": 0.1, "max_tokens": 200, "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": INSTRUCCIONES_CONTEXTO},
                               {"role": "user", "content": json.dumps({"titular": it["titulo"], "medio": it["medio"], "resumen": res}, ensure_ascii=False)}]}
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            texto = json.loads(r.read())["choices"][0]["message"]["content"]
        return json.loads(re.search(r"\{.*\}", texto, re.S).group(0))

    def aplicar(it):
        base = {**it, "titulo": titular_en_tercera(it["titulo"], it["medio"])}
        if not url or it.get("detalle"):
            return base
        res = resumen(it["url"])
        try:
            d = ia(it, res)
        except Exception:  # noqa: BLE001  sin IA o respuesta inválida: titular corregido, sin contexto
            return base
        limpio = lambda t: re.sub(r"\s+", " ", str(t or "")).strip().strip('"«»“”')  # noqa: E731
        tit, ctx = limpio(d.get("titular")), limpio(d.get("contexto"))
        if 4 <= len(tit.split()) <= 20 and es_espanol(tit) and not PRIMERA_PERSONA.search(tit) and not re.search(r"https?://", tit):
            base["titulo"] = tit[:TITULAR_MAX]
        if res and 6 <= len(ctx.split()) <= 30 and es_espanol(ctx) and not re.search(r"https?://|\b(yo|probé|nosotros)\b", ctx, re.I):
            base["detalle"] = ctx.rstrip(".")
        return base
    return lambda items: [aplicar(it) for it in items]


def tema_del_dia(temas, dia, forzado=None):
    """Tema por día del año (rota todos antes de repetir) o el que se pida con --tema."""
    if forzado:
        for t in temas:
            if t["seccion"] == forzado:
                return t
        raise SystemExit(f"Tema desconocido: {forzado}")
    return temas[date.fromisoformat(str(dia)[:10]).toordinal() % len(temas)]


# Varios reels al día (config «reels_por_dia»): turno 0 = tema del día (o precios el miércoles, o el especial con fecha),
# turno 1 = otro tema de noticias a media lista de distancia, turno 2 = vigilancia de brotes SOLO si hay una alerta nueva.
# Antes una alerta desplazaba al tema del día y el canal repetía brotes (3, 4 y 8-dic-2026) en lugar de noticias.
def tema_del_turno(temas, dia, turno=0):
    """Tema de noticias del turno: el 0 rota día a día; el 1 va a media lista para que nunca coincidan."""
    i = date.fromisoformat(str(dia)[:10]).toordinal() % len(temas)
    return temas[(i + turno * (len(temas) // 2)) % len(temas)]


TITULAR_MAX = 140


def normal(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")


def sin_medio(titulo, medio):
    """Quita el nombre del medio pegado al final del titular («… – Publimetro Colombia» de publimetro.co)."""
    m = re.match(r"(.*\S)\s+[–—|-]\s+([^–—|]{2,45})$", titulo or "")
    if m:
        primera = re.sub(r"[^a-z0-9]", "", normal(m.group(2).split()[0]))
        if len(primera) >= 3 and primera in re.sub(r"[^a-z0-9]", "", normal(medio)):
            return m.group(1).rstrip(" :–—-|")
    return titulo


def elegir_titulares(noticiero, seccion, n=3, horas=72, ahora=None, ligero=False, traducir=None, max_traducciones=6,
                     requiere=None, preferir=None, excluye=None):
    """Titulares recientes de la sección, de medios distintos y sin repetir título (y sin notas trágicas si el tema es
    ligero). Primero los que ya están en español; solo si faltan se traducen otros con `traducir` (IA local). Sin
    traductor, los de otro idioma se omiten. `requiere` (regex): el titular debe nombrar el tema, porque la sección
    se arma con el texto completo de la nota y un titular sin relación confunde (11-dic-2026: «alertas tempranas» en el
    reel de teorías y verificaciones). `excluye` (regex): titulares que nombran el tema pero son de otra cosa (12-dic-2026:
    el club de futbol Huracán en el reel de clima; se revisa también el enlace y el medio, porque el titular «Matías Biscay al
    mando de Galíndez y Caicedo en Huracán» no dice que es futbol). `preferir` (regex): esos titulares van primero aunque haya otros más recientes."""
    ahora = ahora or datetime.now(timezone.utc)
    limite = (ahora - timedelta(hours=horas)).isoformat()
    notas = [x for x in (noticiero or {}).get("notas", []) if seccion in (x.get("s") or []) and x.get("u", "").startswith("https://")]
    notas.sort(key=lambda x: str(x.get("f", "")), reverse=True)
    out, medios, titulos = [], set(), set()

    vistas = []  # palabras clave de cada nota elegida: la misma historia de dos medios no se repite

    def palabras(t):
        return {w for w in re.findall(r"[a-záéíóúñü0-9]{4,}", normal(t))}

    def nombres(t):
        """Nombres propios: con mayúscula fuera del inicio («… de WhatsApp») o con mayúscula interna (WhatsApp, OpenAI)."""
        ws = re.findall(r"[\wáéíóúñüÁÉÍÓÚÑÜ]+", t)
        return {normal(w) for i, w in enumerate(ws) if len(w) >= 3 and ((i and w[0].isupper()) or any(c.isupper() for c in w[1:]))}

    def agregar(x, tit, original=""):
        clave = tit.lower()[:60]
        pal = palabras(tit)
        # La misma historia de dos medios: 3 palabras clave en común, o un nombre propio y otra palabra
        # («WhatsApp introduce alerta de estafas…» y «WhatsApp lanza función de alerta contra fraudes»).
        if any((len(pal & v) >= 3 and len(pal & v) / max(1, min(len(pal), len(v))) >= 0.4)
               or (len(pal & v) >= 2 and (nombres(tit) | vn) & pal & v) for v, vn in vistas):
            return
        # Más de 140 caracteres suele ser una descripción, no un titular: se cortaría a media palabra en pantalla y voz.
        if len(tit) > TITULAR_MAX:
            return
        if not tit or clave in titulos or (x.get("m") in medios and len(notas) > n * 2) or VIOLENTO.search(tit) or (ligero and TRAGICO.search(tit)):
            return
        if requiere and not re.search(requiere, normal(tit)):
            return
        if excluye and re.search(excluye, normal(f"{tit} {x.get('u', '')} {x.get('m', '')}")):  # el enlace delata la sección: /deportes/, futbolizados.com
            return
        titulos.add(clave); medios.add(x.get("m")); vistas.append((pal, nombres(tit)))
        out.append({"titulo": tit[:180], "medio": str(x.get("m", "")).strip()[:60], "url": x["u"], "fecha": str(x.get("f", ""))[:10],
                    **({"original": original[:180], "traducido": True} if original else {})})

    limpio = lambda x: sin_medio(re.sub(r"\s+", " ", str(x.get("t", ""))).strip(), x.get("m"))  # noqa: E731
    recientes = [x for x in notas if str(x.get("f", "")) >= limite]
    if preferir:  # orden estable: dentro de cada grupo se conserva el más reciente primero
        recientes.sort(key=lambda x: not re.search(preferir, normal(limpio(x))))
    # 1) En español: los recientes y, si no alcanza, el más reciente aunque sea viejo (como antes).
    for x in (recientes or notas[:1]) + [y for y in notas[:1] if y not in recientes]:
        if len(out) == n:
            break
        if es_espanol(limpio(x)):
            agregar(x, limpio(x))
    # 2) Solo si faltan: traducciones de los recientes en otro idioma.
    intentos = 0
    for x in recientes:
        if len(out) == n or not traducir or intentos >= max_traducciones:
            break
        if not es_espanol(limpio(x)):
            intentos += 1
            agregar(x, traducir(limpio(x)) or "", limpio(x))
    return out


# Emoji alusivo a cada titular (el primero que coincida); si ninguno, el del tema.
EMOJIS = [
    (r"playa|mar\b|caribe|costa|isla", "🏖️"), (r"vuelo|aerol|aeropuerto|avi[óo]n", "✈️"), (r"hotel|hosped", "🏨"),
    (r"taco|comida|restaur|chef|gastron|platillo|cocina|receta", "🌮"), (r"caf[ée]\b", "☕"), (r"vino|cerveza|mezcal|tequila", "🍷"),
    (r"pel[íi]cula|cine|estreno|netflix|serie", "🎬"), (r"concierto|m[úu]sica|canci[óo]n|[áa]lbum|gira", "🎤"), (r"teatro|obra", "🎭"),
    (r"museo|arte|exposici", "🖼️"), (r"libro|feria del libro|novela", "📚"), (r"lluvia|tormenta|hurac[áa]n|cicl[óo]n", "🌧️"),
    (r"calor|temperatura|ola de calor", "🌡️"), (r"fr[íi]o|helada|nieve", "❄️"), (r"sismo|temblor|volc[áa]n", "🌋"),
    (r"inteligencia artificial|\bia\b|chatgpt|robot", "🤖"), (r"celular|iphone|android|app\b", "📱"), (r"videojuego|consola|gamer", "🎮"),
    (r"bitcoin|cripto|ethereum", "🪙"), (r"d[óo]lar|peso|bolsa|inflaci", "💵"), (r"casa|vivienda|renta|departamento", "🏠"),
    (r"moda|vestido|pasarela|outfit", "👗"), (r"maquillaje|belleza|piel|cabello", "💄"), (r"salud|vacuna|m[ée]dic|hospital", "🩺"),
    (r"ejercicio|deporte|f[úu]tbol|olimp", "⚽"), (r"ni[ñn]os|familia|escuela", "🎈"), (r"ovni|extraterrestre|alien", "🛸"),
    (r"espacio|nasa|luna|marte|cohete", "🚀"), (r"estafa|fraude|phishing|hacker", "🛡️"), (r"planeta|clima|ambiente|bosque|oc[ée]ano", "🌎"),
]
# Temas serios (estafas, política, salud, clima…): sin «¿cuál te gustó más?» ni «like si te sirvió».
CIERRES_SERIOS = [
    "Comparte este video para que más personas estén informadas. ¡Nos vemos mañana!",
    "Infórmate con fuentes confiables y comparte con quien le sirva. ¡Nos vemos mañana!",
]
CIERRE_CIBER = ("Nunca compartas contraseñas ni códigos que te lleguen por mensaje o llamada. Si te pasó, avisa de inmediato a tu banco "
                "y repórtalo a la CONDUSEF. Comparte para que nadie más caiga.")
CIERRES = [
    "¿Cuál te sorprendió más? Cuéntanos en los comentarios y síguenos para más.",
    "Dale like si te sirvió y síguenos: cada día un tema nuevo.",
    "Comparte este video con quien le encante el tema. ¡Nos vemos mañana!",
]


def emoji_de(titulo, defecto=""):
    for patron, emo in EMOJIS:
        if re.search(patron, titulo, re.I):
            return emo
    return defecto


# Cifra para la portada (diseño «dato grande»): porcentaje, dinero o cantidad con unidad; nunca un año suelto
# ni cifras de muertos o víctimas (en grande y en color se verían sensacionalistas).
_CIFRA = re.compile(r"(?<![\w.,])(?:(?:US)?\$\s?\d[\d,.]*(?:\s(?:mil millones|millones|mil|mdp|mdd))?"
                    r"|\d+(?:[.,]\d+)?\s?%"
                    r"|\d[\d,.]*\s(?:mil millones|millones|mil|toneladas|personas|casos|detenidos|"
                    r"empleos|grados|°C|km|kilómetros|hectáreas|dólares|pesos|años|días))", re.I)
_SUBE = re.compile(r"\b(sub[eií]\w*|aument\w*|alza|increment\w*|dispar\w*|crec\w*|r[eé]cord|eleva\w*)\b", re.I)
_BAJA = re.compile(r"\b(baj[aóo]\w*|ca[eíy]\w*|reduc\w*|descien\w*|disminu\w*|desplom\w*|retroce\w*|recort\w*)\b", re.I)


def dato_portada(items):
    """Primera cifra de los titulares → {dato, flecha (sube/baja/""), contexto, fuente}; None si ninguno trae cifra."""
    for it in items:
        m = _CIFRA.search(it.get("titulo", ""))
        if m:
            t = it["titulo"]
            flecha = "sube" if _SUBE.search(t) else "baja" if _BAJA.search(t) else ""
            return {"dato": m.group(0).strip(), "flecha": flecha, "contexto": t.strip().rstrip("."), "fuente": it.get("medio", "")}
    return None


MAX_TEXTO_CON_MAPA = 170  # caracteres de titular + detalle; con más, el mapa no cabe en la pantalla


def elegir_de(tema, noticiero, n, traducir=None, ahora=None):
    """Titulares del tema con sus filtros de config/shorts.json («requiere», «excluye» y la «variante» preferida)."""
    var = tema.get("variante") or {}
    return elegir_titulares(noticiero, tema["seccion"], n, ahora=ahora, ligero=tema.get("ligero", False), traducir=traducir,
                            requiere=tema.get("requiere"), preferir=var.get("patron"), excluye=tema.get("excluye"))


def tema_para(tema, items):
    """Si al menos 2 titulares son de la «variante» del tema (p. ej. ovnis dentro de teorías y verificaciones), el reel
    usa su gancho, nombre, icono y hashtags; si no, los generales. Así el gancho nunca promete lo que las notas no traen."""
    var = tema.get("variante") or {}
    if var.get("patron") and sum(1 for it in items if re.search(var["patron"], normal(it.get("titulo", "")))) >= 2:
        return {**tema, **{k: v for k, v in var.items() if k != "patron"}}
    return tema


def guion(tema, items, dia):
    """Escenas del short, en tono cercano para público general: portada con gancho, una por titular y cierre con llamada a la acción."""
    ic, n = tema.get("icono", ""), len(items)
    d = date.fromisoformat(str(dia)[:10])
    sub = tema.get("sub", "{n} cosas que pasaron hoy 👇").format(n=n)
    intro = tema.get("intro", "{gancho}. Aquí van {n} cosas que pasaron hoy. ¡Quédate hasta el final!").format(gancho=tema["gancho"], n=n)
    escenas = [{"tipo": "portada", "titulo": tema["gancho"], "tema": tema["nombre"], "icono": ic, "total": n, "sub": sub, "voz": para_voz(intro),
                **(dato_portada(items) or {})}]
    for i, it in enumerate(items):
        ultima = i == n - 1
        entrada = "Y para cerrar" if ultima and n > 1 else f"Número {ORDINALES[i].lower()}"
        escenas.append({"tipo": "nota", "numero": i + 1, "total": n, "titulo": it["titulo"], "medio": it["medio"], "tema": tema["nombre"],
                        "icono": ic, "emoji": emoji_de(it["titulo"], ic), "detalle": it.get("detalle", ""),
                        # Mapa solo si cabe con el texto de la tarjeta (arriba de la franja que tapa la interfaz).
                        "mapa": mapa_de(it["titulo"], it.get("seccion") or tema.get("seccion"), ancho=936, alto=330)
                        if len(it["titulo"]) + len(it.get("detalle") or "") <= MAX_TEXTO_CON_MAPA else None,
                        "voz": f"{entrada}: {voz_titular(it['titulo'].rstrip('.'), it.get('url') or it['medio'], it.get('seccion') or tema.get('seccion'))}. "
                               + (f"{para_voz(it['detalle'])}. " if it.get("detalle") else "") + f"Lo cuenta {medio_para_voz(it['medio'])}."})
    serio = not tema.get("ligero", False)
    if tema.get("seccion") == "ciberseguridad" and not tema.get("cierre"):
        # Si una nota ya trae las señales y qué hacer, el cierre es corto para no pasar de 60 s.
        cierre_ciber = "Ante la duda, no pagues ni compartas códigos. Comparte este video para que nadie más caiga." if any(it.get("orientacion") for it in items) else CIERRE_CIBER
        tema = {**tema, "cierre": cierre_ciber, "cierre_titulo": "Que no te estafen", "cta": ["🔒 No compartas códigos", "🏦 Avisa a tu banco", "🔁 Comparte"]}
    lista = CIERRES_SERIOS if serio else CIERRES
    cierre = tema.get("cierre") or lista[d.toordinal() % len(lista)]
    escenas.append({"tipo": "cierre", "titulo": tema.get("cierre_titulo", "Mantente informado" if serio else "¿Cuál te gustó más?"), "tema": tema["nombre"], "icono": ic, "total": n, "voz": para_voz(cierre),
                    **({"cta": tema["cta"]} if tema.get("cta") else {"cta": ["🔁 Comparte", "🔔 Síguenos"]} if serio else {})})
    titulo = f"{ic} {tema['gancho']} | {tema['nombre']} hoy #Shorts".strip()
    fuentes = "\n".join(f"• {it['titulo']} — {it['medio']} ({it['url']})" for it in items)
    if any(it.get("orientacion") for it in items):
        fuentes += ("\nLas señales y qué hacer son orientación general de prevención (CONDUSEF, Profeco, INCIBE), no la descripción del caso "
                    "de la nota: https://www.condusef.gob.mx/index.php/i?p=tipos-de-fraude")
    tags = " ".join(f"#{h}" for h in tema.get("hashtags", []))
    descripcion = (f"{ic} {tema['gancho']}: {n} titulares del {dia} con su fuente. Abre cada enlace para leer la nota completa en el medio.\n\n"
                   f"Fuentes:\n{fuentes}\n\n👉 Cada día un tema nuevo. Más en https://dominusosint.com\n"
                   "Voz sintética. Resumen informativo de titulares públicos; cada nota pertenece a su medio.\n\n"
                   f"{tags} #Shorts #DOMINUS")
    return {"fecha": str(dia)[:10], "tema": tema["seccion"], "titulo": titulo[:100], "escenas": escenas, "items": items,
            "descripcion": descripcion[:4900], "hashtags": tema.get("hashtags", [])}


def duracion_estimada(texto):
    return max(2.5, len(texto.split()) / 2.6 + 0.8)


def leer_noticiero(origen):
    if origen.startswith("https://"):
        with urllib.request.urlopen(urllib.request.Request(origen, headers={"User-Agent": "DOMINUS-OSINT/1.0"}), timeout=60) as r:
            return json.load(r)
    with open(origen, encoding="utf-8") as f:
        return json.load(f)


# Topes de tiempo: un ffmpeg o Chromium que se cuelga falla en minutos (y el workflow puede reintentar) en vez de
# consumir los 40 minutos del job (pasó el 01-dic-2026 después de grabar las 5 escenas).
TOPE_FFMPEG_S, TOPE_GRABAR_S = 300, 900


def acelerar_voz(voz_s, disponible_s, maximo=1.3):
    """Factor de velocidad para que `voz_s` segundos de voz quepan en `disponible_s`; None si no hace falta o si haría
    falta más de `maximo` (se oiría acelerado)."""
    if disponible_s <= 0 or voz_s <= disponible_s:
        return None
    f = voz_s / disponible_s * 1.01
    return round(f, 3) if f <= maximo else None


def armar_video(g, salida, paleta):
    """Voz por escena (Kokoro; si no hay, silencio), video por escena (plantilla.html + grabar.mjs), efectos y música."""
    sys.path.insert(0, os.path.join(RAIZ, "tools", "noticiero_video"))
    from render import voz, duracion, efectos, musica, ADELANTO_VOZ  # noqa: E402  (solo al generar el video)
    tmp = os.path.join(salida, "tmp"); os.makedirs(tmp, exist_ok=True)
    hay_voz = []
    for i, e in enumerate(g["escenas"]):
        wav = os.path.join(tmp, f"{i:02d}.voz.wav")
        hay_voz.append(voz(e["voz"], wav, os.environ.get("VOZ_MODELO", "")))
        e["dur"] = round((duracion(wav) + ADELANTO_VOZ + 0.6) if hay_voz[-1] else duracion_estimada(e["voz"]), 2)
    total = sum(e["dur"] for e in g["escenas"])
    tope = config().get("duracion_max_s", 58)
    # Si no cabe en el tope, primero se acelera la voz (hasta 1.3×, casi no se nota) en lugar de cortar el final de cada
    # frase: el 01-dic-2026 el recorte proporcional se comía «Lo cuenta …» de cada nota.
    if total > tope and all(hay_voz):
        relleno = sum(e["dur"] for e in g["escenas"]) - sum(duracion(os.path.join(tmp, f"{i:02d}.voz.wav")) for i in range(len(g["escenas"])))
        factor = acelerar_voz(sum(e["dur"] for e in g["escenas"]) - relleno, tope - relleno)
        if factor:
            for i, e in enumerate(g["escenas"]):
                wav = os.path.join(tmp, f"{i:02d}.voz.wav")
                rapido = wav + ".rapido.wav"
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav, "-filter:a", f"atempo={factor:.3f}", rapido],
                               check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
                os.replace(rapido, wav)
                e["dur"] = round(duracion(wav) + ADELANTO_VOZ + 0.6, 2)
            total = sum(e["dur"] for e in g["escenas"])
    if total > tope:  # YouTube Shorts: menos de 60 s (último recurso: recorte proporcional)
        k = tope / total
        for e in g["escenas"]:
            e["dur"] = round(e["dur"] * k, 2)
    datos = os.path.join(tmp, "escenas.json")
    with open(datos, "w", encoding="utf-8") as f:
        json.dump({"meta": {"paleta": paleta, "fecha": g["fecha"]}, "escenas": g["escenas"]}, f, ensure_ascii=False)
    subprocess.run(["node", os.path.join(AQUI, "grabar.mjs"), datos, tmp], check=True, timeout=TOPE_GRABAR_S)
    fx = efectos(tmp)
    # Audio por escena: efecto al entrar + voz con un breve adelanto, recortado a la duración de la escena.
    pistas = []
    for i, e in enumerate(g["escenas"]):
        wav, out = os.path.join(tmp, f"{i:02d}.voz.wav"), os.path.join(tmp, f"{i:02d}.audio.wav")
        efecto = fx.get("intro" if e["tipo"] == "portada" else "cierre" if e["tipo"] == "cierre" else "seccion")
        entradas, filtro = [], []
        if efecto:
            entradas += ["-i", efecto]; filtro.append(f"[{len(entradas) // 2 - 1}:a]volume=0.6[e]")
        if os.path.exists(wav):
            entradas += ["-i", wav]; filtro.append(f"[{len(entradas) // 2 - 1}:a]adelay={int(ADELANTO_VOZ * 1000)}|{int(ADELANTO_VOZ * 1000)}[v]")
        etiquetas = "".join(x for x in ("[e]" if efecto else "", "[v]" if os.path.exists(wav) else "") if x)
        n = etiquetas.count("[")
        if n:
            # Relleno con duración fija (apad=whole_dur) y tope de salida (-t): con «apad» infinito ffmpeg a veces no
            # terminaba la mezcla (01-dic-2026, escena de cierre de 12.1 s).
            mezcla = (";".join(filtro) + f";{etiquetas}amix=inputs={n}:normalize=0,apad=whole_dur={e['dur']},atrim=0:{e['dur']},"
                      "aresample=44100,aformat=channel_layouts=mono[a]")
            subprocess.run(["ffmpeg", "-y", "-v", "error", *entradas, "-filter_complex", mezcla, "-map", "[a]", "-t", str(e["dur"]), out],
                           check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
        else:
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", str(e["dur"]), out], check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
        pistas.append(out)
    lista_a, lista_v = os.path.join(tmp, "audio.txt"), os.path.join(tmp, "video.txt")
    with open(lista_a, "w") as f:
        f.writelines(f"file '{os.path.abspath(p)}'\n" for p in pistas)
    with open(lista_v, "w") as f:
        f.writelines(f"file '{os.path.abspath(os.path.join(tmp, f'{i + 1:02d}.video.mp4'))}'\n" for i in range(len(g["escenas"])))
    voz_total, video_total, fondo = os.path.join(tmp, "voz.wav"), os.path.join(tmp, "video.mp4"), os.path.join(tmp, "musica.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lista_a, "-c", "copy", voz_total], check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lista_v, "-c", "copy", video_total], check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
    total = sum(e["dur"] for e in g["escenas"])
    musica(total, fondo)
    destino = os.path.join(salida, "short.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", video_total, "-i", voz_total, "-i", fondo, "-filter_complex",
                    f"[2:a]volume=1.6,afade=t=out:st={max(total - 2, 0):.1f}:d=2[m];[1:a][m]amix=inputs=2:normalize=0[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", destino], check=True, timeout=TOPE_FFMPEG_S, stdin=subprocess.DEVNULL)
    shutil.copy(os.path.join(tmp, "miniatura.png"), os.path.join(salida, "miniatura.png")) if os.path.exists(os.path.join(tmp, "miniatura.png")) else None
    return destino


def items_precios_de_hoy(dia, n=3, ruta=None):
    """Escenas del reel de precios con economia/precios_mx.json (ruta o PRECIOS_MX) y la referencia de salario y canasta."""
    datos = PRECIOS.leer_json(ruta or os.environ.get("PRECIOS_MX", ""))
    return PRECIOS.items_precios(datos, PRECIOS.leer_json(PRECIOS.REFERENCIA), dia, n)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("salida")
    a.add_argument("--noticiero", default=NOTICIERO)
    a.add_argument("--tema")
    a.add_argument("--fecha", default=datetime.now(timezone.utc).date().isoformat())
    a.add_argument("--sin-video", action="store_true")
    a.add_argument("--especial", help="Edición especial: tema e items verificados en config/especiales/*.json")
    a.add_argument("--turno", type=int, default=0, help="0 = tema del día, 1 = segundo tema de noticias, 2 = brotes si hay alerta nueva")
    args = a.parse_args()
    os.makedirs(args.salida, exist_ok=True)
    cfg = config()
    hoy_esp = os.path.join(RAIZ, "config", "especiales", f"{str(args.fecha)[:10]}-short.json")
    if not args.especial and not args.tema and args.turno == 0 and os.path.exists(hoy_esp):
        args.especial = hoy_esp  # reel especial preparado para hoy: tiene prioridad sobre el tema que toca
    if args.especial:
        with open(args.especial, encoding="utf-8") as f:
            esp = json.load(f)
        g = guion(esp["tema"], esp["items"], args.fecha)
        paleta = paleta_del_dia(args.fecha, desfase=5)
        g["paleta"] = paleta["nombre"]
        if not args.sin_video:
            armar_video(g, args.salida, paleta)
        with open(os.path.join(args.salida, "guion.json"), "w", encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        with open(os.path.join(args.salida, "descripcion.txt"), "w", encoding="utf-8") as f:
            f.write(g["descripcion"])
        print(f"Short especial «{g['titulo']}»")
        return
    if not args.tema and args.turno >= cfg.get("reels_por_dia", 1):
        print(f"Turno {args.turno}: config «reels_por_dia» = {cfg.get('reels_por_dia', 1)}, no se genera.")
        return
    if args.tema:
        tema = TEMA_BROTES if args.tema == "brotes" else PRECIOS.TEMA_PRECIOS if args.tema == "precios" else tema_del_dia(cfg["temas"], args.fecha, args.tema)
    else:
        tema = tema_del_turno(cfg["temas"], args.fecha, min(args.turno, 1))
    salud = leer_salud()
    brotes = items_brotes(salud, cfg.get("titulares", 3)) if salud else []
    if not args.tema and args.turno >= 2:
        if not any(b["alerta"] for b in brotes):
            print("Sin alerta nueva de brotes: hoy no hay tercer reel.")
            return
        tema = TEMA_BROTES  # algo nuevo y grave: reel extra, sin quitarle el lugar a las noticias
    noticiero = leer_noticiero(args.noticiero)
    dia = date.fromisoformat(str(args.fecha)[:10])
    precios = items_precios_de_hoy(dia, cfg.get("titulares", 3))
    if not args.tema and args.turno == 0 and dia.weekday() == cfg.get("precios_dia_semana", -1) and len(precios) >= 2:
        tema = PRECIOS.TEMA_PRECIOS  # una vez por semana: lo que está subiendo de precio, con datos oficiales
    traducir = traductor_ia(os.environ.get("IA_LOCAL_URL", "").strip() or None)
    if tema is PRECIOS.TEMA_PRECIOS and len(precios) < 2:
        raise SystemExit("Sin datos de precios suficientes (PRECIOS_MX y config/precios_referencia.json).")
    items = brotes if tema is TEMA_BROTES else precios if tema is PRECIOS.TEMA_PRECIOS else elegir_de(tema, noticiero, cfg.get("titulares", 3), traducir)
    reel_brotes = cfg.get("reels_por_dia", 1) >= 3 and any(b["alerta"] for b in brotes)  # hoy ya hay reel propio de brotes
    if tema["seccion"] == "salud" and tema is not TEMA_BROTES and not reel_brotes and len(items) < cfg.get("titulares", 3):
        items += brotes[:cfg.get("titulares", 3) - len(items)]  # día de Salud con pocas notas: se completa con la vigilancia
    if tema is TEMA_BROTES and args.turno >= 2 and len(items) < 2:
        print("Un solo brote en la mira: no alcanza para el reel extra.")
        return
    if len(items) < 2:  # tema sin notas en español: el siguiente de la lista que no sea el del otro turno
        otros = {tema_del_turno(cfg["temas"], args.fecha, k)["seccion"] for k in (0, 1)}
        i = cfg["temas"].index(tema) if tema in cfg["temas"] else 0
        for t in cfg["temas"][i + 1:] + cfg["temas"][:i]:
            if t["seccion"] in otros:
                continue
            items = elegir_de(t, noticiero, cfg.get("titulares", 3), traducir)
            if len(items) >= 2:
                tema = t
                break
    if len(items) < 2:
        raise SystemExit("No hay titulares suficientes para un short hoy.")
    if tema is not TEMA_BROTES and tema is not PRECIOS.TEMA_PRECIOS:
        items = contextualizador(os.environ.get("IA_LOCAL_URL", "").strip() or None)(items)
    items = con_consejos(items, tema["seccion"])
    tema = tema_para(tema, items)
    g = guion(tema, items, args.fecha)
    tope = cfg.get("duracion_max_s", 58) * 1.25  # la voz se acelera hasta 1.3×; si aún no cabe, se quita el contexto de las últimas notas
    for it in reversed(items):
        if sum(duracion_estimada(e["voz"]) for e in g["escenas"]) <= tope:
            break
        if it.get("detalle") and not it.get("orientacion"):
            it.pop("detalle")
            g = guion(tema, items, args.fecha)
    paleta = paleta_del_dia(args.fecha, desfase=3 + 2 * args.turno)  # distinta de Brújula Diaria y de los otros reels del día
    g["paleta"] = paleta["nombre"]
    if not args.sin_video:
        armar_video(g, args.salida, paleta)
    with open(os.path.join(args.salida, "guion.json"), "w", encoding="utf-8") as f:
        json.dump(g, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.salida, "descripcion.txt"), "w", encoding="utf-8") as f:
        f.write(g["descripcion"])
    print(f"Short «{g['titulo']}» · paleta {paleta['nombre']} · {len(items)} titulares")


if __name__ == "__main__":
    main()
