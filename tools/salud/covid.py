#!/usr/bin/env python3
"""COVID-19: variantes que vigila la OMS, variantes que crecen (CDC de EUA) y noticias explicadas, en español.

Fuentes (solo hechos: nombre de la variante, fechas, porcentajes, título, enlace, medio y fecha; nunca el texto de las notas):
1. OMS, «Tracking SARS-CoV-2 variants» (who.int/activities/tracking-SARS-CoV-2-variants): variantes de preocupación
   (VOC), de interés (VOI) y bajo monitoreo (VUM), con su fecha de designación. Cada 6 horas.
2. CDC de EUA, «SARS-CoV-2 Variant Proportions» (data.cdc.gov, conjunto jr58-6ysp, dominio público): proporción de cada
   linaje en los casos secuenciados del país, por periodo; se compara el último periodo con el anterior. Cada 6 horas.
3. Noticias: las notas de COVID-19 de la capa «Brotes y aumentos de casos en noticias» (GDELT GKG, 7 días). Los titulares
   que no están en español se traducen con la IA local del workflow (modelo abierto, dentro de GitHub); si no hay IA, se
   muestran en su idioma con la marca del idioma. Cada nota lleva una explicación que se arma con reglas fijas a partir
   de los datos oficiales (no la redacta la IA, para no inventar).
Nivel: «alto» si la OMS tiene una VOC o designó una VOI en los últimos 60 días; «atención» si designó una VUM en 60 días
o un linaje gana 10 puntos o más en los CDC; «bajo» en otro caso. Es una guía, no un aviso oficial.
Salida: eventos/covid.json (lo publica la ingesta; el sitio lo sirve como data/covid.json).
"""
import argparse
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
sys.path.insert(0, os.path.join(RAIZ, "ingest"))
import fuentes as F  # noqa: E402

URL_OMS = "https://www.who.int/activities/tracking-SARS-CoV-2-variants"
URL_CDC = "https://data.cdc.gov/resource/jr58-6ysp.json?usa_or_hhsregion=USA&$order=week_ending%20DESC,share%20DESC&$limit=200"
URL_CDC_PUBLICO = "https://covid.cdc.gov/covid-data-tracker/#variant-proportions"
HORAS_OFICIAL = 6
DIAS_NOTICIAS = 7
MAX_NOTICIAS = 30
MAX_TRADUCCIONES = 15  # por corrida (cada traducción tarda unos segundos en la IA local)
LINAJE = re.compile(r"\b(?:[A-Z]{1,3}\.\d+(?:\.\d+){0,4}|X[A-Z]{1,2}(?:\.\d+){0,4})\b")
VARIANTE = re.compile(r"variant|cepa|strain|sublinaje|lineage|linaje|mutaci|mutation", re.I)
AUMENTO = re.compile(r"rise|rising|surge|spike|increase|aumento|aumentan|alza|repunte|sube[n]?|crece|ola\b|wave|hospitali|record|récord|muert|deaths?\b", re.I)
VACUNA = re.compile(r"vacun|vaccin|booster|refuerzo|inmuniza", re.I)
# El detector general confunde portugués con español en titulares cortos («Casos graves de Covid-19 aumentam em dez estados»).
PORTUGUES = re.compile(r"[ãõç]|\b(aumentam|avançam|crescem|aponta|apontam|em|nos|pela|pelo|são|não|também|segundo a fiocruz)\b", re.I)
NOMBRE_ESTATUS = {"VOC": "variante de preocupación (VOC)", "VOI": "variante de interés (VOI)", "VUM": "variante bajo monitoreo (VUM)"}


def _texto(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _fecha_dmy(s):
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", s or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def oms_variantes(pagina):
    """Página de la OMS → {voc: [], voi: [], vum: [], al_dia: {voi, vum}}; cada variante: linaje, clado, designada, url."""
    out = {"voc": [], "voi": [], "vum": [], "al_dia": {}}
    for tabla in re.finditer(r"<table.*?</table>", pagina, re.S):
        antes = _texto(pagina[max(0, tabla.start() - 800):tabla.start()])
        m = re.search(r"\((VOCs?|VOIs?|VUMs?)\)\s*\(as of ([^)]+)\)\s*$", antes) or re.search(r"\((VOCs?|VOIs?|VUMs?)\)[^()]*$", antes)
        if not m:
            continue
        tipo = m.group(1)[:3].lower()
        if m.lastindex and m.lastindex >= 2:
            out["al_dia"][tipo] = m.group(2).strip()
        for fila in re.findall(r"<tr[^>]*>(.*?)</tr>", tabla.group(0), re.S):
            celdas = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", fila, re.S)
            if len(celdas) < 5 or "<th" in fila[:5]:
                continue
            linaje = _texto(celdas[0]).replace("#", "").strip()
            if not LINAJE.fullmatch(linaje):
                continue
            enlace = re.search(r'href="([^"]+)"', celdas[4])
            url = enlace.group(1) if enlace else URL_OMS
            out[tipo].append({"linaje": linaje, "clado": _texto(celdas[1]), "designada": _fecha_dmy(_texto(celdas[4])),
                              "url": url if url.startswith("http") else "https://www.who.int" + url})
    return out


def cdc_proporciones(filas):
    """Filas de data.cdc.gov → {periodo, anterior, linajes: [{linaje, pct, antes, cambio, nuevo}]} (top 10 por proporción)."""
    por_periodo = {}
    for f in filas or []:
        if f.get("usa_or_hhsregion") != "USA" or not f.get("week_ending"):
            continue
        try:
            por_periodo.setdefault(f["week_ending"][:10], {})[f["variant"]] = round(float(f["share"]) * 100, 1)
        except (KeyError, ValueError):
            continue
    periodos = sorted(por_periodo, reverse=True)
    if not periodos:
        return None
    ult, ant = periodos[0], periodos[1] if len(periodos) > 1 else None
    previo = por_periodo.get(ant, {})
    linajes = []
    for linaje, pct in sorted(por_periodo[ult].items(), key=lambda x: -x[1]):
        if linaje.lower() == "other":
            continue
        antes = previo.get(linaje)
        linajes.append({"linaje": linaje, "pct": pct, "antes": antes, "cambio": round(pct - antes, 1) if antes is not None else None,
                        "nuevo": bool(ant) and antes is None})
    return {"periodo": ult, "anterior": ant, "linajes": linajes[:10], "url": URL_CDC_PUBLICO}


def estatus_oms(linaje, oms):
    """VOC/VOI/VUM del linaje o de su ancestro más cercano en las listas de la OMS (XFG.1.1 → XFG). None si no está."""
    mejor = None
    for tipo in ("voc", "voi", "vum"):
        for v in oms.get(tipo, []):
            w = v["linaje"]
            if (linaje == w or linaje.startswith(w + ".")) and (not mejor or len(w) > len(mejor[1]["linaje"])):
                mejor = (tipo.upper(), v)
    return mejor


def explicar(titulo, oms, cdc):
    """Explicación con reglas fijas (variante citada y su estatus oficial, aumento de casos o vacunas)."""
    linajes = list(dict.fromkeys(LINAJE.findall(titulo or "")))
    partes = []
    for lin in linajes[:2]:
        est = estatus_oms(lin, oms)
        pct = next((x for x in (cdc or {}).get("linajes", []) if x["linaje"] == lin), None)
        cdc_txt = f" En EUA es el {pct['pct']} % de los casos secuenciados (CDC, periodo al {cdc['periodo']})." if pct else ""
        if est:
            tipo, v = est
            heredada = "" if v["linaje"] == lin else f" (es descendiente de {v['linaje']})"
            desde = f" desde el {v['designada']}" if v.get("designada") else ""
            que = {"VOC": "la OMS la considera de preocupación: puede cambiar la gravedad, el contagio o la eficacia de vacunas y tratamientos.",
                   "VOI": "la OMS la considera de interés: tiene cambios que podrían darle ventaja y se estudia de cerca.",
                   "VUM": "la OMS la vigila, pero no tiene evidencia de que sea más grave ni de que evada las vacunas más que otras."}[tipo]
            partes.append(f"{lin}{heredada} es {NOMBRE_ESTATUS[tipo]}{desde}: {que}{cdc_txt}")
        else:
            partes.append(f"{lin} no aparece en las listas de vigilancia de la OMS (VOC, VOI o VUM).{cdc_txt}")
    if not partes and VARIANTE.search(titulo or ""):
        recientes = sorted((v for t in ("voc", "voi", "vum") for v in oms.get(t, []) if v.get("designada")), key=lambda v: v["designada"])
        if recientes:
            v = recientes[-1]
            tipo = (estatus_oms(v["linaje"], oms) or ["VUM"])[0]
            partes.append(f"No nombra la variante. La más reciente que agregó la OMS a su vigilancia es {v['linaje']} ({tipo}, {v['designada']}); "
                          "es probable que se refiera a ella, pero la nota no lo confirma. Una variante nueva no es necesariamente más grave.")
        else:
            partes.append("Habla de una variante sin nombrarla. Una variante nueva no es necesariamente más grave.")
    if AUMENTO.search(titulo or ""):
        partes.append("Habla de más casos u hospitalizaciones en un lugar: confírmalo con la autoridad de salud local; "
                      "en temporada de frío es habitual y no implica por sí mismo una variante nueva.")
    if VACUNA.search(titulo or ""):
        partes.append("Trata de vacunas: en México, la Secretaría de Salud publica a quién y dónde se aplica la vacuna de temporada.")
    return " ".join(partes) or "Nota sobre COVID-19. Verifica los datos con la autoridad sanitaria."


def nivel(oms, cdc, ahora):
    """(nivel, motivos) con reglas fijas; ver el docstring del módulo."""
    reciente = lambda v: v.get("designada") and datetime.fromisoformat(v["designada"]).replace(tzinfo=timezone.utc) >= ahora - timedelta(days=60)  # noqa: E731
    motivos, valor = [], "bajo"
    if oms.get("voc"):
        valor = "alto"
        motivos.append("La OMS tiene variantes de preocupación (VOC): " + ", ".join(v["linaje"] for v in oms["voc"]) + ".")
    for v in oms.get("voi", []):
        if reciente(v):
            valor = "alto"
            motivos.append(f"La OMS designó {v['linaje']} como variante de interés (VOI) el {v['designada']}.")
    for v in oms.get("vum", []):
        if reciente(v):
            valor = "atención" if valor == "bajo" else valor
            motivos.append(f"La OMS agregó {v['linaje']} a sus variantes bajo monitoreo (VUM) el {v['designada']}.")
    for x in (cdc or {}).get("linajes", []):
        if (x["cambio"] or 0) >= 10 or (x["nuevo"] and x["pct"] >= 10):
            valor = "atención" if valor == "bajo" else valor
            motivos.append(f"En EUA, {x['linaje']} pasó de {x['antes'] if x['antes'] is not None else 0} % a {x['pct']} % de los casos secuenciados (CDC).")
    if not motivos:
        motivos.append("Ninguna variante nueva de interés o de preocupación en las listas de la OMS en los últimos 60 días y ningún linaje con un salto grande en los CDC.")
    return valor, motivos


def noticias(salud_noticias, ahora, previas=None, traducir=None, idioma=None):
    """Notas de COVID-19 (7 días, una por enlace) en español; reusa traducciones de la corrida anterior."""
    previas = {n["url"]: n for n in (previas or []) if n.get("url")}
    vistas, notas = set(), []
    for f in (salud_noticias or {}).get("features", []):
        p = f.get("properties") or {}
        if p.get("enfermedad") != "COVID-19":
            continue
        for e in p.get("enlaces") or [{"title": p.get("title"), "url": p.get("url"), "source": p.get("source"), "date": p.get("date")}]:
            url, titulo = e.get("url"), (e.get("title") or "").strip()
            clave = re.sub(r"\s+[–—|-]\s+[^–—|]{2,45}$", "", titulo).lower()  # la misma nota en varios medios («… – Brandon Sun»)
            if not url or not titulo or url in vistas or clave in vistas:
                continue
            try:
                fecha = datetime.fromisoformat(str(e.get("date")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if fecha < ahora - timedelta(days=DIAS_NOTICIAS):
                continue
            vistas.update((url, clave))
            notas.append({"original": titulo, "url": url, "medio": e.get("source") or "", "fecha": fecha.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "lugar": p.get("state") or "", "variante": bool(LINAJE.search(titulo) or VARIANTE.search(titulo))})
    notas = sorted(notas, key=lambda n: n["fecha"], reverse=True)
    notas = sorted(notas, key=lambda n: not n["variante"])[:MAX_NOTICIAS]  # primero las que hablan de variantes
    usadas = 0
    for n in notas:
        lengua = idioma(n["original"]) if idioma else None
        if lengua in ("es", "fr", None) and PORTUGUES.search(n["original"]):
            lengua = "pt"
        n["idioma"] = lengua or "?"
        prev = previas.get(n["url"])
        if lengua == "es":
            n["titulo"] = n["original"]
        elif prev and prev.get("traducido") and prev.get("original") == n["original"]:
            n["titulo"], n["traducido"] = prev["titulo"], True
        elif traducir and usadas < MAX_TRADUCCIONES:
            usadas += 1
            t = traducir(n["original"])
            n["titulo"], n["traducido"] = (t, True) if t else (n["original"], False)
        else:
            n["titulo"], n["traducido"] = n["original"], False
        if n["titulo"] == n["original"]:
            n.pop("original")
    return notas


def _json(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": F.UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _html(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": F.UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--salida", default=os.path.join(RAIZ, "eventos", "covid.json"))
    a.add_argument("--noticias", default="/tmp/salud/salud_noticias.geojson")
    args = a.parse_args()
    ahora = datetime.now(timezone.utc)
    previo = {}
    if os.path.exists(args.salida):
        try:
            with open(args.salida, encoding="utf-8") as f:
                previo = json.load(f)
        except (OSError, ValueError):
            previo = {}
    oms, cdc = previo.get("oms") or {}, previo.get("cdc")
    try:
        ult = datetime.strptime(previo.get("oficial_utc", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        ult = None
    if not ult or ahora - ult >= timedelta(hours=HORAS_OFICIAL) or not oms:
        oficial_ok = False
        if F.permitido_por_robots(URL_OMS):
            try:
                nuevo = oms_variantes(_html(URL_OMS))
                if nuevo["vum"] or nuevo["voi"] or nuevo["voc"]:
                    oms, oficial_ok = nuevo, True
            except Exception as e:  # noqa: BLE001
                print(f"COVID OMS: {e}; se conserva lo anterior")
        else:
            print("COVID OMS: robots.txt no lo permite; se omite")
        if F.permitido_por_robots(URL_CDC):
            try:
                cdc = cdc_proporciones(_json(URL_CDC)) or cdc
                oficial_ok = True
            except Exception as e:  # noqa: BLE001
                print(f"COVID CDC: {e}; se conserva lo anterior")
        oficial_utc = ahora.strftime("%Y-%m-%dT%H:%M:%SZ") if oficial_ok else previo.get("oficial_utc")
    else:
        oficial_utc = previo.get("oficial_utc")
    salud = None
    if os.path.exists(args.noticias):
        with open(args.noticias, encoding="utf-8") as f:
            salud = json.load(f)
    traducir = idioma = None
    try:
        sys.path.insert(0, os.path.join(RAIZ, "tools", "shorts"))
        import shorts as S  # noqa: PLC0415  (detector de idioma y traductor con la IA local)
        idioma, traducir = S.idioma, S.traductor_ia(os.environ.get("IA_LOCAL_URL", "").strip() or None)
    except Exception as e:  # noqa: BLE001
        print(f"COVID: sin traductor ({e})")
    notas = noticias(salud, ahora, previo.get("noticias"), traducir, idioma) if salud else previo.get("noticias", [])
    for n in notas:
        n["explicacion"] = explicar(n.get("original") or n["titulo"], oms, cdc)
    menciones = {}
    for n in notas:
        for lin in set(LINAJE.findall(n.get("original") or n["titulo"])):
            menciones[lin] = menciones.get(lin, 0) + 1
    for x in (cdc or {}).get("linajes", []):
        x["estatus_oms"] = (estatus_oms(x["linaje"], oms) or [None])[0]
    valor, motivos = nivel(oms, cdc, ahora)
    datos = {"generado_utc": ahora.strftime("%Y-%m-%dT%H:%M:%SZ"), "oficial_utc": oficial_utc, "nivel": valor, "motivos": motivos,
             "oms": oms, "oms_url": URL_OMS, "cdc": cdc,
             "variantes_en_noticias": [{"linaje": k, "notas": v, "estatus_oms": (estatus_oms(k, oms) or [None])[0]}
                                       for k, v in sorted(menciones.items(), key=lambda x: -x[1])][:8],
             "noticias": notas}
    os.makedirs(os.path.dirname(args.salida) or ".", exist_ok=True)
    with open(args.salida, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    print(f"COVID: nivel {valor}; OMS VOC {len(oms.get('voc', []))}, VOI {len(oms.get('voi', []))}, VUM {len(oms.get('vum', []))}; "
          f"CDC {(cdc or {}).get('periodo')}; {len(notas)} noticias ({sum(1 for n in notas if n.get('traducido'))} traducidas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
