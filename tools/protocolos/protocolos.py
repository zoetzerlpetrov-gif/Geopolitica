#!/usr/bin/env python3
"""Protocolos, alertas y niveles oficiales activados en el mundo → vivos/protocolos.geojson.

Dos partes:
1. Registro curado (config/protocolos.json): iniciativas y llamados oficiales de preparación (p. ej. FORTRESS America,
   Estrategia de la Unión de Preparación de la UE). Cada uno con su fuente y un resumen propio.
2. Niveles oficiales que se actualizan solos (dominio público o licencia abierta; solo título, nivel, fecha y enlace):
   - Avisos de viaje del Departamento de Estado de EUA (RSS; niveles 3 y 4).
   - Avisos de viaje de Canadá (JSON de travel.gc.ca, Licencia de Gobierno Abierto de Canadá; «evitar viajes no
     esenciales» y «evitar todo viaje»).
   - Avisos de viaje del Reino Unido (FCDO, API de contenido de GOV.UK, Open Government Licence): solo si piden evitar
     todo viaje (o todo salvo lo esencial) a TODO el país. Se consulta cada país solo cuando GOV.UK dice que cambió.
   - Desastres en alerta roja de GDACS (ONU y Comisión Europea), del archivo que ya genera la capa de desastres.
«Cisne negro» (aviso fijo del mapa): casos excepcionales del registro, MI5 crítico, NTAS inminente, «no viajar a todo
el país» (EUA nivel 4, Canadá «evitar todo viaje» o Reino Unido «evitar todo viaje a todo el país») y alerta roja de
GDACS mientras dure el evento.
   - Nivel nacional de amenaza terrorista del Reino Unido (RSS del MI5).
   - Boletines del National Terrorism Advisory System de EUA (DHS), solo si hay uno activo.
Un aviso de viaje por país junta los de EUA y Canadá. Cada fuente falla por separado: si una no responde, se conserva
lo que tenía en la corrida anterior. Se consulta cada 3 horas como máximo.
"""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "salud"))
import salud as S  # noqa: E402  (Paises: centro de cada país del gazetteer)

ROOT = S.ROOT
OUT = os.path.join(ROOT, "vivos", "protocolos.geojson")
UA = S.UA
EUA_RSS = "https://travel.state.gov/_res/rss/TAsTWs.xml"
CANADA = "https://data.international.gc.ca/travel-voyage/index-alpha-eng.json"
MI5 = "https://www.mi5.gov.uk/UKThreatLevel/UKThreatLevel.xml"
NTAS = "https://www.dhs.gov/ntas/1.1/feed.xml"
FCDO = "https://www.gov.uk/api/content/foreign-travel-advice"
FCDO_CACHE = os.path.join(ROOT, "vivos", "protocolos_fcdo.json")
FCDO_MAX = 80          # países consultados por corrida (los que cambiaron primero); el resto, en las siguientes
GDACS = os.path.join(ROOT, "vivos", "gdacs_mundo.geojson")
NIVEL_UK = {"avoid_all_travel_to_whole_country": 4, "avoid_all_but_essential_travel_to_whole_country": 3}
TEXTO_UK = {4: "Reino Unido: evitar todo viaje a todo el país", 3: "Reino Unido: evitar todo salvo lo esencial en todo el país"}
HORAS_MIN = 3

NIVEL_EUA = {3: "Nivel 3: reconsiderar el viaje", 4: "Nivel 4: no viajar"}
NIVEL_CANADA = {2: "Evitar viajes no esenciales", 3: "Evitar todo viaje"}
# Nivel de amenaza del Reino Unido → nivel común de la capa (1 bajo … 4 crítico).
NIVEL_MI5 = {"LOW": 1, "MODERATE": 2, "SUBSTANTIAL": 3, "SEVERE": 3, "CRITICAL": 4}
ES_MI5 = {"LOW": "bajo", "MODERATE": "moderado", "SUBSTANTIAL": "sustancial", "SEVERE": "severo", "CRITICAL": "crítico"}


def get(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def punto(lon, lat, props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 3), round(lat, 3)]}, "properties": props}


def registro(cfg, nom):
    """Entradas curadas → un punto en la sede del organismo, con la lista de países afectados."""
    out = []
    for r in cfg.get("registro", []):
        nombres = [nom.de(i)[0] for i in r.get("paises", []) if i in nom.datos]
        out.append(punto(r["lon"], r["lat"], {
            "id": f"reg:{r['id']}", "tipo": "registro", "titulo": r["nombre"], "organismo": r["organismo"], "nivel": r.get("nivel", 2),
            "ambitos": ", ".join(cfg["ambitos"].get(a, a) for a in r.get("ambitos", [])), "estado": r.get("estado", ""),
            "fecha": r.get("fecha", ""), "paises": ", ".join(nombres) if len(nombres) <= 6 else f"{len(nombres)} países", "iso3": (r.get("paises") or [""])[0],
            "resumen": r.get("resumen", ""), "url": r.get("url", ""), "fuente": r.get("fuente", ""),
            # Aviso fijo en el mapa (js/alerta_cisne.js): solo casos excepcionales, desde «fecha» hasta «desactivado».
            "cisne_negro": bool(r.get("cisne_negro")), "desactivado": r.get("desactivado") or "", "emisor": r.get("emisor", ""),
            "afectacion": r.get("afectacion", ""), **({"grupo": r["grupo"]} if r.get("grupo") else {})}))
    return out


def avisos_eua(xml_bytes):
    """RSS del Departamento de Estado → {iso3: (nivel 3|4, título, enlace, fecha)}. El ISO3 viene en el enlace
    (…/destination.irn.html)."""
    out = {}
    for it in ET.fromstring(xml_bytes).iter("item"):
        titulo, enlace = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
        m, d = re.search(r"Level (\d)", titulo), re.search(r"destination\.([a-z]{3})\.html", enlace)
        if not m or not d or int(m.group(1)) < 3:
            continue
        out[d.group(1).upper()] = (int(m.group(1)), titulo, enlace, S.fecha_rss(it.findtext("pubDate") or "") or "")
    return out


def avisos_canada(datos, iso2a3):
    """JSON de travel.gc.ca → {iso3: (estado 2|3, texto, enlace, fecha)}."""
    out = {}
    for iso2, p in (datos.get("data") or {}).items():
        estado = int(p.get("advisory-state") or 0)
        iso3 = iso2a3.get(iso2.upper())
        if estado < 2 or not iso3:
            continue
        eng = p.get("eng") or {}
        out[iso3] = (estado, eng.get("advisory-text") or NIVEL_CANADA[estado], f"https://travel.gc.ca/destinations/{eng.get('url-slug', '')}",
                     (p.get("date-published") or {}).get("date", "").replace(" ", "T")[:16] + "Z" if (p.get("date-published") or {}).get("date") else "")
    return out


def avisos_reino_unido(indice, cache, leer, nom, maximo=FCDO_MAX, pausa=0.5):
    """Índice de GOV.UK + caché {slug: {actualizado, alertas, iso3}} → {iso3: (nivel 3|4, texto, enlace, fecha)}.
    Solo se pide la ficha de los países cuya fecha cambió (máximo `maximo` por corrida)."""
    import time
    hijos = (indice.get("links") or {}).get("children") or []
    pendientes = [h for h in hijos if (cache.get(h["details"]["country"]["slug"]) or {}).get("actualizado") != h.get("public_updated_at")]
    for h in pendientes[:maximo]:
        slug = h["details"]["country"]["slug"]
        try:
            d = json.loads(leer(h["api_url"]))
        except Exception:  # noqa: BLE001  ese país se reintenta en la siguiente corrida
            continue
        lugar = nom.ubicar(h["details"]["country"]["name"])
        cache[slug] = {"actualizado": h.get("public_updated_at"), "alertas": (d.get("details") or {}).get("alert_status") or [],
                       "iso3": lugar[4] if lugar else "", "url": h.get("web_url", ""), "nombre": h["details"]["country"]["name"]}
        time.sleep(pausa)
    out = {}
    for slug, c in cache.items():
        nivel = max((NIVEL_UK.get(a, 0) for a in c.get("alertas", [])), default=0)
        if nivel and c.get("iso3"):
            out[c["iso3"]] = (nivel, TEXTO_UK[nivel], c.get("url", ""), str(c.get("actualizado", ""))[:16].replace("+", "") + "Z")
    return out


def viajes(eua, can, nom, uk=None):
    """Un punto por país con los avisos de EUA, Canadá y Reino Unido juntos; nivel = el más alto (EUA 4, Canadá «evitar
    todo» o Reino Unido «evitar todo viaje a todo el país» = 4). Nivel 4 de cualquiera = cisne negro (no viajar a todo
    el país)."""
    uk = uk or {}
    out = []
    for iso3 in sorted(set(eua) | set(can) | set(uk)):
        if iso3 not in nom.datos:
            continue
        nombre, lat, lon, _, _ = nom.de(iso3)
        e, c, u = eua.get(iso3), can.get(iso3), uk.get(iso3)
        nivel = max(e[0] if e else 0, (c[0] + 1) if c else 0, u[0] if u else 0)
        detalle = ([f"EUA: {NIVEL_EUA[e[0]]}"] if e else []) + ([f"Canadá: {NIVEL_CANADA[c[0]]}"] if c else []) + ([u[1]] if u else [])
        emisores = [x for x, y in (("EUA", e and e[0] == 4), ("Canadá", c and c[0] == 3), ("Reino Unido", u and u[0] == 4)) if y]
        out.append(punto(lon, lat, {
            "id": f"viaje:{iso3}", "tipo": "viaje", "titulo": f"Aviso de viaje: {nombre}",
            "organismo": " y ".join(x for x, y in (("Departamento de Estado de EUA", e), ("Gobierno de Canadá", c), ("FCDO del Reino Unido", u)) if y),
            "nivel": nivel, "ambitos": "Avisos de viaje, seguridad", "estado": "vigente", "fecha": max(x[3] for x in (e, c, u) if x), "paises": nombre, "iso3": iso3,
            "resumen": " · ".join(detalle) + ". Un aviso alto suele reflejar conflicto armado, terrorismo, crimen, secuestros o inestabilidad.",
            "url": (e or c or u)[2], "url2": c[2] if e and c else (u[2] if u and (e or c) else ""),
            "fuente": "travel.state.gov (dominio público) · travel.gc.ca (Licencia de Gobierno Abierto de Canadá) · GOV.UK (Open Government Licence)",
            "cisne_negro": nivel >= 4, "emisor": ", ".join(emisores),
            "afectacion": f"Todo {nombre}: {' y '.join(emisores)} piden no viajar." if nivel >= 4 else ""}))
    return out


def gdacs_rojos(fc, nom, ahora):
    """Desastres en alerta roja de GDACS (sismo, ciclón, inundación, sequía, volcán, incendio) → cisne negro mientras
    dure el evento y 3 días después."""
    out = []
    for f in (fc or {}).get("features", []):
        p = f.get("properties") or {}
        if str(p.get("alertlevel", "")).lower() != "red" or not f.get("geometry"):
            continue
        c = f["geometry"]["coordinates"]
        while isinstance(c[0], list):
            c = c[0]
        hasta = str(p.get("todate") or "")[:10]
        try:
            fin = (datetime.fromisoformat(hasta) + timedelta(days=3)).strftime("%Y-%m-%d") if hasta else ""
        except ValueError:
            fin = ""
        lugar = nom.ubicar(p.get("country") or "")
        out.append(punto(c[0], c[1], {
            "id": f"gdacs:{p.get('eventtype')}{p.get('eventid')}", "tipo": "desastre", "titulo": f"{p.get('type_label') or p.get('eventtype')} en alerta roja: {p.get('name') or p.get('country', '')}",
            "organismo": "GDACS (ONU y Comisión Europea)", "nivel": 4, "ambitos": "Desastres naturales", "estado": "en curso", "fecha": str(p.get("fromdate") or "")[:10],
            "paises": p.get("country", ""), "iso3": lugar[4] if lugar else "", "resumen": "Alerta roja de GDACS: impacto humanitario alto probable; puede requerir ayuda internacional.",
            "url": p.get("url", ""), "fuente": "GDACS (ONU y Comisión Europea)", "cisne_negro": True, "desactivado": fin, "emisor": "GDACS (ONU y UE)",
            "afectacion": f"{p.get('country', '')}: {p.get('type_label', 'desastre')} con impacto alto probable."}))
    return out


def nivel_reino_unido(xml_bytes, nom):
    it = ET.fromstring(xml_bytes).find(".//item")
    if it is None:
        return []
    m = re.search(r"Threat Level:\s*([A-Z]+)", it.findtext("title") or "")
    if not m or "GBR" not in nom.datos:
        return []
    nombre, lat, lon, _, _ = nom.de("GBR")
    lvl = m.group(1)
    return [punto(lon, lat, {
        "id": "nivel:GBR", "tipo": "nivel_nacional", "titulo": f"Nivel de amenaza terrorista del Reino Unido: {ES_MI5.get(lvl, lvl.lower())}", "organismo": "MI5 (Servicio de Seguridad del Reino Unido)",
        "nivel": NIVEL_MI5.get(lvl, 2), "ambitos": "Seguridad y terrorismo", "estado": "vigente", "fecha": S.fecha_rss(it.findtext("pubDate") or "") or "", "paises": nombre, "iso3": "GBR",
        "resumen": f"Escala de 5 niveles: bajo, moderado, sustancial, severo y crítico. «{ES_MI5.get(lvl, lvl.lower()).capitalize()}» quiere decir que un ataque es "
                   + {"LOW": "muy poco probable.", "MODERATE": "posible, pero no probable.", "SUBSTANTIAL": "probable.", "SEVERE": "muy probable.", "CRITICAL": "muy probable en el corto plazo."}.get(lvl, "posible."),
        "url": "https://www.mi5.gov.uk/threats-and-advice/threat-levels", "fuente": "MI5 (© Crown Copyright; solo nivel y enlace)",
        "cisne_negro": lvl == "CRITICAL", "emisor": "Reino Unido", "afectacion": "Todo el Reino Unido: se espera un ataque terrorista en el corto plazo." if lvl == "CRITICAL" else ""})]


def boletines_ntas(xml_bytes, nom):
    """Feed del NTAS: vacío (<alerts/>) cuando no hay boletín activo, que es lo normal."""
    out = []
    raiz = ET.fromstring(xml_bytes)
    for a in raiz.iter("alert"):
        texto = " ".join(" ".join(x.itertext()) for x in a)[:300] or a.get("type", "")
        titulo = a.get("type") or (a.findtext("summary") or "Boletín NTAS")
        nombre, lat, lon, _, _ = nom.de("USA")
        out.append(punto(lon - 3, lat, {
            "id": f"ntas:{a.get('id') or titulo[:20]}", "tipo": "boletin", "titulo": f"NTAS: {titulo}", "organismo": "Departamento de Seguridad Nacional de EUA (DHS)",
            "nivel": 4 if "imminent" in titulo.lower() else 3, "ambitos": "Seguridad y terrorismo", "estado": "vigente", "fecha": a.get("start", "") or "",
            "paises": nombre, "iso3": "USA", "resumen": " ".join(texto.split()), "url": "https://www.dhs.gov/ntas", "fuente": "DHS (dominio público)",
            "cisne_negro": "imminent" in titulo.lower(), "emisor": "Estados Unidos",
            "afectacion": "Estados Unidos: amenaza terrorista creíble, específica e inminente." if "imminent" in titulo.lower() else ""}))
    return out


def anteriores(tipo):
    try:
        return [f for f in json.load(open(OUT, encoding="utf-8")).get("features", []) if f["properties"].get("tipo") in tipo]
    except (OSError, ValueError, KeyError):
        return []


def construir(ahora=None, leer=get):
    ahora = ahora or datetime.now(timezone.utc)
    gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))
    nom = S.Paises(gaz["paises"])
    cfg = json.load(open(os.path.join(ROOT, "config", "protocolos.json"), encoding="utf-8"))
    feats, estado = registro(cfg, nom), {"registro": f"ok ({len(cfg.get('registro', []))})"}
    eua = can = None
    try:
        eua = avisos_eua(leer(EUA_RSS)); estado["eua"] = f"ok ({len(eua)})"
    except Exception as e:  # noqa: BLE001
        estado["eua"] = f"error: {type(e).__name__}"
    try:
        can = avisos_canada(json.loads(leer(CANADA)), gaz.get("iso2_a_iso3", {})); estado["canada"] = f"ok ({len(can)})"
    except Exception as e:  # noqa: BLE001
        estado["canada"] = f"error: {type(e).__name__}"
    uk = None
    try:
        try:
            cache = json.load(open(FCDO_CACHE, encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        uk = avisos_reino_unido(json.loads(leer(FCDO)), cache, leer, nom)
        json.dump(cache, open(FCDO_CACHE, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        estado["reino_unido"] = f"ok ({len(uk)} con aviso a todo el país; {len(cache)} países revisados)"
    except Exception as e:  # noqa: BLE001
        estado["reino_unido"] = f"error: {type(e).__name__}"
    feats += viajes(eua or {}, can or {}, nom, uk) if (eua is not None or can is not None or uk is not None) else anteriores({"viaje"})
    try:
        rojos = gdacs_rojos(json.load(open(GDACS, encoding="utf-8")), nom, ahora)
        feats += rojos; estado["gdacs"] = f"ok ({len(rojos)} en alerta roja)"
    except (OSError, ValueError) as e:
        estado["gdacs"] = f"sin archivo de GDACS todavía ({type(e).__name__})"
    for nombre, url, fn, tipo in (("mi5", MI5, nivel_reino_unido, {"nivel_nacional"}), ("ntas", NTAS, boletines_ntas, {"boletin"})):
        try:
            nuevos = fn(leer(url), nom); feats += nuevos; estado[nombre] = f"ok ({len(nuevos)})"
        except Exception as e:  # noqa: BLE001
            feats += anteriores(tipo); estado[nombre] = f"error: {type(e).__name__}"
    return {"type": "FeatureCollection", "actualizado_utc": ahora.strftime("%Y-%m-%dT%H:%M:%SZ"), "fuentes": estado, "features": feats}


def huella_registro():
    """Huella de config/protocolos.json: si cambia (alta o baja de una alerta), se reconstruye sin esperar las 3 h."""
    import hashlib
    return hashlib.sha256(open(os.path.join(ROOT, "config", "protocolos.json"), "rb").read()).hexdigest()[:16]


def main():
    try:
        previo = json.load(open(OUT, encoding="utf-8"))
        t = datetime.strptime(previo["actualizado_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - t < timedelta(hours=HORAS_MIN) and previo.get("registro") == huella_registro():
            print("protocolos: al día"); return 0
    except (OSError, ValueError, KeyError):
        pass
    fc = construir()
    fc["registro"] = huella_registro()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(fc, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"protocolos: {len(fc['features'])} puntos · {fc['fuentes']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
