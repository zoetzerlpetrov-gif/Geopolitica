"""Vigilancia de brotes para Brújula Diaria y los shorts: qué virus, bacterias o enfermedades conviene tener en la mira hoy.

Lee los dos archivos de tools/salud/salud.py (vivos/salud_oficial.geojson: OMS, CDC y ECDC; vivos/salud_noticias.geojson:
señales en noticias de GDELT) y elige los focos más relevantes:
  1. graves (ébola, Marburgo, enfermedad de causa no determinada, superbacterias…) o incidentes de laboratorio;
  2. nuevos: el foco apareció en las últimas `horas` (aunque tenga pocas notas: un brote que apenas empieza);
  3. con más notas o con aviso oficial de nivel alto.
Solo usa enfermedad, lugar, fechas, número de notas y la fuente (nunca el texto de los artículos).
"""
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone

GRAVES = {"grave", "laboratorio"}
RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _paises():
    try:
        g = json.load(open(os.path.join(RAIZ, "config", "gazetteer.json"), encoding="utf-8"))["paises"]
        return {k: v.get("es") or v.get("en") or k for k, v in g.items()}
    except (OSError, ValueError, KeyError):
        return {}


PAISES = _paises()


def _paises_es():
    """Nombre del país (en inglés o español, sin acentos) → nombre en español."""
    try:
        g = json.load(open(os.path.join(RAIZ, "config", "gazetteer.json"), encoding="utf-8"))["paises"]
    except (OSError, ValueError, KeyError):
        return {}
    out = {}
    for v in g.values():
        for n in (v.get("en"), v.get("es")):
            if n and v.get("es"):
                out["".join(c for c in unicodedata.normalize("NFD", n.lower()) if unicodedata.category(c) != "Mn")] = v["es"]
    # Nombres cortos que usa GDELT y no vienen en el gazetteer.
    out.update({"united states": "Estados Unidos", "usa": "Estados Unidos", "united kingdom": "Reino Unido", "uk": "Reino Unido",
                "russia": "Rusia", "south korea": "Corea del Sur", "north korea": "Corea del Norte"})
    return out


PAISES_ES = _paises_es()


def _base(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn").strip()


def lugar_corto(lugar, iso3=""):
    """«Kano, Kano, Nigeria» → «Kano, Nigeria»; el país en español cuando se conoce (sin repetir)."""
    partes = [x.strip() for x in str(lugar or "").split(",") if x.strip()]
    pais = PAISES.get(iso3 or "", "")
    primero = partes[0] if partes else ""
    if pais and primero and _base(primero) != _base(pais) and _base(pais) not in _base(primero):
        return f"{primero}, {pais}"
    return pais or primero


# Qué hace cada enfermedad, en una frase propia y sencilla (para la voz del video y los shorts). Sin cifras: los casos
# salen del titular de la nota.
DESCRIPCION = {
    "ebola": "Virus que causa fiebre alta y sangrados; se contagia por contacto con sangre o fluidos de una persona enferma",
    "marburgo": "Virus parecido al ébola: fiebre, vómito y sangrados; se contagia por fluidos de personas enfermas",
    "lassa": "Fiebre por un virus que transmiten ratas; puede causar sangrados y sordera",
    "ccfh": "Fiebre con sangrados que transmiten garrapatas y el contacto con sangre de ganado",
    "nipah": "Virus de murciélagos que causa fiebre e inflamación del cerebro; puede pasar entre personas",
    "peste": "Infección por una bacteria que transmiten pulgas de roedores; se cura con antibióticos si se trata a tiempo",
    "antrax": "Bacteria del ganado que infecta la piel, los pulmones o el intestino; no se contagia entre personas",
    "mpox": "Virus que causa fiebre y ronchas con ampollas; se contagia por contacto cercano piel con piel",
    "viruela": "Enfermedad erradicada en 1980; cualquier caso sería una emergencia mundial",
    "hemorragica": "Fiebre por virus que puede causar sangrados; varios los transmiten roedores",
    "hantavirus": "Virus que transmiten los roedores silvestres; se contagia al respirar polvo con su orina o excremento",
    "rift": "Virus que pasa del ganado y los mosquitos a las personas; causa fiebre y a veces daño en ojos o hígado",
    "superbacteria": "Bacterias u hongos que ya no responden a los antibióticos comunes; se contagian sobre todo en hospitales",
    "estreptococo": "Bacteria que causa anginas y escarlatina; en casos raros infecta la piel y el músculo y avanza muy rápido",
    "polio": "Virus que puede paralizar, sobre todo a niñas y niños; se previene con vacuna",
    "mers": "Coronavirus que causa neumonía; pasa de camellos a personas",
    "aviar": "Gripe de las aves que a veces contagia a personas que tienen contacto con aves o ganado enfermos",
    "porcina": "Gripe de los cerdos que a veces contagia a personas en granjas o ferias",
    "covid": "Virus respiratorio: fiebre, tos y cansancio; grave sobre todo en personas mayores",
    "gripe": "Virus respiratorio: fiebre, tos y dolor de cuerpo; la vacuna anual reduce los casos graves",
    "neumonia": "Infección de los pulmones que causa tos, fiebre y falta de aire",
    "vsr": "Virus respiratorio que en bebés y personas mayores puede causar bronquiolitis o neumonía",
    "metapneumovirus": "Virus respiratorio parecido al resfriado; en bebés y personas mayores puede complicarse",
    "micoplasma": "Bacteria que causa una neumonía leve pero persistente, común en niñas, niños y jóvenes",
    "tosferina": "Bacteria que causa tos muy fuerte por semanas; peligrosa en bebés; se previene con vacuna",
    "tuberculosis": "Bacteria que daña sobre todo los pulmones; se contagia por el aire y se cura con meses de tratamiento",
    "sarampion": "Virus muy contagioso: fiebre y ronchas rojas; puede complicarse en niñas y niños; se previene con vacuna",
    "difteria": "Bacteria que inflama la garganta y puede bloquear la respiración; se previene con vacuna",
    "meningitis": "Inflamación de las membranas del cerebro: fiebre, dolor de cabeza y cuello rígido; es una urgencia",
    "paperas": "Virus que inflama las glándulas de la cara; se previene con vacuna",
    "varicela": "Virus que causa ronchas con comezón y fiebre; se previene con vacuna",
    "colera": "Bacteria del agua contaminada que causa diarrea muy fuerte y deshidratación",
    "gastro": "Infección del estómago por alimentos o agua contaminados: diarrea, vómito y riesgo de deshidratación",
    "dengue": "Virus que transmite el mosquito Aedes: fiebre alta y dolor de cuerpo; puede complicarse con sangrados",
    "chikungunya": "Virus que transmite el mosquito Aedes: fiebre y dolor fuerte de articulaciones",
    "zika": "Virus que transmite el mosquito Aedes; en el embarazo puede afectar al bebé",
    "oropouche": "Virus que transmiten jejenes y mosquitos: fiebre, dolor de cabeza y de cuerpo",
    "malaria": "Parásito que transmite el mosquito Anopheles: fiebre con escalofríos; se trata con medicamentos",
    "fiebre_amarilla": "Virus que transmiten mosquitos: fiebre y a veces daño al hígado; se previene con vacuna",
    "nilo": "Virus que transmiten mosquitos; la mayoría no tiene síntomas, pero puede inflamar el cerebro",
    "encefalitis": "Inflamación del cerebro por virus que transmiten mosquitos o garrapatas",
    "chagas": "Parásito que transmite la chinche besucona; con los años puede dañar el corazón",
    "leishmaniasis": "Parásito que transmite un mosquito pequeño; causa llagas en la piel o daño en órganos",
    "rabia": "Virus que transmite la mordida de animales; mortal sin vacuna después de la mordida",
    "legionella": "Bacteria de agua estancada en torres de enfriamiento o regaderas; causa neumonía",
    "rickettsia": "Bacteria que transmiten garrapatas: fiebre y ronchas; se trata con antibióticos",
    "hepatitis": "Inflamación del hígado, casi siempre por un virus",
    "leptospirosis": "Bacteria de la orina de ratas en agua de inundaciones: fiebre y dolor muscular",
    "fiebre_q": "Bacteria del ganado que causa fiebre y a veces neumonía",
    "sifilis": "Infección de transmisión sexual que se cura con antibióticos; en el embarazo puede afectar al bebé",
    "indeterminada": "Todavía no se sabe la causa: las autoridades investigan",
    "laboratorio": "Incidente de seguridad en un laboratorio que trabaja con microbios",
    "otra_infeccion": "Infección por un virus, bacteria u hongo; las autoridades revisan su origen",
}

_UNIDAD = {"casos": "casos", "cases": "casos", "contagios": "contagios", "infections": "contagios", "infectados": "contagios",
           "muertes": "muertes", "muertos": "muertes", "deaths": "muertes", "dead": "muertes", "fallecidos": "muertes",
           "hospitalizados": "hospitalizados", "hospitalized": "hospitalizados"}
_CIFRA = re.compile(r"(m[aá]s de |more than |over |supera (?:los )?|surpass\w* )?(\d[\d.,]*)(\s+mil|\s+thousand)?\s+(?:[^\W\d]+\s+){0,2}?"
                    r"(casos|cases|contagios|infections|infectados|muertes|muertos|deaths|dead|fallecidos|hospitalizados|hospitalized)\b", re.I)


# «cases climb to 1,204», «casos llegan a 300», «death toll rises to 45»
_CIFRA_DESPUES = re.compile(r"\b(casos|cases|contagios|infections|muertes|deaths|death toll|muertos|hospitalizados|hospitalized)\s+"
                            r"(?:\w+\s+){0,2}?(?:to|a|hasta|reach(?:es)?|hit|top)\s+(\d[\d.,]*)(\s+mil|\s+thousand)?", re.I)


def cifras(titulo):
    """«WHO Reports 5900 Ebola Deaths…» → «5,900 muertes»; «supera brote de ébola los 12 mil casos» → «más de 12 mil casos».
    Solo lo que dice el titular (casos, contagios, muertes u hospitalizados); nunca el número de notas."""
    out, vistas = [], set()
    for m in _CIFRA.finditer(titulo or ""):
        unidad = _UNIDAD[m.group(4).lower()]
        if unidad in vistas:
            continue
        num = m.group(2).rstrip(".,")
        if num.isdigit() and len(num) >= 4:
            num = f"{int(num):,}"
        mil = " mil" if m.group(3) else ""
        out.append(f"{'más de ' if m.group(1) else ''}{num}{mil} {unidad}")
        vistas.add(unidad)
    for m in _CIFRA_DESPUES.finditer(titulo or ""):
        unidad = _UNIDAD.get(m.group(1).lower(), "muertes")
        if unidad in vistas:
            continue
        num = m.group(2).rstrip(".,")
        if num.isdigit() and len(num) >= 4:
            num = f"{int(num):,}"
        out.insert(0, f"{num}{' mil' if m.group(3) else ''} {unidad}")
        vistas.add(unidad)
    return ", ".join(out[:2])


SIN_CRITERIO = object()


def clasificar(titulo):
    """(id, nombre, grupo) con las reglas actuales de tools/salud/salud.py; None si ya no es un brote; SIN_CRITERIO si
    no se puede importar. Los datos guardan 14 días de notas con la clasificación de su día (26-dic-2026: el reel seguía
    diciendo «Fiebre hemorrágica (otra)» un día después de separar el hantavirus)."""
    try:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import salud as S  # noqa: E402
        return S.tipo_de_titulo(titulo)
    except Exception:  # noqa: BLE001
        return SIN_CRITERIO


def es_brote(titulo):
    """Mismo criterio que tools/salud/salud.py (si no se puede importar, se acepta)."""
    return clasificar(titulo) is not None


def pais_de(x):
    """País del foco para no repetir un mismo brote: ISO3 si lo hay; si no, la última parte del lugar
    («Neuquen, Neuquén, Argentina» → «argentina»)."""
    if x.get("pais_iso3"):
        return x["pais_iso3"]
    partes = [p.strip() for p in str(x.get("lugar_completo") or x.get("lugar") or "").split(",") if p.strip()]
    return _base(partes[-1]) if partes else ""


def lugar_publico(lugar, iso3="", precision="", titulo=""):
    """Lugar para decirlo en público sin inventar: si la nota solo nombra una ciudad o región y no el país, se dice el
    nombre tal cual (una «Santa Bárbara» puede ser de EUA, Honduras, Chile o México); con el país en el titular, ambos."""
    if precision == "país" or not lugar:
        corto = lugar_corto(lugar, iso3)
        return PAISES_ES.get(_base(corto), corto) if corto else corto
    pais = PAISES.get(iso3 or "", "")
    if pais and _base(pais.split(" (")[0]) in _base(titulo):
        return lugar_corto(lugar, iso3)
    return str(lugar).split(",")[0].strip()


def _fecha(t):
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None


def _lista(v):
    if isinstance(v, list):
        return v
    try:
        return json.loads(v) if isinstance(v, str) and v.startswith("[") else []
    except ValueError:
        return []


def focos(oficial, noticias, ahora=None, horas=72, n=5):
    """Lista ordenada de dicts {enfermedad, lugar, grupo, grave, nuevo, notas, fuente, url, fecha, oficial}."""
    ahora = ahora or datetime.now(timezone.utc)
    limite = ahora - timedelta(hours=horas)
    out = []
    # Cada foco agrupa varias notas: el lugar y las cifras se toman de la nota que se enlaza (la misma que se cita).
    por_url = {(n.get("properties") or {}).get("url"): n.get("properties") or {} for n in (noticias or {}).get("notas", [])}
    for f in (noticias or {}).get("features", []):
        p = f.get("properties") or {}
        fin, ini = _fecha(p.get("date")), _fecha(p.get("desde") or p.get("date"))
        if not fin or fin < limite or not p.get("enfermedad"):
            continue
        enlaces = _lista(p.get("enlaces"))
        url = p.get("url") or (enlaces[0].get("url") if enlaces else "")
        nota = por_url.get(url) or p
        titulo = nota.get("title") or p.get("title") or ""
        tipo = clasificar(titulo) if titulo else SIN_CRITERIO
        if tipo is None:  # reglas actuales (los datos pueden ser de una versión anterior)
            continue
        enfermedad, grupo, kind = (tipo[1], tipo[2], tipo[0]) if tipo is not SIN_CRITERIO else (p["enfermedad"], p.get("grupo") or "otra", p.get("kind") or "")
        out.append({"enfermedad": enfermedad, "lugar": lugar_publico(nota.get("state"), nota.get("pais_iso3"), nota.get("precision"), titulo),
                    "lugar_completo": nota.get("state") or "",
                    "pais_iso3": nota.get("pais_iso3") or p.get("pais_iso3") or "", "grupo": grupo,
                    "grave": (grupo in GRAVES) or bool(p.get("severe")), "nuevo": bool(ini and ini >= limite), "notas": int(p.get("notas") or 1),
                    "fuente": nota.get("source") or p.get("source") or "", "url": url, "fecha": fin, "oficial": False,
                    "nivel": 0, "kind": kind, "cifras": cifras(titulo), "inicio": ini or fin})
    for f in (oficial or {}).get("features", []):
        p = f.get("properties") or {}
        fecha = _fecha(p.get("date"))
        if not fecha or fecha < limite or not p.get("enfermedad"):
            continue
        out.append({"enfermedad": p["enfermedad"], "lugar": lugar_corto(p.get("lugar"), p.get("pais_iso3")), "pais_iso3": p.get("pais_iso3") or "", "grupo": p.get("grupo") or "otra",
                    "grave": p.get("grupo") in GRAVES or (p.get("nivel") or 0) >= 3, "nuevo": True, "notas": 1,
                    "fuente": (p.get("fuente") or "").split(" · ")[0], "url": p.get("url") or "", "fecha": fecha, "oficial": True, "nivel": p.get("nivel") or 0,
                    "kind": p.get("enf_id") or "", "cifras": cifras(p.get("title") or ""), "inicio": fecha})
    # Una sola entrada por enfermedad y país (gana la oficial, luego la de más notas). Sin ISO3, el país sale del lugar:
    # el mismo caso de hantavirus salía como «Neuquén» y «Los Andes» (26-dic-2026).
    vistos, unicos = {}, []
    for x in sorted(out, key=lambda x: (not x["oficial"], -x["notas"])):
        k = (x["enfermedad"], pais_de(x) or x["lugar"])
        if k not in vistos:
            vistos[k] = x
            unicos.append(x)
            continue
        # El mismo brote con lugares distintos del mismo país (los geocodificadores no coinciden): se suman las notas y
        # se dice solo el país, que sí es seguro.
        y = vistos[k]
        if not y["oficial"] and not x["oficial"]:
            y["notas"] += x["notas"]
            y["nuevo"] = y["nuevo"] or x["nuevo"]
            if x["lugar"] != y["lugar"]:
                partes = [q.strip() for q in str(y.get("lugar_completo") or "").split(",") if q.strip()]
                ultimo = partes[-1] if partes else y["lugar"]
                y["lugar"] = PAISES.get(y.get("pais_iso3") or "", "") or PAISES_ES.get(_base(ultimo), ultimo)
    # Primero los dos focos graves que más se mencionan (brotes en curso); luego los nuevos, aunque apenas empiecen.
    en_curso = sorted((x for x in unicos if x["grave"] and not x["nuevo"]), key=lambda x: (-(x["nivel"] or 0), -x["notas"]))[:2]
    nuevos = sorted((x for x in unicos if x["nuevo"]), key=lambda x: (eco(x, unicos), not x["grave"], -(x["nivel"] or 0), -x["notas"], -x["fecha"].timestamp()))
    resto = sorted((x for x in unicos if x not in en_curso and x not in nuevos), key=lambda x: -x["notas"])
    return (en_curso + nuevos + resto)[:n]


# Lo que justifica un short de alerta aunque no sea el día de Salud: algo desconocido, un incidente de laboratorio,
# una superbacteria o un aviso oficial de nivel alto que apareció en los últimos días.
ALERTA = {"indeterminada", "laboratorio", "superbacteria", "ebola", "marburgo", "nipah", "viruela", "hemorragica", "hantavirus"}


def eco(x, lista):
    """Un foco nuevo y pequeño de una enfermedad que ya tiene un brote grande en otro país suele ser una mención
    (restricciones de viaje, ayuda, vacunas), no un contagio local: no dispara la alerta, aunque sigue en la lista."""
    return any(y is not x and y["enfermedad"] == x["enfermedad"] and not y["nuevo"] and y["notas"] >= 5 * max(1, x["notas"]) for y in lista)


def alerta(lista):
    """Focos nuevos que ameritan un short de «Vigilancia de brotes» hoy."""
    return [x for x in lista if x["nuevo"] and not eco(x, lista) and (x.get("kind") in ALERTA or (x["oficial"] and (x.get("nivel") or 0) >= 3))]


def frase(x):
    """Para el público: «Ébola en Congo: más de 12 mil casos», «Mpox en San Diego: casos recientes» o
    «Chikungunya en Honduras: aviso de viaje de CDC». Nunca el número de notas o fuentes."""
    lugar = f" en {x['lugar']}" if x.get("lugar") else ""
    if x.get("cifras"):
        detalle = x["cifras"]
    elif x["oficial"]:
        detalle = f"aviso de {x['fuente']}" if x.get("fuente") else "aviso oficial"
    else:
        detalle = "primeros reportes" if x["nuevo"] else "brote en curso"
    return f"{x['enfermedad']}{lugar}: {detalle}"


def descripcion(x):
    return DESCRIPCION.get(x.get("kind") or "", "")


def voz(lista):
    """Texto para la voz del noticiero: enfermedad, lugar, cifras del titular y qué hace la enfermedad."""
    if not lista:
        return ""
    partes = " ".join(frase(x) + "." + (f" {descripcion(x)}." if descripcion(x) else "") for x in lista)
    return ("Vigilancia de brotes en el mundo, para tenerlos en la mira. " + partes + " "
            "Son señales de noticias y avisos oficiales; para decisiones de salud, consulta a la autoridad sanitaria de tu país.")
