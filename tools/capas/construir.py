#!/usr/bin/env python3
"""Construye las capas estáticas en PMTiles (Fase C1 y C5).

Para cada familia habilitada en config/capas.json:
  1. descarga la fuente (solo las de licencia verificada),
  2. la normaliza a GeoJSON por líneas con propiedades mínimas,
  3. asigna el zoom mínimo por subtipo (tippecanoe: {"minzoom": z}),
  4. la convierte a vector tiles con tippecanoe en data/capas/<familia>.pmtiles.

Propiedades por objeto (cortas a propósito, para que los mosaicos pesen poco):
  id  identificador estable (p. ej. "osm:n123", "ourairports:MMMX")
  n   nombre                st  subtipo (id de config/entities.json)
  p   país ISO3 o ""        x   dato extra según la familia (IATA, MW, tamaño, tipo…)

Uso:  python3 tools/capas/construir.py [familia ...]      (requiere tippecanoe en el PATH)
Diseñado para GitHub Actions: cada familia está aislada; si una falla, las demás se construyen.
"""
import csv
import functools
import glob
import gzip
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Salida en capas/ (no en data/): el workflow la publica en la rama huérfana "datos-capas", que se
# reescribe en cada reconstrucción, y Pages la copia a data/capas/. Así los binarios no inflan main.
SALIDA = os.path.join(ROOT, "capas")
TMP = os.environ.get("RUNNER_TEMP", "/tmp")
import zonas_grupos as ZG  # noqa: E402
UA = "Geopolitica-monitor/1.0 (https://github.com/zoetzerlpetrov-gif/Geopolitica)"
# Instancias públicas de Overpass (se prueban en orden; cada una tiene sus propios límites de uso).
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter"]
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"


def get(url, data=None, timeout=300, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if i == intentos - 1:
                raise
            print(f"   reintento {i + 1} ({e})")
            time.sleep(10 * (i + 1))


ZOOM_MAX_PUNTOS = 8   # mosaicos hasta z8; arriba MapLibre amplía (overzoom) sin descargar más
ZOOM_MAX_AREAS = 6


def feat(geom, props, minzoom):
    """El zoom mínimo real va en la propiedad "z" (la GPU filtra con ella). En el mosaico se acota a
    ZOOM_MAX_PUNTOS para que objetos de zoom 9-11 (aeródromos, helipuertos) existan en los mosaicos z8."""
    return {"type": "Feature", "geometry": geom, "properties": {**props, "z": int(minzoom)},
            "tippecanoe": {"minzoom": min(int(minzoom), ZOOM_MAX_PUNTOS)}}


def punto(lon, lat):
    return {"type": "Point", "coordinates": [round(float(lon), 5), round(float(lat), 5)]}


# ------------------------------------------------------------ país por coordenada (punto en polígono)
class Paises:
    def __init__(self):
        with open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8") as f:
            fc = json.load(f)
        self.pol = []
        for ft in fc["features"]:
            g = ft["geometry"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            for p in polys:
                anillo = p[0]
                xs, ys = [c[0] for c in anillo], [c[1] for c in anillo]
                self.pol.append((min(xs), min(ys), max(xs), max(ys), anillo, ft["properties"]["iso3"]))

    @staticmethod
    def _dentro(x, y, anillo):
        dentro = False
        j = len(anillo) - 1
        for i in range(len(anillo)):
            xi, yi = anillo[i]
            xj, yj = anillo[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                dentro = not dentro
            j = i
        return dentro

    def de(self, lon, lat):
        for x0, y0, x1, y1, anillo, iso in self.pol:
            for x in (lon, lon + 360):
                if x0 <= x <= x1 and y0 <= lat <= y1 and self._dentro(x, lat, anillo):
                    return iso
        return ""


ISO2_3 = None


def iso3(iso2):
    global ISO2_3
    if ISO2_3 is None:
        gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))
        ISO2_3 = gaz.get("iso2_a_iso3", {})
    return ISO2_3.get((iso2 or "").upper(), "")


# ------------------------------------------------------------ familias
def pr_(props, clave):
    """Lee una propiedad sin importar mayúsculas (Natural Earth usa NAME_ES en unos archivos y name_es en otros)."""
    return props.get(clave) or props.get(clave.upper()) or ""


# Relieve de Natural Earth 1:10m (featurecla → subtipo, zoom mínimo). Islas sin grupo: solo como etiqueta desde z5.
RELIEVE = {"range/mtn": ("cordilleras", 2), "desert": ("desiertos", 2), "plateau": ("mesetas", 3), "plain": ("llanuras", 3),
           "lowland": ("llanuras", 4), "valley": ("valles", 4), "gorge": ("canones", 5), "basin": ("cuencas", 3),
           "depression": ("cuencas", 4), "delta": ("deltas_humedales", 4), "wetlands": ("deltas_humedales", 4), "tundra": ("tundras", 3),
           "peninsula": ("peninsulas", 3), "pen/cape": ("peninsulas", 3), "isthmus": ("istmos", 4), "coast": ("costas", 4),
           "foothills": ("piedemonte", 5), "island": ("islas", 5), "island group": ("islas", 4), "geoarea": ("regiones", 3), "lake": ("lagos", 4)}
PUNTOS_RELIEVE = {"mountain": ("montes_picos", 5), "spot elevation": ("montes_picos", 6), "pass": ("pasos_montana", 6),
                  "depression": ("cuencas", 6), "plateau": ("mesetas", 6), "cape": ("cabos", 6), "waterfall": ("cascadas", 5), "pole": ("regiones", 2)}
PB2002 = "https://raw.githubusercontent.com/fraxen/tectonicplates/master/GeoJSON/"
# Clases de tramo de PB2002 (Bird, 2003) → subtipo de límite de placa.
LIMITE = {"SUB": "limite_subduccion", "OCB": "limite_convergente", "CCB": "limite_convergente", "OSR": "limite_divergente",
          "CRB": "limite_divergente", "OTF": "limite_transformante", "CTF": "limite_transformante"}
TIPO_LIMITE = {"limite_subduccion": "subducción (una placa se hunde bajo otra)", "limite_convergente": "convergente (choque de placas)",
               "limite_divergente": "divergente (dorsal o rift: las placas se separan)", "limite_transformante": "transformante (las placas se deslizan de lado)"}
PLACAS_ES = {"Pacific": "Pacífica", "North America": "Norteamericana", "South America": "Sudamericana", "Eurasia": "Euroasiática",
             "Africa": "Africana", "Antarctica": "Antártica", "Australia": "Australiana", "India": "India", "Nazca": "de Nazca",
             "Cocos": "de Cocos", "Caribbean": "del Caribe", "Philippine Sea": "Filipina", "Arabia": "Arábiga", "Somalia": "Somalí",
             "Juan de Fuca": "Juan de Fuca", "Rivera": "de Rivera", "Scotia": "de Escocia", "Sunda": "de la Sonda", "Yangtze": "del Yangtsé",
             "Amur": "de Amur", "Okhotsk": "de Ojotsk", "Anatolia": "de Anatolia", "Aegean Sea": "del Egeo", "Burma": "Birmana"}


def en_cinturon_fuego(lon, lat, placas=""):
    """Tramo de subducción del Cinturón de Fuego del Pacífico: bordes del Pacífico desde Nueva Zelanda, Indonesia y
    Japón hasta Alaska y los Andes. Se excluyen las subducciones del Atlántico (Antillas Menores, Sandwich del Sur)."""
    if "CA" in placas.split("-") or "SC" in placas.split("-"):
        return False
    return lon >= 95 or lon <= -66


@functools.lru_cache(maxsize=1)
def _limites_pb2002():
    pasos = json.loads(get(PB2002 + "PB2002_steps.json"))["features"]
    pasos.sort(key=lambda f: f["properties"]["SEQNUM"])
    lineas, actual = [], None
    for f in pasos:
        p = f["properties"]
        st = LIMITE.get(p.get("STEPCLASS"))
        a, b = [p["STARTLONG"], p["STARTLAT"]], [p["FINALLONG"], p["FINALLAT"]]
        clave = (p.get("PLATEBOUND"), st)
        if abs(a[0] - b[0]) > 180:
            actual = None  # el paso cruza el antimeridiano (180°): se corta la línea para no trazarla de lado a lado del mapa
            continue
        # Un tramo nuevo empieza si cambia el límite o su tipo, o si no es continuo.
        if actual and actual["clave"] == clave and actual["coords"][-1] == a:
            actual["coords"].append(b)
        else:
            actual = {"clave": clave, "coords": [a, b], "cf": st == "limite_subduccion" and en_cinturon_fuego(a[0], a[1], p.get("PLATEBOUND", ""))}
            lineas.append(actual)
    return lineas


def zonas():
    out = []
    marinas = {"ocean": ("oceanos", 0), "sea": ("mares", 2), "gulf": ("golfos_bahias", 3), "bay": ("golfos_bahias", 3),
               "strait": ("estrechos", 3), "channel": ("estrechos", 3), "sound": ("estrechos", 4), "lagoon": ("lagos", 4)}
    fc = json.loads(get(NE + "ne_10m_geography_marine_polys.geojson"))
    for i, f in enumerate(fc["features"]):
        pr = f["properties"]
        st, z = marinas.get(pr_(pr, "featurecla").lower(), ("mares", 3))
        out.append(feat(f["geometry"], {"id": f"ne:mar{i}", "n": pr_(pr, "name_es") or pr_(pr, "name"), "st": st, "p": ""}, z))
    # Relieve: cordilleras, mesetas, valles, llanuras, cuencas, deltas, tundras… (1:10m, ~1,000 polígonos).
    fc = json.loads(get(NE + "ne_10m_geography_regions_polys.geojson"))
    for i, f in enumerate(fc["features"]):
        pr = f["properties"]
        clase = pr_(pr, "featurecla").lower()
        if clase in ("continent", "dragons-be-here"):
            continue  # polígonos enormes: su etiqueta se repetiría en cada mosaico
        st, z = RELIEVE.get(clase, ("regiones", 3))
        rango = int(pr_(pr, "scalerank") or 5)
        out.append(feat(f["geometry"], {"id": f"ne:reg{i}", "n": pr_(pr, "name_es") or pr_(pr, "name"), "st": st, "p": "",
                                        "x": pr_(pr, "featurecla")}, max(z, min(rango - 1, 7))))
    # Cumbres con altitud, pasos de montaña, cabos y cascadas (puntos).
    for archivo, pref in (("ne_10m_geography_regions_elevation_points.geojson", "alt"), ("ne_10m_geography_regions_points.geojson", "pto")):
        fc = json.loads(get(NE + archivo))
        for i, f in enumerate(fc["features"]):
            pr = f["properties"]
            st, z = PUNTOS_RELIEVE.get(pr_(pr, "featurecla").lower(), (None, 0))
            if not st or not f.get("geometry"):
                continue
            alt = pr.get("elevation") or pr.get("ELEVATION")
            nombre = pr_(pr, "name_es") or pr_(pr, "name")
            out.append(feat(f["geometry"], {"id": f"ne:{pref}{i}", "n": f"{nombre} ({int(alt):,} m)".replace(",", " ") if alt else nombre,
                                            "st": st, "p": "", "x": f"altitud {int(alt):,} m".replace(",", " ") if alt else ""}, max(z, min(int(pr_(pr, "scalerank") or 6), 8))))
    fc = json.loads(get(NE + "ne_10m_glaciated_areas.geojson"))
    for i, f in enumerate(fc["features"]):
        out.append(feat(f["geometry"], {"id": f"ne:hielo{i}", "n": pr_(pr := f["properties"], "name") or "Glaciar o campo de hielo", "st": "glaciares", "p": ""},
                        max(3, min(int(pr_(pr, "scalerank") or 5), 7))))
    try:
        fc = json.loads(get(NE + "ne_10m_antarctic_ice_shelves_polys.geojson"))
        for i, f in enumerate(fc["features"]):
            pr = f["properties"]
            out.append(feat(f["geometry"], {"id": f"ne:plataforma{i}", "n": pr_(pr, "name") or "Plataforma de hielo", "st": "plataformas_hielo", "p": "ATA",
                                            "x": "Hielo de glaciares que flota sobre el mar, unido a la Antártida"}, 1))
    except Exception as e:  # noqa: BLE001
        print(f"   plataformas de hielo: {e}")
    fc = json.loads(get(NE + "ne_50m_lakes.geojson"))
    for i, f in enumerate(fc["features"]):
        pr = f["properties"]
        out.append(feat(f["geometry"], {"id": f"ne:lago{i}", "n": pr_(pr, "name_es") or pr_(pr, "name"), "st": "lagos", "p": ""}, 4))
    fc = json.loads(get(NE + "ne_50m_rivers_lake_centerlines.geojson"))
    for i, f in enumerate(fc["features"]):
        pr = f["properties"]
        out.append(feat(f["geometry"], {"id": f"ne:rio{i}", "n": pr_(pr, "name_es") or pr_(pr, "name"), "st": "rios", "p": ""}, 4))
    # Países: contorno y nombre (data/base/countries.geojson, Natural Earth simplificado, el mismo del mapa base local).
    with open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8") as fh:
        for f in json.load(fh)["features"]:
            pr = f["properties"]
            out.append(feat(f["geometry"], {"id": f"pais:{pr.get('iso3', '')}", "n": pr.get("nombre") or pr.get("iso3", ""), "st": "paises",
                                            "p": pr.get("iso3", ""), "x": pr.get("region", "")}, 0))
    out += placas_tectonicas()
    out += volcanes()
    out += relieve_wikidata({(f["properties"]["st"], _norm(f["properties"]["n"])) for f in out})
    return out


def _norm(t):
    import unicodedata
    t = unicodedata.normalize("NFD", str(t or "").split(" (")[0].lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").strip()


# Relieve con nombre de Wikidata (CC0) que Natural Earth no trae (p. ej. el Valle de México, cascadas, pasos y montañas).
# (QID de la clase, subtipo, mínimo de Wikipedias con artículo, zoom mínimo). El mínimo filtra los miles de objetos
# creados por bots a partir de GeoNames, que solo tienen artículo en cebuano o sueco.
CLASES_RELIEVE = [
    ("Q39816", "valles", 3, 5), ("Q34038", "cascadas", 2, 6), ("Q133056", "pasos_montana", 3, 6), ("Q8502", "montes_picos", 5, 6),
    ("Q46831", "cordilleras", 4, 4), ("Q54050", "montes_picos", 6, 7), ("Q150784", "canones", 3, 6), ("Q75520", "mesetas", 3, 5),
    ("Q160091", "llanuras", 3, 5), ("Q35666", "glaciares", 3, 6), ("Q185113", "cabos", 3, 6), ("Q34763", "peninsulas", 3, 5),
    ("Q39594", "golfos_bahias", 4, 5), ("Q37901", "estrechos", 3, 5), ("Q8514", "desiertos", 2, 4), ("Q23397", "lagos", 6, 6),
    ("Q187223", "lagos", 4, 6), ("Q45776", "fiordos", 2, 6), ("Q83471", "geiseres", 1, 6), ("Q177380", "geiseres", 4, 7),
    ("Q23442", "islas", 8, 6),
]
Q_RELIEVE = """
SELECT ?x ?xEs ?xEn ?coord ?n ?iso ?alt WHERE {
  ?x wdt:P31 wd:%s ; wikibase:sitelinks ?n ; wdt:P625 ?coord .
  FILTER(?n >= %d)
  OPTIONAL { ?x rdfs:label ?xEs FILTER(lang(?xEs) = "es") }
  OPTIONAL { ?x rdfs:label ?xEn FILTER(lang(?xEn) = "en") }
  OPTIONAL { ?x wdt:P17 ?pais . ?pais wdt:P298 ?iso }
  OPTIONAL { ?x wdt:P2044 ?alt }
} LIMIT 20000"""
RELIEVE_CACHE = os.path.join(ROOT, "capas", "relieve_wikidata.json.gz")


def filas_relieve(res, clase):
    """Filas SPARQL → registros [qid, nombre, lon, lat, iso3, altitud, sitelinks] (sin nombre o sin coordenada: fuera)."""
    import sitios as S
    out = {}
    for f in res["results"]["bindings"]:
        q = (S._v(f, "x") or "").rsplit("/", 1)[-1]
        c = S.coord(S._v(f, "coord"))
        nombre = S._v(f, "xEs") or S._v(f, "xEn") or ""
        if not q or not c or not nombre or re.fullmatch(r"Q\d+", nombre) or q in out:
            continue
        try:
            alt = round(float(S._v(f, "alt"))) if S._v(f, "alt") else None
        except ValueError:
            alt = None
        out[q] = [q, nombre, c[0], c[1], S._v(f, "iso") or "", alt, int(S._v(f, "n") or 0)]
    return list(out.values())


def relieve_wikidata(ya, consultar=None):
    """Puntos de relieve de Wikidata. Si una clase no responde (Wikidata a veces limita a 1 consulta por minuto), se usan
    sus registros de la corrida anterior (capas/relieve_wikidata.json.gz). `ya` = {(subtipo, nombre)} de Natural Earth."""
    consultar = consultar or _sparql
    try:
        with gzip.open(RELIEVE_CACHE, "rt", encoding="utf-8") as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        cache = {}
    out, vistos = [], set()
    for qid, st, minimo, z in CLASES_RELIEVE:
        clave = f"{qid}:{minimo}"
        try:
            cache[clave] = filas_relieve(consultar(Q_RELIEVE % (qid, minimo)), (qid, st))
            print(f"   relieve {qid} ({st}): {len(cache[clave])}")
        except Exception as e:  # noqa: BLE001
            print(f"   relieve {qid} ({st}): sin respuesta ({e}); se usan {len(cache.get(clave, []))} de la corrida anterior")
        for q, nombre, lon, lat, iso, alt, n in cache.get(clave, []):
            if q in vistos or (st, _norm(nombre)) in ya:
                continue
            vistos.add(q)
            etiqueta = f"{nombre} ({alt:,} m)".replace(",", " ") if alt and st in ("montes_picos", "pasos_montana") else nombre
            out.append(feat(punto(lon, lat), {"id": f"wd:{q}", "n": etiqueta, "st": st, "p": iso,
                                              "x": f"altitud {alt:,} m".replace(",", " ") if alt else ""}, z if n < 15 else max(3, z - 2)))
        time.sleep(2)
    try:
        os.makedirs(os.path.dirname(RELIEVE_CACHE), exist_ok=True)
        with gzip.open(RELIEVE_CACHE, "wt", encoding="utf-8") as fh:
            json.dump(cache, fh, ensure_ascii=False, separators=(",", ":"))
    except OSError as e:
        print(f"   no se guardó la copia del relieve: {e}")
    print(f"   relieve de Wikidata: {len(out)} puntos nuevos")
    return out


def placas_tectonicas():
    """Placas y límites del modelo PB2002 (Peter Bird, 2003; GeoJSON de github.com/fraxen/tectonicplates, ODC-BY 1.0)."""
    out = []
    nombres = {}
    for f in json.loads(get(PB2002 + "PB2002_plates.json"))["features"]:
        p = f["properties"]
        nombres[p["Code"]] = PLACAS_ES.get(p["PlateName"], p["PlateName"])
        # Solo la etiqueta (el contorno ya lo dibujan los límites): el polígono no se rellena.
        out.append(feat(f["geometry"], {"id": f"pb2002:{p['Code']}", "n": f"Placa {nombres[p['Code']]}", "st": "placas_tectonicas", "p": "",
                                "x": f"Código {p['Code']} del modelo PB2002 (Bird, 2003). Los límites con otras placas se ven como líneas de colores."}, 1))
    for k, l in enumerate(_limites_pb2002()):
        frontera, st = l["clave"]
        if not st:
            continue
        a, _, b = (frontera or "").partition("-")
        nombre = f"Límite {nombres.get(a, a)} – {nombres.get(b, b)}"
        out.append(feat({"type": "LineString", "coordinates": l["coords"]}, {"id": f"pb2002:l{k}", "n": nombre, "st": st, "p": "", "x": TIPO_LIMITE[st]}, 1))
        if l["cf"]:
            out.append(feat({"type": "LineString", "coordinates": l["coords"]}, {"id": f"pb2002:cf{k}", "n": "Cinturón de Fuego del Pacífico", "st": "cinturon_fuego", "p": "",
                                                                                   "x": f"{nombre} · {TIPO_LIMITE[st]}"}, 1))
    return out


def _distancia_km(lon1, lat1, lon2, lat2):
    import math
    p = math.pi / 180
    h = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, h)))


def _campo(p, *claves):
    bajas = {k.lower(): v for k, v in p.items()}
    for c in claves:
        v = bajas.get(c.lower())
        if v not in (None, "", " "):
            return v
    return None


def volcanes_fuente():
    """Volcanes del Holoceno (últimos ~12,000 años). 1) Programa Global de Vulcanismo del Smithsonian (WFS, se cita
    como pide su página); 2) respaldo: base de ubicaciones de volcanes de NOAA NCEI (dominio público, derivada de GVP)."""
    gvp = ("https://webservices.volcano.si.edu/geoserver/GVP-VOTW/ows?service=WFS&version=2.0.0&request=GetFeature"
           "&typeName=GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes&outputFormat=application%2Fjson")
    try:
        fs = json.loads(get(gvp, timeout=120, intentos=2))["features"]
        if len(fs) > 500:
            return "gvp", fs
    except Exception as e:  # noqa: BLE001
        print(f"   GVP no respondió ({e}); se usa NOAA NCEI")
    d = json.loads(get("https://www.ngdc.noaa.gov/hazel/hazard-service/api/v1/volcanolocs?itemsPerPage=5000", timeout=120, intentos=2))
    fs = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [x["longitude"], x["latitude"]]}, "properties": x}
          for x in d.get("items", []) if x.get("latitude") is not None]
    return "noaa", fs


# Tipo de roca principal de Smithsonian (Major_Rock_Type) en español; sirve también para estimar el magma en la ficha.
ROCAS = {"andesite / basaltic andesite": "andesita", "basalt / picro-basalt": "basalto", "dacite": "dacita", "rhyolite": "riolita",
         "trachyandesite / basaltic trachyandesite": "traquiandesita", "trachybasalt / tephrite basanite": "traquibasalto",
         "trachyte / trachydacite": "traquita", "phonolite": "fonolita", "foidite": "foidita", "phono-tephrite /  tephri-phonolite": "fonotefrita",
         "tephrite basanite / trachybasalt": "basanita"}


def _roca(p):
    r = str(_campo(p, "Major_Rock_Type") or "").strip()
    return ROCAS.get(r.lower(), r.lower()) if r else ""


def volcanes_pleistoceno():
    """Volcanes sin erupciones conocidas en el Holoceno (Pleistoceno, ~12,000 a 2.6 millones de años) del Smithsonian."""
    url = ("https://webservices.volcano.si.edu/geoserver/GVP-VOTW/ows?service=WFS&version=2.0.0&request=GetFeature"
           "&typeName=GVP-VOTW:Smithsonian_VOTW_Pleistocene_Volcanoes&outputFormat=application%2Fjson")
    try:
        fs = json.loads(get(url, timeout=120, intentos=2))["features"]
    except Exception as e:  # noqa: BLE001
        print(f"   volcanes del Pleistoceno: sin respuesta ({e})")
        return []
    out = []
    for f in fs:
        g, p = f.get("geometry"), f["properties"]
        if not g or g.get("type") != "Point":
            continue
        alt = _campo(p, "Elevation")
        out.append(feat(punto(*g["coordinates"][:2]), {"id": f"gvp:{p.get('Volcano_Number')}", "n": p.get("Volcano_Name") or "Volcán", "st": "volcanes_inactivos", "p": "",
                                                      "x": " · ".join(str(v) for v in (p.get("Country") or "", p.get("Primary_Volcano_Type") or "",
                                                                                     "sin erupciones conocidas en ~12,000 años", f"{int(float(alt))} m" if alt not in (None, "") else "") if v)}, 5))
    print(f"   volcanes del Pleistoceno (inactivos): {len(out)}")
    return out


def lista_volcanes(feats, destino=None):
    """Lista compacta [nombre, lon, lat] de los volcanes del Holoceno para el evaluador de inmuebles (inmuebles.html),
    que calcula la cercanía en el navegador sin descargar la capa completa."""
    filas = [[f["properties"]["n"], round(f["geometry"]["coordinates"][0], 3), round(f["geometry"]["coordinates"][1], 3)] for f in feats]
    destino = destino or os.path.join(SALIDA, "volcanes_lista.json")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump({"fuente": "Smithsonian GVP / NOAA NCEI", "volcanes": filas}, fh, ensure_ascii=False, separators=(",", ":"))
    return len(filas)


def volcanes():
    origen, fs = volcanes_fuente()
    anillo = [(l["coords"][len(l["coords"]) // 2], l["coords"]) for l in _limites_pb2002() if l["cf"]]
    puntos_anillo = [c for _, cs in anillo for c in cs[::3]]
    out = []
    for i, f in enumerate(fs):
        g = f.get("geometry")
        if not g or g.get("type") != "Point":
            continue
        lon, lat = g["coordinates"][:2]
        p = f["properties"]
        nombre = _campo(p, "Volcano_Name", "name") or "Volcán"
        pais = _campo(p, "Country", "country") or ""
        tipo = _campo(p, "Primary_Volcano_Type", "morphology") or ""
        ultima = _campo(p, "Last_Eruption_Year", "timeErupt", "lastEruption") or ""
        if isinstance(ultima, (int, float)) or str(ultima).lstrip("-").isdigit():
            ultima = f"{-int(ultima)} a. C." if int(ultima) < 0 else str(int(ultima))
        alt = _campo(p, "Elevation", "elevation")
        num = _campo(p, "Volcano_Number", "volcanoNumber", "num", "id") or i
        cf = any(_distancia_km(lon, lat, c[0], c[1]) < 450 for c in puntos_anillo if abs(c[1] - lat) < 6)
        out.append(feat(punto(lon, lat), {"id": f"{origen}:{num}", "n": nombre, "st": "volcanes_cinturon" if cf else "volcanes", "p": "",
                                          "x": " · ".join(str(v) for v in (pais, tipo, f"última erupción: {ultima}" if ultima else "",
                                                                             f"{int(float(alt))} m" if alt not in (None, "") else "",
                                                                             f"roca: {_roca(p)}" if _roca(p) else "") if v)}, 3))
    print(f"   volcanes ({origen}): {len(out)}, en el Cinturón de Fuego: {sum(1 for f in out if f['properties']['st'] == 'volcanes_cinturon')}")
    lista_volcanes(out)
    return out + (volcanes_pleistoceno() if origen == "gvp" else [])


def aeropuertos():
    tipos = {"large_airport": ("aeropuerto_internacional", 3), "medium_airport": ("aeropuerto_regional", 6),
             "small_airport": ("aerodromo", 9), "heliport": ("helipuerto", 11)}
    texto = get("https://davidmegginson.github.io/ourairports-data/airports.csv").decode("utf-8")
    out = []
    for r in csv.DictReader(io.StringIO(texto)):
        if r["type"] not in tipos:
            continue
        st, z = tipos[r["type"]]
        out.append(feat(punto(r["longitude_deg"], r["latitude_deg"]),
                        {"id": f"ourairports:{r['ident']}", "n": r["name"], "st": st, "p": iso3(r["iso_country"]), "x": r.get("iata_code") or ""}, z))
    return out


def puertos():
    texto = get("https://msi.nga.mil/api/publications/download?type=view&key=16920959/SFH00000/UpdatedPub150.csv").decode("utf-8-sig")
    filas = list(csv.DictReader(io.StringIO(texto)))
    cols = {k.lower(): k for k in filas[0]}
    col = lambda *op: next((cols[c] for c in cols if all(o in c for o in op)), None)  # noqa: E731
    c_nom, c_tam, c_lat, c_lon = col("main port name") or col("port name"), col("harbor size"), col("latitude"), col("longitude")
    c_pais = col("country code") or col("country")
    tam = {"l": ("puerto_grande", 2), "large": ("puerto_grande", 2), "m": ("puerto_mediano", 5), "medium": ("puerto_mediano", 5)}
    pa = Paises()
    out = []
    for r in filas:
        try:
            lat, lon = float(r[c_lat]), float(r[c_lon])
        except (TypeError, ValueError):
            continue
        st, z = tam.get((r.get(c_tam) or "").strip().lower(), ("puerto_pequeno", 8))
        out.append(feat(punto(lon, lat), {"id": f"wpi:{len(out)}", "n": (r.get(c_nom) or "").title(), "st": st, "p": pa.de(lon, lat), "x": r.get(c_pais) or ""}, z))
    return out


def centrales():
    combustibles = {"solar": "solar", "hydro": "hidro", "wind": "eolica", "gas": "gas", "coal": "carbon", "oil": "petroleo",
                    "petcoke": "petroleo", "biomass": "biomasa", "waste": "residuos", "nuclear": "nuclear",
                    "geothermal": "geotermica", "storage": "almacenamiento"}
    z = zipfile.ZipFile(io.BytesIO(get("https://wri-dataportal-prod.s3.amazonaws.com/manual/global_power_plant_database_v_1_3.zip")))
    nombre = next(n for n in z.namelist() if n.endswith(".csv") and "global_power_plant_database" in n)
    out = []
    for r in csv.DictReader(io.TextIOWrapper(z.open(nombre), encoding="utf-8")):
        comb = combustibles.get((r["primary_fuel"] or "").lower(), "otros")
        mw = float(r["capacity_mw"] or 0)
        out.append(feat(punto(r["longitude"], r["latitude"]),
                        {"id": f"gppd:{r['gppd_idnr']}", "n": r["name"], "st": f"central_{comb}", "p": r["country"], "x": round(mw)},
                        3 if mw >= 500 else 5 if mw >= 100 else 7))
    return out


# ------------------------------------------------------------ cables submarinos (TeleGeography)
# Archivos GeoJSON públicos del Submarine Cable Map (sin clave). Licencia CC BY-NC-SA 3.0: uso no
# comercial, con atribución a TeleGeography; las rutas son esquemáticas, no el trazado exacto.
TELEGEOGRAPHY = "https://www.submarinecablemap.com/api/v3"


def _redondear(coords):
    if coords and isinstance(coords[0], (int, float)):
        return [round(float(coords[0]), 4), round(float(coords[1]), 4)]
    return [_redondear(c) for c in coords]


def cables_de_geojson(cables, aterrizajes):
    """GeoJSON de TeleGeography → features de la familia (líneas de cables y puntos de aterrizaje)."""
    out = []
    for f in cables.get("features", []):
        g, pr = f.get("geometry") or {}, f.get("properties") or {}
        if g.get("type") not in ("LineString", "MultiLineString") or not pr.get("id"):
            continue
        out.append(feat({"type": g["type"], "coordinates": _redondear(g["coordinates"])},
                        {"id": f"tgc:{pr['id']}", "n": pr.get("name") or pr["id"], "st": "cables_submarinos", "p": "", "x": ""}, 0))
    for f in aterrizajes.get("features", []):
        g, pr = f.get("geometry") or {}, f.get("properties") or {}
        if g.get("type") != "Point" or not pr.get("id"):
            continue
        lon, lat = g["coordinates"][:2]
        out.append(feat(punto(lon, lat), {"id": f"tgl:{pr['id']}", "n": pr.get("name") or pr["id"], "st": "aterrizajes_cable", "p": "", "x": ""}, 4))
    return out


RUTAS_MARITIMAS = "https://raw.githubusercontent.com/newzealandpaul/Shipping-Lanes/main/data/Shipping_Lanes_v1.geojson"
TIPO_RUTA = {"Major": ("rutas_principales", 0), "Middle": ("rutas_secundarias", 2), "Minor": ("rutas_menores", 3)}


def rutas_de_geojson(fc):
    """Global Shipping Lanes (Benden, 2022; CC BY 4.0, trazadas del mapa de océanos de la CIA de 2012) → un tramo por línea."""
    out = []
    for f in fc.get("features", []):
        g, pr = f.get("geometry") or {}, f.get("properties") or {}
        st, z = TIPO_RUTA.get(pr.get("Type"), ("rutas_menores", 3))
        partes = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", []) if g.get("type") == "MultiLineString" else []
        for i, coords in enumerate(partes):
            if len(coords) < 2:
                continue
            out.append(feat({"type": "LineString", "coordinates": _redondear(coords)},
                            {"id": f"ruta:{pr.get('Type', '')}:{i}", "n": {"rutas_principales": "Ruta marítima principal", "rutas_secundarias": "Ruta marítima secundaria"}.get(st, "Ruta marítima menor"),
                             "st": st, "p": "", "x": "Trazo de referencia del mapa de océanos de la CIA (2012), no la derrota exacta de cada barco"}, z))
    return out


def rutas_maritimas():
    return rutas_de_geojson(json.loads(get(RUTAS_MARITIMAS)))


def cables():
    c = json.loads(get(f"{TELEGEOGRAPHY}/cable/cable-geo.json", timeout=120))
    a = json.loads(get(f"{TELEGEOGRAPHY}/landing-point/landing-point-geo.json", timeout=120))
    return cables_de_geojson(c, a)


# Sustituto comercial de TeleGeography: los cables que la comunidad de OpenStreetMap trazó sobre el fondo marino
# (ODbL, uso comercial con atribución). Menos cables que TeleGeography y sin puntos de aterrizaje, pero con su trazo
# real donde existe. En la versión de pago se muestra en lugar de «cables» (sustituye en config/capas.json).
CABLES_OSM = ['way["communication"="line"]["location"~"underwater"]', 'way["communication"="line"]["submarine"="yes"]',
              'way["telecom"="line"]["location"~"underwater"]']


def cables_osm_de(elementos, pais_de=lambda lon, lat: ""):
    """Ways de Overpass (out geom) → líneas de la familia cables_osm."""
    out = []
    for el in elementos:
        geom = _linea_osm(el)
        if not geom:
            continue
        t = el.get("tags", {})
        lon, lat = geom["coordinates"][len(geom["coordinates"]) // 2]
        out.append(feat(geom, {"id": f"osm:w{el['id']}", "n": t.get("name:es") or t.get("name") or "Cable submarino sin nombre en OSM",
                               "st": "cables_submarinos_osm", "p": pais_de(lon, lat), "x": t.get("operator", "")}, 0 if t.get("name") else 3))
    return out


def cables_osm():
    pa = Paises()
    return cables_osm_de(overpass(CABLES_OSM, "cables_osm", salida="geom"), pa.de)


# ------------------------------------------------------------ cámaras públicas (lista curada)
def enlace_responde(url, robots=None, abrir=None):
    """'ok' si la página responde (< 400) y robots.txt lo permite; si no, el motivo. Sin reintentos."""
    import urllib.robotparser
    p = urllib.parse.urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        texto = robots(url) if robots else get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=20, intentos=1).decode("utf-8", "replace")
        rp.parse(texto.splitlines())
    except Exception:  # noqa: BLE001  sin robots.txt: sin reglas
        rp.parse([])
    if not rp.can_fetch("Geopolitica-monitor", url):
        return "robots.txt no permite revisarlo"
    try:
        (abrir or (lambda u: get(u, timeout=30, intentos=1)))(url)
        return "ok"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


def robots_permite(url, robots=None):
    import urllib.robotparser
    p = urllib.parse.urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        texto = robots(url) if robots else get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=20, intentos=1).decode("utf-8", "replace")
        rp.parse(texto.splitlines())
    except Exception:  # noqa: BLE001
        rp.parse([])
    return rp.can_fetch("Geopolitica-monitor", url)


# Cámaras de carretera publicadas como datos abiertos (sin clave). Las imágenes NO se descargan: la ficha
# las enlaza desde el servidor del operador, con su atribución.
DIGITRAFFIC = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
DIGITRAFFIC_IMG = "https://weathercam.digitraffic.fi/{}.jpg"
CALTRANS = "https://cwwp2.dot.ca.gov/data/d{d}/cctv/cctvStatusD{d:02d}.json"
NYC_DOT = "https://webcams.nyctmc.org/api/cameras"
CAM_FUENTES = {}  # fuente -> "ok (n)" o el error, para el manifiesto
# Comprobadas el 2026-10-22 (responden sin llave; robots.txt ausente o permite).
SINGAPUR = "https://api.data.gov.sg/v1/transport/traffic-images"  # Singapore Open Data Licence
HONG_KONG = "https://static.data.gov.hk/td/traffic-snapshot-images/code/Traffic_Camera_Locations_En.xml"  # términos de DATA.GOV.HK
NUEVA_ZELANDA = "https://www.trafficnz.info/service/traffic/rest/4/cameras/all"  # NZ Transport Agency (Waka Kotahi)
ISLANDIA = "https://gagnaveita.vegagerdin.is/api/vefmyndavelar2014_1"  # Vegagerðin (Administración de Carreteras de Islandia)


def camaras_digitraffic(d):
    """GeoJSON de estaciones de Digitraffic → puntos con hasta 4 imágenes (una por dirección)."""
    out = []
    for f in d.get("features", []):
        pr, g = f.get("properties") or {}, f.get("geometry") or {}
        coords = g.get("coordinates") or []
        presets = [x["id"] for x in pr.get("presets", []) if x.get("id") and x.get("inCollection", True)]
        if len(coords) < 2 or not presets or pr.get("collectionStatus", "GATHERING") != "GATHERING":
            continue
        out.append(feat(punto(coords[0], coords[1]), {
            "id": f"dt:{pr.get('id') or f.get('id')}", "n": (pr.get("name") or "").replace("_", " "), "st": "trafico", "p": "FIN",
            "x": "https://www.digitraffic.fi/en/road-traffic/", "o": "Fintraffic / digitraffic.fi", "t": "organismo_publico",
            "imgs": [DIGITRAFFIC_IMG.format(x) for x in presets[:4]], "lic": "CC BY 4.0", "nota": "Cámara de clima y tráfico en carretera."}, 5))
    return out


def camaras_caltrans(d):
    """cctvStatusDxx.json de Caltrans → puntos de cámaras en servicio con su imagen fija actual."""
    out = []
    for item in d.get("data", []):
        c = item.get("cctv") or {}
        loc = c.get("location") or {}
        img = ((c.get("imageData") or {}).get("static") or {}).get("currentImageURL") or ""
        try:
            lon, lat = float(loc["longitude"]), float(loc["latitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if str(c.get("inService", "true")).lower() != "true" or not img.startswith("https://"):
            continue
        nombre = " · ".join(x for x in (loc.get("route"), loc.get("locationName") or loc.get("nearbyPlace")) if x)
        out.append(feat(punto(lon, lat), {
            "id": f"ct:{loc.get('district', '')}-{c.get('index', len(out))}", "n": nombre or "Cámara de Caltrans", "st": "trafico", "p": "USA",
            "x": "https://quickmap.dot.ca.gov/", "o": "Caltrans (Departamento de Transporte de California)", "t": "organismo_publico",
            "imgs": [img], "lic": "Datos públicos de Caltrans", "nota": "Cámara de tráfico en carretera estatal."}, 5))
    return out


def camaras_nyc(lista):
    """Lista de cámaras de NYC DOT → puntos de las cámaras en línea con su imagen fija (se renueva cada pocos segundos)."""
    out = []
    for c in lista if isinstance(lista, list) else []:
        img = str(c.get("imageUrl") or "")
        try:
            lon, lat = float(c["longitude"]), float(c["latitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if str(c.get("isOnline", "true")).lower() != "true" or not img.startswith("https://"):
            continue
        out.append(feat(punto(lon, lat), {
            "id": f"ny:{c.get('id') or len(out)}", "n": c.get("name") or "Cámara de NYC DOT", "st": "trafico", "p": "USA",
            "x": "https://webcams.nyctmc.org/", "o": "NYC DOT (Departamento de Transporte de Nueva York)", "t": "organismo_publico",
            "imgs": [img], "lic": "Información pública de NYC DOT", "lugar": c.get("area") or "", "nota": "Cámara de tráfico de la ciudad de Nueva York."}, 5))
    return out


def camaras_singapur(d):
    """API de imágenes de tráfico de Singapur (LTA vía data.gov.sg). La URL de la imagen cambia cada ~1 min, así que la
    ficha pide la vigente al abrirse (campo «sg»); aquí solo se guardan la ubicación y el número de cámara."""
    out = []
    for it in (d.get("items") or [])[:1]:
        for c in it.get("cameras") or []:
            loc = c.get("location") or {}
            try:
                lon, lat = float(loc["longitude"]), float(loc["latitude"])
            except (KeyError, TypeError, ValueError):
                continue
            cid = str(c.get("camera_id") or "")
            out.append(feat(punto(lon, lat), {
                "id": f"sg:{cid}", "n": f"Cámara de tráfico {cid} (Singapur)", "st": "trafico", "p": "SGP", "sg": cid,
                "x": "https://beta.data.gov.sg/collections/354/view", "o": "LTA Singapur (data.gov.sg)", "t": "organismo_publico",
                "lic": "Singapore Open Data Licence", "nota": "Imagen de tráfico que se actualiza cada minuto."}, 5))
    return out


def camaras_hong_kong(xml):
    """Lista XML de cámaras del Departamento de Transporte de Hong Kong (imagen fija que se renueva cada ~2 min)."""
    import xml.etree.ElementTree as ET
    raiz = ET.fromstring(xml if isinstance(xml, (bytes, str)) else b"")
    out = []
    for im in raiz.iter("image"):
        t = {e.tag: (e.text or "").strip() for e in im}
        try:
            lon, lat = float(t["longitude"]), float(t["latitude"])
        except (KeyError, ValueError):
            continue
        if not t.get("url", "").startswith("https://"):
            continue
        out.append(feat(punto(lon, lat), {
            "id": f"hk:{t.get('key', len(out))}", "n": t.get("description") or "Cámara de tráfico (Hong Kong)", "st": "trafico", "p": "HKG",
            "x": "https://www.td.gov.hk/en/transport_in_hong_kong/its/its_achievements/closed_circuit_television_images_on_the_internet/index.html",
            "o": "Departamento de Transporte de Hong Kong", "t": "organismo_publico", "imgs": [t["url"]], "lic": "Términos de uso de DATA.GOV.HK",
            "lugar": ", ".join(x for x in (t.get("district"), t.get("region")) if x), "nota": "Cámara de tráfico; la imagen se renueva cada pocos minutos."}, 5))
    return out


def _num(*vals):
    for v in vals:
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


def camaras_nueva_zelanda(d):
    """Cámaras de carretera de NZTA (trafficnz.info). La URL de la imagen viene relativa al sitio."""
    out = []
    for c in ((d.get("response") or {}).get("camera") or []):
        lat, lon = _num(c.get("latitude"), c.get("lat")), _num(c.get("longitude"), c.get("lon"))
        img = str(c.get("imageUrl") or "")
        if lat is None or lon is None or not img:
            continue
        if img.startswith("/"):
            img = "https://www.trafficnz.info" + img
        if not img.startswith("https://") or str(c.get("offline", "false")).lower() == "true":
            continue
        out.append(feat(punto(lon, lat), {
            "id": f"nz:{c.get('id', len(out))}", "n": c.get("description") or c.get("name") or "Cámara de carretera (Nueva Zelanda)", "st": "trafico",
            "p": "NZL", "x": "https://www.journeys.nzta.govt.nz/traffic-cameras", "o": "NZ Transport Agency Waka Kotahi", "t": "organismo_publico",
            "imgs": [img], "lic": "Datos públicos de NZTA", "lugar": " · ".join(x for x in (c.get("highway"), (c.get("journeyLeg") or {}).get("name")) if x),
            "nota": "Cámara de carretera."}, 5))
    return out


def camaras_islandia(lista):
    """Cámaras de carretera de Vegagerðin: una fila por vista; se agrupan por estación (hasta 4 vistas)."""
    por = {}
    for c in lista if isinstance(lista, list) else []:
        lat, lon, img = _num(c.get("Breidd")), _num(c.get("Lengd")), str(c.get("Slod") or "")
        if lat is None or lon is None or not img.startswith("https://"):
            continue
        k = c.get("Maelist_nr") or c.get("Myndavel")
        e = por.setdefault(k, {"lat": lat, "lon": lon, "n": c.get("Myndavel") or "Cámara de carretera", "via": c.get("Vegheiti") or "", "imgs": []})
        if len(e["imgs"]) < 4:
            e["imgs"].append(img)
    return [feat(punto(e["lon"], e["lat"]), {
        "id": f"is:{k}", "n": f"{e['n']} (Islandia)", "st": "trafico", "p": "ISL", "x": "https://umferdin.is/", "o": "Vegagerðin (Carreteras de Islandia)",
        "t": "organismo_publico", "imgs": e["imgs"], "lic": "Datos públicos de Vegagerðin", "lugar": e["via"], "nota": "Cámara de clima y tráfico en carretera."}, 5)
        for k, e in por.items()]


def leer_json_aceptando(url):
    """JSON de servicios que responden XML salvo que se pida JSON en Accept (trafficnz.info)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


# Plataforma «511» (misma API en varias provincias y estados): llave gratuita al registrarse en cada sitio.
# secreto → (URL base, país, nombre del operador, página pública)
CAM_511 = {
    "CAM_511_ON": ("https://511on.ca", "CAN", "Ontario 511 (Ministerio de Transporte de Ontario)"),
    "CAM_511_AB": ("https://511.alberta.ca", "CAN", "511 Alberta (Gobierno de Alberta)"),
    "CAM_511_NY": ("https://511ny.org", "USA", "511NY (Departamento de Transporte de Nueva York)"),
    "CAM_511_AZ": ("https://www.az511.gov", "USA", "AZ511 (Departamento de Transporte de Arizona)"),
    "CAM_511_NV": ("https://www.nvroads.com", "USA", "NVRoads (Departamento de Transporte de Nevada)"),
    "CAM_511_GA": ("https://511ga.org", "USA", "511GA (Departamento de Transporte de Georgia)"),
}


def camaras_511(lista, base, pais, operador, prefijo):
    """Respuesta de /api/v2/get/cameras de la plataforma 511 → puntos con hasta 4 vistas."""
    out = []
    for c in lista if isinstance(lista, list) else []:
        lat, lon = _num(c.get("Latitude")), _num(c.get("Longitude"))
        if lat is None or lon is None:
            continue
        vistas = [v.get("Url") for v in (c.get("Views") or []) if str(v.get("Status", "Enabled")).lower() != "disabled"] or [c.get("Url")]
        imgs = [u for u in vistas if str(u or "").startswith("https://")][:4]
        if not imgs:
            continue
        out.append(feat(punto(lon, lat), {
            "id": f"{prefijo}:{c.get('Id') or c.get('ID') or len(out)}", "n": c.get("Location") or c.get("Name") or c.get("Roadway") or "Cámara de tráfico",
            "st": "trafico", "p": pais, "x": base + "/", "o": operador, "t": "organismo_publico", "imgs": imgs,
            "lic": "Datos públicos con llave gratuita del operador", "lugar": " · ".join(x for x in (c.get("Roadway"), c.get("Direction")) if x),
            "nota": "Cámara de tráfico en carretera."}, 5))
    return out


def camaras_wsdot(lista):
    """Cámaras del Departamento de Transporte de Washington (AccessCode gratuito)."""
    out = []
    for c in lista if isinstance(lista, list) else []:
        loc = c.get("CameraLocation") or {}
        lat, lon, img = _num(loc.get("Latitude")), _num(loc.get("Longitude")), str(c.get("ImageURL") or "")
        if lat is None or lon is None or not img.startswith("https://") or c.get("IsActive") is False:
            continue
        out.append(feat(punto(lon, lat), {
            "id": f"wa:{c.get('CameraID', len(out))}", "n": c.get("Title") or loc.get("Description") or "Cámara de WSDOT", "st": "trafico", "p": "USA",
            "x": "https://wsdot.com/travel/real-time/map/", "o": "WSDOT (Departamento de Transporte de Washington)", "t": "organismo_publico",
            "imgs": [img], "lic": "Datos públicos de WSDOT", "lugar": loc.get("RoadName") or "", "nota": "Cámara de tráfico en carretera."}, 5))
    return out


def camaras_windy(d):
    """Windy: reproductor oficial devuelto por la API; no guardar imágenes con token temporal."""
    import camaras_mundo as M
    out = []
    for w in d.get("webcams") or []:
        loc = w.get("location") or {}
        lat, lon = _num(loc.get("latitude")), _num(loc.get("longitude"))
        if lat is None or lon is None or w.get("status") == "inactive":
            continue
        player = w.get("player") or {}
        # Priorizar la secuencia del día; es un timelapse, nunca etiquetarlo como directo.
        url = M.url_publica(player.get("day"), ["webcams.windy.com", "embed.windy.com"])
        if url and not urllib.parse.urlsplit(url).path.startswith(("/webcams/public/embed/", "/embed/")):
            url = ""
        out.append(feat(punto(lon, lat), {
            "id": f"wy:{w.get('webcamId')}", "n": w.get("title") or "Webcam", "st": "turismo", "p": (loc.get("country_code") or "").upper(),
            "x": f"https://www.windy.com/webcams/{w.get('webcamId')}", "o": "Windy Webcams", "t": "operador_turistico",
            **({"embed": url, "embed_tipo": "windy", "modo": "timelapse"} if url else {}),
            "lic_url": "https://api.windy.com/webcams/terms",
            "lugar": ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x),
            "nota": "Webcams provided by Windy.com. El reproductor muestra una secuencia de imágenes; no equivale a video continuo." if url else "Webcam publicada en Windy; vista previa no disponible en la respuesta del operador."}, 4))
    return out


def camaras_con_llave():
    """Fuentes que piden llave gratuita: cada una se usa solo si su secreto existe."""
    out = []
    for sec, (base, pais, operador) in CAM_511.items():
        llave = os.environ.get(sec, "").strip()
        if not llave:  # no se reporta: hoy solo se usan WSDOT y Windy (docs/CAMARAS.md)
            continue
        out += _fuente_camaras(sec.lower(), [f"{base}/api/v2/get/cameras?key={urllib.parse.quote(llave)}&format=json"],
                               lambda d, b=base, p=pais, o=operador, s=sec: camaras_511(d, b, p, o, s[-2:].lower()), leer=leer_json_aceptando)
    if os.environ.get("WSDOT_ACCESS_CODE", "").strip():
        u = "https://wsdot.wa.gov/Traffic/api/HighwayCameras/HighwayCamerasREST.svc/GetCamerasAsJson?AccessCode=" + urllib.parse.quote(os.environ["WSDOT_ACCESS_CODE"].strip())
        out += _fuente_camaras("wsdot", [u], camaras_wsdot, leer=leer_json_aceptando)
    else:
        CAM_FUENTES["wsdot"] = "sin llave"
    llave = os.environ.get("WINDY_WEBCAMS_KEY", "").strip()
    if llave:
        def leer_windy(u):
            req = urllib.request.Request(u, headers={"User-Agent": UA, "x-windy-api-key": llave, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        urls = [f"https://api.windy.com/webcams/api/v3/webcams?limit=50&offset={o}&include=location" for o in range(0, 1000, 50)]
        out += _fuente_camaras("windy", urls, camaras_windy, leer=leer_windy)
    else:
        CAM_FUENTES["windy"] = "sin llave"
    return out


def get_json_gzip(url):
    """JSON con Accept-Encoding: gzip (Digitraffic lo pide) e identificación del cliente."""
    import gzip
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip", "Digitraffic-User": "Geopolitica-monitor"})
    with urllib.request.urlopen(req, timeout=60) as r:
        datos = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or datos[:2] == b"\x1f\x8b":
            datos = gzip.decompress(datos)
    return json.loads(datos)


def _fuente_camaras(nombre, urls, parser, leer=None):
    """Lee cada URL de una fuente; una URL caída no detiene las demás ni la capa."""
    feats, errores = [], []
    for u in urls:
        try:
            if not robots_permite(u):
                raise PermissionError("robots.txt no lo permite")
            feats += parser((leer or get_json_gzip)(u))
        except Exception as e:  # noqa: BLE001
            errores.append(type(e).__name__)  # sin la consulta: puede llevar una llave
    CAM_FUENTES[nombre] = (f"ok ({len(feats)})" if feats else "error") + (f"; fallaron {len(errores)} de {len(urls)}: {errores[0]}" if errores else "")
    print(f"   cámaras {nombre}: {CAM_FUENTES[nombre]}")
    return feats


def camaras_webcams_mx():
    """Webcams de México por su API pública de WordPress; el id del video de YouTube sale de la página de cada cámara."""
    import webcams_mx as W
    try:
        cats = {c["id"]: c["slug"] for c in W.leer_json(get(W.API + "webcam_category?per_page=100&_fields=id,slug", timeout=60))}
        posts, pag = [], 1
        while pag <= 5:
            lote = W.leer_json(get(W.API + f"webcammx?per_page=100&page={pag}&_fields=id,link,title,webcam_category,cmb2", timeout=60))
            posts += lote
            if len(lote) < 100:
                break
            pag += 1

        # Dos conexiones como máximo y una nueva solicitud por segundo. El catálogo completo
        # queda disponible aunque una página de video no responda dentro del presupuesto.
        import concurrent.futures
        import threading
        limite = time.monotonic() + 480
        turno = threading.Lock()
        fallos = []
        anteriores = {}
        ruta_anterior = os.path.join(SALIDA, "camaras.geojson")
        if os.path.exists(ruta_anterior):
            try:
                for f in json.load(open(ruta_anterior, encoding="utf-8")).get("features", []):
                    p = f.get("properties") or {}
                    if p.get("id", "").startswith("wdm:") and p.get("yt"):
                        anteriores[p.get("x")] = p["yt"]
            except (ValueError, OSError):
                pass
        def consultar_yt(url):
            if time.monotonic() >= limite:
                fallos.append(url)
                return anteriores.get(url, "")
            with turno:
                if time.monotonic() >= limite:
                    fallos.append(url)
                    return anteriores.get(url, "")
                time.sleep(1)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    return W.youtube_de(r.read(2 * 1024 * 1024).decode("utf-8", "replace"))
            except Exception:  # noqa: BLE001
                fallos.append(url)
                return anteriores.get(url, "")
        urls = list(dict.fromkeys(p.get("link", "") for p in posts if p.get("link")))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            videos = dict(zip(urls, ex.map(consultar_yt, urls)))
        cams = W.camaras(posts, cats, lambda url: videos.get(url, ""))
        CAM_FUENTES["webcams_mx"] = f"ok ({len(cams)}, {sum(1 for c in cams if c['yt'])} con video)" + (f"; fallaron {len(fallos)} páginas de video" if fallos else "")
    except Exception as e:  # noqa: BLE001
        CAM_FUENTES["webcams_mx"] = f"error: {type(e).__name__}"
        return []
    print(f"   cámaras webcams_mx: {CAM_FUENTES['webcams_mx']}")
    return [feat(punto(c["lon"], c["lat"]), {"id": c["id"], "n": c["n"], "st": c["st"], "p": "MEX", "x": c["url"], "o": "Webcams de México",
                 "t": "operador_turistico", "yt": c["yt"], "lugar": ", ".join(x for x in (c["ciudad"], c["estado"]) if x),
                 "nota": f"Transmisión en vivo{' desde ' + c['host'] if c['host'] else ''}."}, 3) for c in cams]


def camaras(revisar=enlace_responde, externas=True):
    cfg = json.load(open(os.path.join(ROOT, "config", "camaras.json"), encoding="utf-8"))
    hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    revisados = {}
    out = []
    for c in cfg["camaras"]:
        if c["url"] not in revisados:
            revisados[c["url"]] = revisar(c["url"])
        estado = revisados[c["url"]]
        out.append(feat(punto(c["lon"], c["lat"]), {
            "id": f"cam:{c['id']}", "n": c["nombre"], "st": c["subtipo"], "p": c.get("pais_iso3", ""), "x": c["url"],
            "o": c["operador"], "t": c["tipo_operador"], "nota": c.get("nota", ""),
            "v": f"{estado} ({hoy})", **({"aprox": 1} if "Ubicación aproximada" in c.get("nota", "") else {})}, 1))
    CAM_FUENTES["curadas"] = f"ok ({len(out)})"
    if externas:
        import camaras_mundo
        out = camaras_mundo.ampliar(sys.modules[__name__], out)
    return out


def camaras_youtube():
    """Cámaras en vivo de todo el mundo en YouTube (tools/capas/youtube_vivo.py); solo con el secreto YOUTUBE_API_KEY."""
    llave = os.environ.get("YOUTUBE_API_KEY", "")
    if not llave:
        CAM_FUENTES["youtube"] = "sin llave (secreto YOUTUBE_API_KEY)"
        return []
    import youtube_vivo as Y
    try:
        import camaras_mundo as M
        regiones = json.load(open(os.path.join(ROOT, "config", "camaras_regiones.json"), encoding="utf-8"))
        ciudades = Y.Ciudades(json.load(open(os.path.join(ROOT, "config", "ciudades.json"), encoding="utf-8"))["ciudades"], regiones["aliases_ciudades"])
        # Reservar 16 de las 40 búsquedas para las regiones solicitadas; rotar el resto.
        hoy = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        dia = datetime.now(timezone.utc).toordinal()
        rotadas = Y.BUSQUEDAS[dia % len(Y.BUSQUEDAS):] + Y.BUSQUEDAS[:dia % len(Y.BUSQUEDAS)]
        consultas_plan = list(dict.fromkeys(regiones["consultas_prioritarias"] + rotadas))[:40]
        ruta = os.path.join(SALIDA, "camaras_cache", "youtube_consultas.json")
        estado = json.load(open(ruta, encoding="utf-8")) if os.path.exists(ruta) else {}
        prev_path = os.path.join(SALIDA, "camaras_cache", "youtube.json")
        previo = json.load(open(prev_path, encoding="utf-8")) if os.path.exists(prev_path) else {}
        if not estado and str(previo.get("actualizado_utc", "")).startswith(hoy):
            # Migración: las búsquedas antiguas ya se hicieron hoy; no volver a cobrarlas.
            estado = {q: hoy for q in Y.BUSQUEDAS}
        disponibles = max(0, Y.BUSQUEDAS_MAX - sum(fecha == hoy for fecha in estado.values()))
        consultas_plan = [q for q in consultas_plan if estado.get(q) != hoy][:disponibles]
        ids = [f["properties"].get("yt") for f in previo.get("features", []) if f.get("properties", {}).get("yt")]
        try:
            cams = Y.camaras(llave, ciudades, busquedas=consultas_plan, ids_previos=ids, consultas=estado, hoy=hoy)
        finally:
            M.guardar(ruta, estado)
    except Exception as e:  # noqa: BLE001
        CAM_FUENTES["youtube"] = f"error: {type(e).__name__}"
        return []
    CAM_FUENTES["youtube"] = f"ok ({len(cams)}, {sum(1 for c in cams if not c['aprox'])} con ubicación del canal)" + (f"; fallaron {Y.ERRORES} búsquedas" if getattr(Y, "ERRORES", 0) else "")
    print(f"   cámaras youtube: {CAM_FUENTES['youtube']}")
    return [feat(punto(c["lon"], c["lat"]), {"id": f"yt:{c['id']}", "n": c["titulo"], "st": c["st"], "p": c["pais"], "x": f"https://www.youtube.com/watch?v={c['id']}",
                 "o": "Canal de YouTube", "t": "canal_youtube", "yt": c["id"], "canal": c["canal_url"], "lugar": c["lugar"], "aprox": 1 if c["aprox"] else 0,
                 "nota": "Ubicación aproximada: sale del nombre de la ciudad en el título." if c["aprox"] else "Ubicación publicada por el canal."}, 2) for c in cams]


# Familias con índice de búsqueda por nombre (Organizaciones → «Buscar»): buscar_<familia>.json con
# [nombre, subtipo, país, lon, lat, id, detalle]. Las familias en GeoJSON se buscan directo en su archivo.
BUSCABLES = {"empresas", "embajadas", "denue_grandes"}


def indice_busqueda(feats):
    filas = []
    for ft in feats:
        p = ft["properties"]
        if p.get("n"):
            lon, lat = _punto_ref(ft)
            filas.append([p["n"], p["st"], p.get("p") or "", round(lon, 5), round(lat, 5), p["id"], str(p.get("x") or "")[:80]])
    return filas


FAMILIAS_GEOJSON = {"camaras", "top_empresas", "conflicto", "religiones", "gobierno_forma", "gobierno_orientacion", "densidad_poblacion",
                    "fiscal_ue", "recaudacion", "sector_primario", "sector_secundario", "sector_terciario", "pagos_cbdc", "pagos_cripto", "pagos_efectivo", "cultivos_pais", "acuicultura_pais", "tasas_bc", "nodos_bitcoin", "inmuebles_pais", "inmuebles_seguimiento"}  # GeoJSON directo, sin tippecanoe


def conflicto():
    """Dominio o disputa de grupos armados no estatales (UCDP, últimos 24 meses, celdas de 1°)."""
    import dominio as D
    if not robots_permite(D.UCDP_PAGINA):
        raise PermissionError("robots.txt de UCDP no permite la descarga")
    ged, candidatos = D.enlaces_ucdp(get(D.UCDP_PAGINA, timeout=60).decode("utf-8", "replace"))
    if not ged and not candidatos:
        raise RuntimeError("no se encontraron enlaces de descarga en la página de UCDP")
    textos = []
    if ged:
        print(f"   UCDP GED: {ged}")
        textos += D.textos_de_zip(get(ged, timeout=600))
    for u in candidatos[-14:]:
        try:
            textos.append(get(u, timeout=300).decode("utf-8", "replace"))
            print(f"   UCDP Candidate: {u}")
        except Exception as e:  # noqa: BLE001
            print(f"   UCDP Candidate {u}: {e}")
    eventos = list(D.leer_eventos(textos, D.desde_ventana()))
    print(f"   {len(eventos)} eventos en la ventana de {D.VENTANA_MESES} meses")
    return D.cobertura_dominio(D.agregar_celdas(eventos))


def religiones():
    """Composición religiosa por país (Pew 2020 vía Our World in Data)."""
    import dominio as D
    if not robots_permite(D.OWID_RELIGION):
        raise PermissionError("robots.txt de Our World in Data no lo permite")
    slugs = D.slugs_religion(get(D.OWID_RELIGION, timeout=60).decode("utf-8", "replace"))
    print(f"   gráficos de OWID: {slugs}")
    por_pais = {}
    for slug in slugs:
        try:
            texto = get(f"https://ourworldindata.org/grapher/{slug}.csv?v=1&csvType=full&useColumnShortNames=false", timeout=60).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"   {slug}: {e}")
            continue
        for iso, cats in D.leer_csv_owid(texto, slug).items():
            for cat, v in cats.items():
                por_pais.setdefault(iso, {}).setdefault(cat, v)
        time.sleep(1)
    if not por_pais:
        raise RuntimeError("OWID no devolvió datos de religión")
    paises = json.load(open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8"))
    return D.features_religion(paises, por_pais)


def _sparql(consulta):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": consulta, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    for i in range(3):
        # Sin plazo no se consulta: en un día de fallas de Wikidata, los reintentos de «empresas» pasaron del límite
        # de 90 min del job y se perdió toda la corrida.
        if queda() < 60:
            raise TimeoutError("plazo interno agotado")
        try:
            with urllib.request.urlopen(req, timeout=min(120, max(10, queda() - 30))) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            print(f"   Wikidata reintento {i + 1}: {e}")
            # 429: Wikidata limita (en sus fallas, a 1 consulta por minuto); se espera más de un minuto.
            time.sleep(max(0, min(65 if getattr(e, "code", None) == 429 else 20 * (i + 1), queda() - 60)))
    raise RuntimeError("Wikidata no respondió")


_GOBIERNOS = None


def _gobiernos():
    """Una sola descarga de Wikidata para las dos capas de gobierno (forma y orientación)."""
    global _GOBIERNOS
    if _GOBIERNOS is None:
        import gobiernos as G
        formas = G.leer_formas(_sparql(G.Q_FORMAS))
        time.sleep(2)
        jefes = G.leer_jefes(_sparql(G.Q_JEFES))
        partidos = {}
        lista = G.partidos_de(jefes)
        for i in range(0, len(lista), 150):
            time.sleep(2)
            partidos.update(G.leer_partidos(_sparql(G.Q_PARTIDOS % " ".join(f"wd:{q}" for q in lista[i:i + 150]))))
        time.sleep(2)
        try:
            instituciones = G.leer_instituciones(_sparql(G.Q_INSTITUCIONES))
        except RuntimeError as e:  # sin instituciones la capa sigue: solo falta ese bloque de la ficha
            print(f"   instituciones: {e}")
            instituciones = {}
        print(f"   Wikidata: {len(formas)} países, {len(jefes)} con jefes, {len(partidos)} partidos, {len(instituciones)} con instituciones")
        paises = json.load(open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8"))
        _GOBIERNOS = G.features_gobierno(paises, formas, jefes, partidos, datetime.now(timezone.utc).strftime("%Y-%m-%d"), instituciones)
    return _GOBIERNOS


def gobierno_forma():
    """Forma de gobierno por país (Wikidata P122)."""
    return _gobiernos()[0]


def gobierno_orientacion():
    """Orientación política del partido que encabeza el gobierno (Wikidata P1387/P1142)."""
    return _gobiernos()[1]


def grupos_criminales():
    """Mafias, cárteles, pandillas y organizaciones terroristas vigentes con sede y países de operación."""
    import grupos as G
    tipo_de = {q: t for q, t in G.CLASES}
    grupos = {}
    for q, _ in G.CLASES:  # una consulta por clase: todas juntas exceden los 60 s del servicio
        try:
            for k, g in G.leer_grupos(_sparql(G.Q_GRUPOS % q), tipo_de).items():
                if k in grupos:
                    grupos[k]["tipos"] |= g["tipos"]; grupos[k]["paises"] |= g["paises"]; grupos[k]["pais_base"] |= g["pais_base"]
                    grupos[k]["sede"] = grupos[k]["sede"] or g["sede"]; grupos[k]["sede_iso"] = grupos[k]["sede_iso"] or g["sede_iso"]
                else:
                    grupos[k] = g
            print(f"   {q}: {len(grupos)} grupos acumulados")
        except Exception as e:  # noqa: BLE001
            print(f"   {q}: {e}")
        time.sleep(2)
    if not grupos:
        raise RuntimeError("Wikidata no devolvió grupos")
    print(f"   Wikidata: {len(grupos)} grupos")
    paises = json.load(open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8"))
    gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))["paises"]
    return G.features_grupos(grupos, G.centroides(paises), lambda iso: (gaz.get(iso) or {}).get("es") or iso, feat, punto)


def lugares_religiosos():
    """Catedrales, mezquitas, templos, sinagogas… con artículo en varias Wikipedias o Patrimonio Mundial."""
    import lugares_religiosos as L
    registros = {}
    for clase in L.CLASES:
        try:
            nuevos = L.leer_clase(_sparql(L.Q_CLASE % (clase[0], clase[3])), clase)
            for q, r in nuevos.items():
                registros.setdefault(q, r)  # la primera clase gana (catedral antes que iglesia)
            print(f"   {clase[1]}: {len(nuevos)}")
        except Exception as e:  # noqa: BLE001
            print(f"   {clase[1]}: {e}")
        time.sleep(2)
    if not registros:
        raise RuntimeError("Wikidata no devolvió lugares religiosos")
    return L.features_lugares(registros, feat, punto)


# El mundo en 8 cajas (sur, oeste, norte, este): una consulta global pesada provoca error 500 en Overpass.
CAJAS = [(-60, -180, 0, 0), (-60, 0, 0, 180), (0, -180, 30, 0), (0, 0, 30, 180),
         (30, -180, 50, 0), (30, 0, 50, 180), (50, -180, 85, 0), (50, 0, 85, 180)]


FALTANTES = {}  # familia -> cajas que no respondieron (se reporta en el manifiesto como "parcial")
# Plazo interno: el job de Actions muere a los 90 min y se perdería todo. Al agotarse el plazo ya no se
# hacen consultas nuevas; lo construido se publica y lo pendiente conserva su versión anterior.
PLAZO = time.time() + 60 * float(os.environ.get("PLAZO_MIN", "70"))
FAMILIAS_OSM = {"actividades", "centros_datos", "embajadas", "recursos", "militar", "presas", "ductos", "farmaceuticas", "petroleo_gas",
                "fronteras", "desaladoras", "cables_osm"}


# Plazo por familia: sin él, una familia lenta (cajas que no responden y se dividen) se come el plazo de las
# siguientes, cuyas cajas grandes ya ni se consultan. Con él, cada una avanza un poco en cada corrida.
PLAZO_FAMILIA = 60 * float(os.environ.get("PLAZO_FAMILIA_MIN", "20"))
HASTA = [PLAZO]  # fin del plazo de la familia en curso (lo fija overpass())
PREVIAS = {}  # familia -> cajas que no respondieron en la corrida anterior (del manifiesto); se consultan primero


def queda():
    return min(PLAZO, HASTA[0]) - time.time()


def _cruza(a, b):
    """¿Se tocan dos cajas (sur, oeste, norte, este)?"""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _overpass_caja(q, intentos=3):
    """Una consulta con espera respetuosa: ante 429 (límite) o 504 (saturación) espera 60-120 s."""
    ultimo = TimeoutError("plazo interno agotado")
    for intento in range(intentos):
        for url in OVERPASS:
            if queda() < 240:
                raise ultimo
            try:
                req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=200) as r:
                    return json.loads(r.read())["elements"]
            except Exception as ex:  # noqa: BLE001
                ultimo = ex
                print(f"   overpass {url} intento {intento + 1}: {ex}")
        if intento + 1 < intentos:
            time.sleep(max(0, min(60 * (intento + 1), queda() - 240)))
    raise ultimo


def dividir(caja):
    """Parte una caja (sur, oeste, norte, este) en 4 cuartos iguales."""
    s_, w, n, e = caja
    ml, mo = (s_ + n) / 2, (w + e) / 2
    return [(s_, w, ml, mo), (s_, mo, ml, e), (ml, w, n, mo), (ml, mo, n, e)]


MAX_DIVISIONES = 3  # una caja de 20°×180° puede llegar a 2.5°×22.5°


def overpass(selectores, familia="", salida="center", cajas=None):
    """selectores: lista como ['nwr["office"="diplomatic"]', 'nwr["amenity"="embassy"]'].
    Se consultan como UNIÓN ( a; b; ) caja por caja y se eliminan duplicados por tipo+id.
    Si una caja no responde (consulta demasiado pesada), se parte en 4 cuartos y se reintenta,
    hasta 2 veces. Lo que siga sin responder se anota en FALTANTES."""
    vistos, out, fallidas = set(), [], []
    previas = PREVIAS.get(familia, [])
    # Primero las cajas que fallaron la vez anterior: así cada corrida completa lo que faltaba antes de repetir lo que ya hay.
    pendientes = [(c, 0) for c in sorted(cajas or CAJAS, key=lambda c: not any(_cruza(c, p) for p in previas))]
    HASTA[0] = time.time() + PLAZO_FAMILIA
    while pendientes:
        caja, nivel = pendientes.pop(0)
        s_, w, n, e = caja
        union = "".join(f"{sel}({s_},{w},{n},{e});" for sel in selectores)
        try:
            # Las cajas divididas son más ligeras: basta un intento por instancia antes de volver a dividir.
            els = _overpass_caja(f"[out:json][timeout:180];({union});out {salida} tags;", intentos=3 if nivel == 0 else 1)
        except Exception as ex:  # noqa: BLE001
            if nivel < MAX_DIVISIONES and not isinstance(ex, TimeoutError):
                print(f"   caja {caja} sin datos ({ex}); se divide en 4")
                pendientes[:0] = [(c, nivel + 1) for c in dividir(caja)]
            else:
                fallidas.append(list(caja))
                print(f"   caja {caja} sin datos: {ex}")
            continue
        for el in els:
            k = (el["type"], el["id"])
            if k not in vistos:
                vistos.add(k)
                out.append(el)
        time.sleep(15)  # cortesía con la API pública
    HASTA[0] = PLAZO
    # Se anotan antes de fallar: así, si la familia sigue con otra fuente (desaladoras usa Wikidata), los objetos
    # de OSM de la corrida anterior se reusan en esas zonas en lugar de perderse.
    if fallidas:
        FALTANTES.setdefault(familia, []).extend(fallidas)
    if not out and fallidas:
        raise RuntimeError("Overpass no respondió en ninguna caja (límite de uso o saturación)")
    return out


def _osm(elementos, subtipo_de, z_de, extra=lambda t: "", pa=None, con_operador=False):
    """con_operador: agrega compañía, país de su sede y si es nacional o extranjera (tools/capas/operadores.py)."""
    import operadores as OP
    out = []
    for el in elementos:
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None:
            continue
        t = el.get("tags", {})
        st = subtipo_de(t)
        if not st:
            continue
        props = {"id": f"osm:{el['type'][0]}{el['id']}", "n": t.get("name:es") or t.get("name") or "",
                 "st": st, "p": pa.de(lon, lat) if pa else "", "x": extra(t)}
        if con_operador:
            props.update(OP.propiedades(props["p"], [t.get("operator", "")]))
        out.append(feat(punto(lon, lat), props, z_de(st, t)))
    return out


HIPERESCALA = ("google", "amazon", "aws", "microsoft", "azure", "meta", "facebook", "oracle", "alibaba", "tencent", "apple", "baidu", "huawei")


def centros_datos():
    els = overpass(['nwr["telecom"="data_center"]'], "centros_datos")
    hip = lambda t: any(h in (t.get("operator", "") + " " + t.get("name", "")).lower() for h in HIPERESCALA)  # noqa: E731
    return _osm(els, lambda t: "datacenter_hiperescala" if hip(t) else "datacenter_otros",
                lambda st, t: 4 if st == "datacenter_hiperescala" else 8, lambda t: t.get("operator", ""), Paises())


def embajadas():
    """Embajadas, consulados y misiones: OpenStreetMap (ubicación exacta) + Wikidata (≈ 9 mil, muchas solo con la ciudad
    sede). Si Overpass no responde en algunas zonas, Wikidata cubre esos países."""
    import sitios as S
    pa = Paises()
    try:
        els = overpass(['nwr["office"="diplomatic"]', 'nwr["amenity"="embassy"]'], "embajadas")
    except Exception as e:  # noqa: BLE001
        print(f"   OSM sin datos: {e}")
        els = []
    osm = _osm(els, lambda t: "embajadas_consulados", lambda st, t: 7 if t.get("diplomatic", "embassy") == "embassy" else 9,
               lambda t: (t.get("diplomatic") or "embassy") + "|" + (t.get("country") or ""), pa)
    registros = {}
    for qid_clase, tipo in S.CLASES_DIPLOMATICAS:
        try:
            antes = len(registros)
            S.leer_diplomaticos(_sparql(S.Q_DIPLOMATICO % qid_clase)["results"]["bindings"], tipo, registros)
            print(f"   {qid_clase} ({tipo}): +{len(registros) - antes}")
        except Exception as e:  # noqa: BLE001
            print(f"   {qid_clase}: {e}")
        time.sleep(3)
    if not osm and not registros:
        raise RuntimeError("ni OSM ni Wikidata devolvieron representaciones diplomáticas")
    out = S.fusionar_diplomaticos(osm, registros, feat, punto, pa.de)
    print(f"   OSM {len(osm)} + Wikidata {len(out) - len(osm)} sin duplicar (de {len(registros)})")
    return out


def recursos():
    pa = Paises()
    out = []
    consultas = [
        (['nwr["industrial"="refinery"]', 'nwr["man_made"="works"]["product"~"petroleum|oil"]'], lambda t: "energia_yacimientos", 4),
        (['nwr["industrial"="terminal"]["substance"~"gas|lng"]'], lambda t: "energia_yacimientos", 5),
        (['nwr["landuse"="quarry"]["resource"~"lithium|copper|cobalt|nickel|rare_earth|graphite|uranium|tungsten|tin"]'], lambda t: "mineria", 5),
        (['nwr["man_made"="works"]["product"~"semiconductor|chip|wafer",i]'], lambda t: "semiconductores", 3),
        (['nwr["man_made"="works"]["product"~"fertili[sz]er",i]'], lambda t: "agronomia", 5),
        (['nwr["man_made"="works"]["product"~"steel|aluminium|aluminum|cement",i]'], lambda t: "industria_pesada", 6),
    ]
    for sel, st, z in consultas:
        out += _osm(overpass(sel, "recursos"), st, lambda s, t, z=z: z, lambda t: t.get("product") or t.get("resource") or "", pa, con_operador=True)
    return out


def minas():
    """Las ≈ 47 mil minas de Wikidata, aparte de «recursos» (OSM) para que una falla de Overpass no las borre."""
    return _sitios_wikidata("recursos_minas", con_operador=True)


def presas():
    """Presas con ficha en Wikidata (filtro de relevancia: OSM tiene cientos de miles de bordos y diques)."""
    els = overpass(['nwr["waterway"="dam"]["wikidata"]'], "presas")
    def uso(t):
        txt = " ".join(t.get(k, "") for k in ("name", "name:es", "name:en", "operator", "description")).lower()
        if t.get("power") or "hydro" in txt or "hidroel" in txt or "hidroeléc" in txt:
            return "presa_hidro"
        if "irrigat" in txt or "riego" in txt:
            return "presa_riego"
        return "presa_otros"
    return _osm(els, uso, lambda st, t: 5 if st == "presa_hidro" else 6, lambda t: t.get("height", "") and f"{t['height']} m de altura", Paises())


def _linea_osm(el):
    """Way de Overpass con `out geom` → LineString (redondeado) o None."""
    g = el.get("geometry") or []
    pts = [[round(p["lon"], 4), round(p["lat"], 4)] for p in g if p]
    return {"type": "LineString", "coordinates": pts} if len(pts) >= 2 else None


def ductos():
    """Oleoductos y gasoductos con nombre en OSM (suelen ser los troncales; los sin nombre son locales)."""
    els = overpass(['way["man_made"="pipeline"]["substance"~"^(oil|crude_oil|gas|natural_gas|lng|fuel|petroleum)$"]["name"]'], "ductos", salida="geom")
    pa = Paises()
    out = []
    for el in els:
        geom = _linea_osm(el)
        if not geom:
            continue
        t = el.get("tags", {})
        st = "ductos_gas" if "gas" in t.get("substance", "") or t.get("substance") == "lng" else "ductos_petroleo"
        lon, lat = geom["coordinates"][len(geom["coordinates"]) // 2]
        out.append(feat(geom, {"id": f"osm:w{el['id']}", "n": t.get("name:es") or t.get("name", ""), "st": st, "p": pa.de(lon, lat),
                               "x": t.get("operator", "")}, 3))
    return out


# Instalaciones militares en Wikidata (CC0), con subclases: base militar (≈ 11 mil con coordenada), cuartel (≈ 6 mil),
# base naval y base de misiles. Se excluyen las cerradas (P576) y las que son patrimonio (P1435: búnkeres de la Segunda
# Guerra Mundial, cuarteles históricos), que en Francia eran miles y tapaban las activas. Es la base de la capa: una consulta por clase responde
# en segundos para todo el mundo, mientras que Overpass suele no responder en el hemisferio norte.
Q_MILITAR = """
SELECT ?x ?xEs ?xEn ?coord ?n ?iso ?opEn WHERE {
  ?x wdt:P31/wdt:P279* wd:%s ; wdt:P625 ?coord ; wikibase:sitelinks ?n .
  FILTER NOT EXISTS { ?x wdt:P576 ?fin }
  FILTER NOT EXISTS { ?x wdt:P1435 ?patrimonio }
  OPTIONAL { ?x rdfs:label ?xEs FILTER(lang(?xEs) = "es") }
  OPTIONAL { ?x rdfs:label ?xEn FILTER(lang(?xEn) = "en") }
  OPTIONAL { ?x wdt:P17 ?pais . ?pais wdt:P298 ?iso FILTER NOT EXISTS { ?pais wdt:P576 ?finPais } }
  OPTIONAL { ?x wdt:P137 ?op . ?op rdfs:label ?opEn FILTER(lang(?opEn) = "en") }
}"""
CLASES_MILITAR = [("Q1324633", "bases_navales", 4), ("Q21193688", "bases_terrestres", 5), ("Q245016", "bases_terrestres", 6),
                  ("Q131263", "bases_terrestres", 7)]
RX_AEREA = re.compile(r"air ?(force )?base|airfield|air station|aérea|aerea|aeródromo militar|авиабаз|luftwaffe|fliegerhorst|"
                      r"base aérienne|air force|fuerza aérea|naval air station", re.I)
RX_NAVAL = re.compile(r"naval|navy|armada|marine corps base|base navale|военно-морск|marinestützpunkt", re.I)
# Puestos de policía que Wikidata registra como cuarteles (≈ 3,600 brigadas de la Gendarmería francesa): no son bases.
RX_NO_MILITAR = re.compile(r"gendarmer|brigade (de|d'|du|des|motoris)|peloton motoris|poste provisoire|guardia civil|carabinieri", re.I)
RX_MANDO = re.compile(r"headquarters|cuartel general|pentagon|estado mayor|command center|mando", re.I)


def subtipo_militar(nombre_en, operador, st):
    """La clase da el subtipo base; el nombre o el operador (p. ej. «United States Air Force») lo afinan."""
    t = f"{nombre_en} {operador}"
    if RX_AEREA.search(t):
        return "bases_aereas"
    if st != "bases_navales" and RX_NAVAL.search(t):
        return "bases_navales"
    if RX_MANDO.search(nombre_en):
        return "cuarteles_mando"
    return st


def militar_wikidata():
    import sitios as S
    regs = {}
    for qid, st, z in CLASES_MILITAR:
        try:
            filas = _sparql(Q_MILITAR % qid)["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            print(f"   Wikidata {qid}: {e}")
            continue
        nuevos = 0
        for f in filas:
            q = (S._v(f, "x") or "").rsplit("/", 1)[-1]
            c = S.coord(S._v(f, "coord"))
            nombre = S._v(f, "xEs") or S._v(f, "xEn") or ""
            if not q or not c or not nombre or re.fullmatch(r"Q\d+", nombre) or q in regs:
                continue
            if RX_NO_MILITAR.search(f"{nombre} {S._v(f, 'xEn') or ''}"):
                continue
            n = int(S._v(f, "n") or 0)
            regs[q] = {"id": f"wd:{q}", "n": nombre, "p": S._v(f, "iso") or "", "lon": c[0], "lat": c[1], "sl": n,
                       "st": subtipo_militar(f"{S._v(f, 'xEn') or ''} {S._v(f, 'xEs') or ''}", S._v(f, "opEn") or "", st), "x": S._v(f, "opEn") or "",
                       # Las muy conocidas se ven desde más lejos.
                       "z": max(3, z - (2 if n >= 15 else 1 if n >= 5 else 0))}
            nuevos += 1
        print(f"   Wikidata {qid} ({st}): {len(filas)} filas, {nuevos} nuevas")
        time.sleep(2)
    return regs


def militar():
    tipos = {"headquarters": ("cuarteles_mando", 5), "naval_base": ("bases_navales", 4), "airfield": ("bases_aereas", 4),
             "base": ("bases_terrestres", 6), "barracks": ("bases_terrestres", 7), "nuclear_explosion_site": ("instalaciones_nucleares", 3)}
    wd = militar_wikidata()
    # OpenStreetMap complementa (sitios de pruebas nucleares, bases sin artículo en Wikidata). Cajas 4 veces más chicas
    # desde el inicio; si Overpass no responde, la capa sigue con Wikidata en lugar de quedar vacía.
    try:
        els = overpass(['nwr["military"~"^(headquarters|naval_base|airfield|base|barracks|nuclear_explosion_site)$"]["name"]'], "militar",
                       cajas=[c for caja in CAJAS for c in dividir(caja)])
    except Exception as e:  # noqa: BLE001
        print(f"   OSM sin datos: {e}")
        els = []
    # Solo nombre, tipo, país y operador: no se copian otras etiquetas de OSM. Lo que OSM ya enlaza a Wikidata no se repite.
    enlazados = {e.get("tags", {}).get("wikidata") for e in els}
    pa = Paises()
    out = _osm(els, lambda t: tipos.get(t.get("military"), (None,))[0], lambda st, t: tipos[t["military"]][1],
               lambda t: t.get("operator", ""), pa)
    for q, r in wd.items():
        if q not in enlazados:
            # Sin país en Wikidata (p. ej. Países Bajos, cuyo ISO está en el Reino): se toma del punto.
            out.append(feat(punto(r["lon"], r["lat"]), {"id": r["id"], "n": r["n"], "st": r["st"], "p": r["p"] or pa.de(r["lon"], r["lat"]),
                                                        "x": r["x"]}, r["z"]))
    print(f"   militar: {len(out)} ({len(wd)} de Wikidata, {len(els)} de OSM)")
    if not out:
        raise RuntimeError("sin instalaciones militares")
    return out


def ferrocarriles():
    """Vías férreas de Natural Earth 1:10 m (dominio público)."""
    import redes as R
    pa = Paises()
    return R.features_ferrocarriles(json.loads(get(NE + "ne_10m_railroads.geojson")), feat, pa.de)


def autopistas():
    """Autopistas y carreteras troncales de Natural Earth 1:10 m (dominio público)."""
    import redes as R
    return R.features_autopistas(json.loads(get(NE + "ne_10m_roads.geojson")), feat)


def _sitios_wikidata(fid, ajustar=None, con_operador=False):
    import sitios as S
    registros = {}
    for clase in S.FAMILIAS[fid]:
        plantilla = {"sede": S.Q_SEDE, "patrimonio": S.Q_PATRIMONIO, "industria": S.Q_INDUSTRIA, "recurso": S.Q_RECURSO,
                     "recurso_sub": S.Q_RECURSO_SUB, "recurso_dato": S.Q_RECURSO_DATO, "ligera": S.Q_LIGERA}.get(clase[3], S.Q_LUGAR)
        try:
            nuevos = S.leer(_sparql(plantilla % (clase[0], clase[2])), clase)
            for q, r in nuevos.items():
                registros.setdefault(q, r)  # la primera clase de la lista gana
            print(f"   {clase[0]} ({clase[1]}): {len(nuevos)}")
        except Exception as e:  # noqa: BLE001
            print(f"   {clase[0]} ({clase[1]}): {e}")
        time.sleep(3)  # el servicio responde 429 si se le pide seguido
    if not registros:
        raise RuntimeError(f"Wikidata no devolvió datos para {fid}")
    return S.features(registros, feat, punto, ajustar, con_operador)


def densidad_poblacion():
    """Habitantes por km² de tierra, valor más reciente de cada país (Banco Mundial EN.POP.DNST, CC BY 4.0)."""
    import indicadores as I
    paginas = [json.loads(get(I.API.format(ind="EN.POP.DNST"), timeout=120))]
    valores = I.leer_api(paginas)
    if not valores:
        raise RuntimeError("El Banco Mundial no devolvió densidades")
    paises = json.load(open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8"))
    return I.features_indicador(paises, valores, I.DENSIDAD, "dens", lambda v: f"{I.num(v, 1)} hab/km²")


def _paises_fc():
    return json.load(open(os.path.join(ROOT, "data", "base", "countries.geojson"), encoding="utf-8"))


def _sector(fid):
    """Peso de un sector en el PIB y en el empleo, último año de cada país (Banco Mundial, CC BY 4.0)."""
    import economia as E
    import indicadores as I
    ind_pib, ind_emp, que, rangos = E.SECTORES[fid]
    pib = I.leer_api([json.loads(get(I.API.format(ind=ind_pib), timeout=120))])
    if not pib:
        raise RuntimeError(f"El Banco Mundial no devolvió {ind_pib}")
    try:
        empleo = I.leer_api([json.loads(get(I.API.format(ind=ind_emp), timeout=120))])
    except Exception as e:  # noqa: BLE001  (sin empleo, la capa sale solo con el PIB)
        print(f"   {ind_emp}: {e}")
        empleo = {}
    return E.features_sector(_paises_fc(), pib, empleo, rangos, fid, que, I.num)


def sector_primario():
    return _sector("sector_primario")


def sector_secundario():
    return _sector("sector_secundario")


def sector_terciario():
    return _sector("sector_terciario")


def _pagos(fid):
    """Situación de pagos por país (tabla propia con fuentes): CBDC, criptomonedas o efectivo."""
    import pagos as P
    return P.features(fid, _paises_fc())


def pagos_cbdc():
    return _pagos("pagos_cbdc")


def pagos_cripto():
    return _pagos("pagos_cripto")


def pagos_efectivo():
    return _pagos("pagos_efectivo")


def cultivos_pais():
    """Los 5 productos agrícolas y ganaderos con más toneladas de cada país, último año (FAOSTAT, CC BY 4.0)."""
    import faostat as FA
    datos = FA.leer_cultivos(FA.abrir_zip(get(FA.CULTIVOS_URL, timeout=300), "All_Data_(Normalized)"), FA.tabla_m49())
    if len(datos) < 100:
        raise RuntimeError(f"FAOSTAT devolvió solo {len(datos)} países")
    return FA.features_cultivos(_paises_fc(), datos)


def acuicultura_pais():
    """Producción de acuicultura de cada país (toneladas de peso vivo), último año, con sus 3 especies principales (FishStat)."""
    import faostat as FA
    anio = datetime.now(timezone.utc).year
    for v in range(anio + 1, anio - 3, -1):
        try:
            contenido = get(FA.ACUI_URL.format(v=v), timeout=200, intentos=1)
            break
        except Exception as e:  # noqa: BLE001
            print(f"   FishStat {v}: {e}")
    else:
        raise RuntimeError("No se encontró el archivo de acuicultura de FishStat")
    datos = FA.leer_acuicultura(FA.abrir_zip(contenido, "Aquaculture_Quantity", "utf-8-sig"),
                                FA.abrir_zip(contenido, "CL_FI_COUNTRY_GROUPS", "utf-8-sig"),
                                FA.abrir_zip(contenido, "CL_FI_SPECIES_GROUPS", "utf-8-sig"))
    return FA.features_acuicultura(_paises_fc(), datos)


def fiscal_ue():
    """Lista de la UE de jurisdicciones no cooperativas (Anexo I) y con compromisos pendientes (Anexo II)."""
    import economia as E
    return E.features_lista_ue(_paises_fc())


def recaudacion():
    """Recaudación tributaria como % del PIB, último año de cada país (Banco Mundial GC.TAX.TOTL.GD.ZS, CC BY 4.0)."""
    import economia as E
    import indicadores as I
    valores = I.leer_api([json.loads(get(I.API.format(ind="GC.TAX.TOTL.GD.ZS"), timeout=120))])
    if not valores:
        raise RuntimeError("El Banco Mundial no devolvió recaudación")
    return I.features_indicador(_paises_fc(), valores, E.RECAUDACION, "recaudacion", lambda v: f"{I.num(v, 1)} % del PIB",
                                "impuestos del gobierno central, sin contribuciones a la seguridad social")


def tasas_bc():
    """Tasa de política monetaria de cada banco central al cierre del último mes (BIS WS_CBPOL)."""
    import economia as E
    desde = (datetime.now(timezone.utc) - timedelta(days=430)).strftime("%Y-%m")
    series = E.leer_bis(get(E.BIS_API.format(desde=desde), timeout=180).decode("utf-8", "replace"))
    gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))
    tasas = E.tasas_por_pais(series, {k.upper(): v for k, v in gaz["iso2_a_iso3"].items()})
    if not tasas:
        raise RuntimeError("El BIS no devolvió tasas")
    return E.features_tasas(_paises_fc(), tasas)


def nodos_bitcoin():
    """Nodos de Bitcoin alcanzables por país (Bitnodes; país por DB-IP Lite). No se publica ninguna IP."""
    import economia as E
    sys.path.insert(0, os.path.join(ROOT, "tools", "red"))
    import red as R
    ahora = datetime.now(timezone.utc)
    geo, _ = R.cargar_dbip(ahora)
    snap = json.loads(get(E.BITNODES, timeout=180))
    gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))
    por, tor, sin = E.nodos_por_pais(snap.get("nodes") or {}, geo, {k.upper(): v for k, v in gaz["iso2_a_iso3"].items()})
    fecha = datetime.fromtimestamp(snap.get("timestamp") or ahora.timestamp(), timezone.utc).strftime("%Y-%m-%d")
    print(f"   Bitnodes {fecha}: {sum(por.values())} con país, {tor} Tor, {sin} sin país")
    return E.features_nodos(_paises_fc(), por, sum(por.values()) + tor + sin, tor, fecha)


def nuclear():
    """Centrales nucleares (en operación, en construcción, cerradas) y reactores de investigación (Wikidata)."""
    import sitios as S
    return _sitios_wikidata("nuclear", lambda r: S.subtipo_nuclear(r) if r["st"] == "nuclear_operacion" else r["st"])


def investigacion():
    """Centros de investigación de todo tipo (Wikidata): institutos y centros (clasificados por área: salud, ambiente,
    tecnología, ciencias), laboratorios, observatorios astronómicos, estaciones de campo y aceleradores; más institutos
    de investigación mapeados en OpenStreetMap (amenity=research_institute) que no estén ya en Wikidata."""
    import sitios as S
    out = _sitios_wikidata("investigacion", S.subtipo_investigacion)
    try:
        els = overpass(['nwr["amenity"="research_institute"]["name"]'], "investigacion")
    except Exception as e:  # noqa: BLE001
        print(f"   OSM sin datos: {e}")
        return out
    con_wd = {e.get("tags", {}).get("wikidata") for e in els} & {f["properties"]["id"][3:] for f in out}
    extra = [e for e in els if e.get("tags", {}).get("wikidata") not in con_wd]
    osm = _osm(extra, lambda t: S.subtipo_investigacion({"st": "centro_investigacion", "nombre": t.get("name:es") or t.get("name", "")}),
               lambda st, t: 8, lambda t: t.get("operator", ""), Paises())
    print(f"   OSM: +{len(osm)} institutos (de {len(els)}; {len(els) - len(extra)} ya estaban por Wikidata)")
    return out + osm


def turismo():
    """Patrimonio Mundial de la UNESCO, parques nacionales y atracciones turísticas con artículo en varias Wikipedias."""
    return _sitios_wikidata("turismo")


def espacio():
    """Puertos espaciales y sitios de lanzamiento (Wikidata)."""
    return _sitios_wikidata("espacio")


def farmaceuticas():
    """Sedes de farmacéuticas (Wikidata) y plantas farmacéuticas o de vacunas mapeadas en OSM."""
    out = _sitios_wikidata("farmaceuticas")
    els = overpass(['nwr["man_made"="works"]["product"~"pharma|vaccin|medic|drug",i]', 'nwr["industrial"="pharmaceutical"]'], "farmaceuticas")
    return out + _osm(els, lambda t: "farma_planta", lambda st, t: 7, lambda t: t.get("operator") or t.get("product", ""), Paises())


# Actividades económicas en OpenStreetMap: (selectores, subtipo, zoom mínimo). Se piden solo objetos con nombre (y las
# granjas marinas de las cartas náuticas): los cultivos y estanques sin nombre son millones de parcelas que no dicen qué
# se produce. Medido el 21-oct-2026: 8,869 viñedos con nombre; los conteos mundiales de acuicultura y huertos no caben en
# una sola consulta, por eso se piden por cajas como el resto de las familias de OSM.
ACTIVIDADES = [
    (['nwr["landuse"="aquaculture"]["name"]', 'nwr["seamark:type"="marine_farm"]'], "acuicultura", 7),
    (['nwr["landuse"="vineyard"]["name"]'], "vinedo", 9),
    (['nwr["landuse"="orchard"]["name"]'], "huerto_frutal", 9),
    (['nwr["landuse"="greenhouse_horticulture"]["name"]'], "invernadero", 9),
    (['nwr["landuse"="plantation"]["name"]'], "plantacion", 8),
    (['nwr["landuse"="industrial"]["industrial"~"^(park|estate|industrial_park)$"]'], "parque_industrial", 8),
    (['nwr["shop"="mall"]["name"]'], "centro_comercial", 10),
]


def actividades():
    """Actividades primarias (acuicultura, cultivos con nombre), secundarias (parques industriales) y terciarias
    (centros comerciales) de OpenStreetMap. Detalle: producto, cultivo o especie y operador, si la etiqueta existe."""
    pa = Paises()
    out = []
    detalle = lambda t: t.get("produce") or t.get("crop") or t.get("trees") or t.get("species") or t.get("product") or ""  # noqa: E731
    errores = []
    # Cada subtipo por separado: si Overpass no responde para uno (p. ej. acuicultura, la consulta más pesada),
    # los demás se publican igual; antes un solo fallo dejaba la capa entera sin construir.
    for sel, st, z in ACTIVIDADES:
        try:
            out += _osm(overpass(sel, "actividades"), lambda t, st=st: st, lambda s, t, z=z: z, detalle, pa, con_operador=True)
        except Exception as e:  # noqa: BLE001
            errores.append(f"{st}: {e}")
            print(f"   actividades/{st}: {e}")
    if not out:
        raise RuntimeError("; ".join(errores) or "Overpass no devolvió actividades")
    return out


def petroleo_gas():
    """Campos de petróleo y gas y plataformas marinas (Wikidata), más plataformas marinas de OSM.
    Los pozos individuales (≈ 340 mil en OSM) no se incluyen: a escala mundial son ruido y pesan demasiado."""
    out = _sitios_wikidata("petroleo_gas", con_operador=True)
    els = overpass(['nwr["man_made"="offshore_platform"]'], "petroleo_gas")
    # Se omiten las subestaciones de parques eólicos marinos (también son «offshore_platform» en OSM).
    eolica = lambda t: bool(t.get("power")) or "wind" in (t.get("name", "") + t.get("operator", "")).lower()  # noqa: E731
    return out + _osm(els, lambda t: None if eolica(t) else "plataforma_marina", lambda st, t: 6,
                      lambda t: "", Paises(), con_operador=True)


def empresas():
    """Sedes de empresas conocidas por sector (Wikidata, CC0): energía, alimentos, hotelería, automotriz, banca…"""
    import sitios as S
    registros = {}
    for qid_clase, minimo in S.CLASES_EMPRESA:
        try:
            antes = len(registros)
            S.leer_empresas(_sparql(S.Q_EMPRESAS % (qid_clase, minimo)), registros, minimo)
            print(f"   {qid_clase} (≥ {minimo} Wikipedias): +{len(registros) - antes}")
        except Exception as e:  # noqa: BLE001
            print(f"   {qid_clase}: {e}")
        time.sleep(3)
    for minimo in (2, 5):  # si la consulta completa excede el tiempo, se reintenta con más notoriedad
        try:
            antes = len(registros)
            S.leer_empresas(_sparql(S.Q_EMPRESAS_COTIZAN % minimo), registros, minimo)
            print(f"   cotizan en bolsa (≥ {minimo} Wikipedias): +{len(registros) - antes}")
            break
        except Exception as e:  # noqa: BLE001
            print(f"   cotizan en bolsa (≥ {minimo}): {e}")
            time.sleep(5)
    for qid_pais, minimo in S.PAISES_EMPRESA:
        try:
            antes = len(registros)
            S.leer_empresas(_sparql(S.Q_EMPRESAS_PAIS % (qid_pais, minimo)), registros, minimo)
            print(f"   país {qid_pais} (≥ {minimo} Wikipedias): +{len(registros) - antes}")
        except Exception as e:  # noqa: BLE001
            print(f"   país {qid_pais}: {e}")
        time.sleep(5)  # el servicio respondió 429 con 1 s entre consultas
    if not registros:
        raise RuntimeError("Wikidata no devolvió empresas")
    _EMPRESAS_REG.clear()
    _EMPRESAS_REG.update(registros)
    return S.features_empresas(registros, feat, punto)


_EMPRESAS_REG = {}  # registros de la última consulta de empresas (los reusa el top 10 por país)


def denue_grandes():
    """Grandes establecimientos de México (DENUE, estratos de 101 a 250 y de 251+ personas), cotizan o no en bolsa."""
    import denue as D
    llave = os.environ.get("INEGI_DENUE_API_KEY", "")
    if not llave:
        raise RuntimeError("falta el secreto INEGI_DENUE_API_KEY")
    vistos, out, errores = set(), [], []
    for edo in D.ESTADOS:
        for estrato in D.ESTRATOS:
            ini = 1
            while True:
                try:
                    filas = D.leer(get(D.url(edo, estrato, llave, ini, ini + D.LOTE - 1), timeout=180).decode("utf-8", "replace"))
                except Exception as e:  # noqa: BLE001
                    errores.append(f"{edo}/{estrato}: {str(e).replace(llave, '***')}"[:120])
                    break
                for x in D.establecimientos(filas, estrato):
                    if x["id"] not in vistos:
                        vistos.add(x["id"])
                        out.append(x)
                if len(filas) < D.LOTE:
                    break
                ini += D.LOTE
            time.sleep(1)  # cortesía con la API
    print(f"   DENUE: {len(out)} establecimientos; {len(errores)} consultas fallidas{': ' + errores[0] if errores else ''}")
    if not out:
        raise RuntimeError("el DENUE no devolvió establecimientos" + (f" ({errores[0]})" if errores else ""))
    return [feat(punto(x["lon"], x["lat"]), {"id": x["id"], "n": x["n"], "st": x["st"], "p": "MEX", "web": x["web"],
                 "x": " · ".join(v for v in (x["act"], x["tam"], x["lugar"], f"razón social: {x['razon']}" if x["razon"] and x["razon"].lower() != x["n"].lower() else "") if v)},
                 5 if x["st"] == "denue_251" else 7) for x in out]


def top_empresas():
    """Top 10 de empresas por país (por notoriedad en Wikidata) con empleados, ingresos, capitalización y bolsa."""
    import top_empresas as T
    if not _EMPRESAS_REG:
        empresas()
    top = T.top_por_pais(_EMPRESAS_REG, n=30, pais_de=Paises().de)
    qids = [r["qid"] for lista in top.values() for r in lista]
    detalle = {}
    for i in range(0, len(qids), 150):
        try:
            T.leer_detalle(_sparql(T.Q_DETALLE % " ".join(f"wd:{q}" for q in qids[i:i + 150])), detalle)
        except Exception as e:  # noqa: BLE001
            print(f"   detalle {i}: {e}")
        time.sleep(2)
    top = T.ordenar(top, detalle)
    print(f"   top 10: {len(top)} países, {len(qids)} candidatas, {len(detalle)} con cifras")
    return T.features(top, detalle, feat, punto)


def _gazetteer_iso2():
    gaz = json.load(open(os.path.join(ROOT, "config", "gazetteer.json"), encoding="utf-8"))
    return {k.upper(): v for k, v in gaz["iso2_a_iso3"].items()}


def inmuebles_pais():
    """Cambio anual de precios de inmuebles por país y tipo (BIS: vivienda, casas, departamentos, terrenos, oficinas,
    locales, industriales y bodegas)."""
    import inmuebles as I
    desde = str(datetime.now(timezone.utc).year - 3)
    spp = I.leer_series_bis(get(I.BIS_SPP.format(desde=f"{desde}-Q1"), timeout=180).decode("utf-8", "replace"))
    dpp = I.leer_series_bis(get(I.BIS_DPP.format(desde=desde), timeout=300).decode("utf-8", "replace"))
    cpp = I.leer_series_bis(get(I.BIS_CPP.format(desde=desde), timeout=300).decode("utf-8", "replace"))
    datos = I.por_pais_y_tipo(spp, dpp, cpp, _gazetteer_iso2())
    if not datos:
        raise RuntimeError("el BIS no devolvió precios de inmuebles")
    print(f"   BIS: {len(datos)} países, {sum(len(v) for v in datos.values())} combinaciones país-tipo")
    return I.features_paises(_paises_fc(), datos)


def inmuebles_mx():
    """Valor mediano por m² de la vivienda valuada por estado y tipo (SHF), con su cambio en 12 meses."""
    import inmuebles as I
    if not robots_permite(I.SHF_PAGINA):
        raise PermissionError("robots.txt de gob.mx no permite la página de SHF")
    enlaces = I.enlaces_shf(get(I.SHF_PAGINA, timeout=60).decode("utf-8", "replace"))
    if not enlaces:
        raise RuntimeError("no se encontraron los Excel de indicadores en la página de SHF")
    por_tipo = {}
    for clave, url in enlaces.items():
        por_tipo[clave] = I.leer_shf(I.leer_xlsx(get(url, timeout=120)))
        print(f"   SHF {clave}: {len(por_tipo[clave])} entidades")
    estados = json.loads(get(NE + "ne_10m_admin_1_states_provinces.geojson", timeout=300))
    mx = {"type": "FeatureCollection", "features": [f for f in estados["features"] if f["properties"].get("iso_a2") == "MX"]}
    return I.features_mx(mx, por_tipo)


def inmuebles_seguimiento():
    """Inmuebles en seguimiento de la lista propia, con revisión automática de volcanes y placas."""
    import inmuebles as I
    lista = json.load(open(os.path.join(ROOT, "config", "inmuebles_seguimiento.json"), encoding="utf-8"))["inmuebles"]
    try:
        _, fs = volcanes_fuente()
        volcs = [(f["geometry"]["coordinates"][0], f["geometry"]["coordinates"][1], _campo(f["properties"], "Volcano_Name", "name") or "volcán")
                 for f in fs if (f.get("geometry") or {}).get("type") == "Point"]
    except Exception as e:  # noqa: BLE001
        print(f"   volcanes no disponibles: {e}")
        volcs = []
    try:
        lims = [c for l in _limites_pb2002() for c in l["coords"]]
    except Exception as e:  # noqa: BLE001
        print(f"   límites de placas no disponibles: {e}")
        lims = []
    try:  # precios convertidos con el tipo de cambio del día (BCE, datos abiertos; antes quedaban fijos en la fecha de la lista)
        tasas = I.tasas_bce(get(I.BCE, timeout=30).decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        print(f"   tipos de cambio del BCE no disponibles: {e}")
        tasas = None
    out = I.features_seguimiento(lista, volcs, lims, tasas)
    # Desarrollos de ARA y SADASI: generados por este proyecto cada semana (tools/inmuebles/ara_sadasi.py).
    try:
        devs = leer_ara_sadasi(UA)
        try:  # correcciones de coordenadas (tools/inmuebles_geo.py): puntos que caían en el mar o lejos de su ciudad
            corr = json.load(open(os.path.join(ROOT, "config", "inmuebles_desarrollos", "_ara_sadasi_geo.json"), encoding="utf-8")).get("coords", {})
        except Exception:  # noqa: BLE001
            corr = {}
        for d in devs:
            if d.get("id") in corr:
                d["lat"], d["lon"] = corr[d["id"]]
        out += I.features_ara_sadasi(devs, volcs, lims)
        print(f"   ARA/SADASI: {len(devs)} desarrollos")
    except Exception as e:  # noqa: BLE001
        print(f"   ARA/SADASI no disponible: {e}")
    datos = []
    for ruta in sorted(glob.glob(os.path.join(ROOT, "config", "inmuebles_desarrollos", "*.json"))):
        if os.path.basename(ruta).startswith("_"):  # caché y correcciones, no son listas de inmuebles
            continue
        with open(ruta, encoding="utf-8") as f:
            datos.append(json.load(f))
    out += I.features_desarrollos(datos, volcs, lims)
    # Zonas de búsqueda de inmuebles.html (México y 27 países): sin precios, solo el centro de cada zona.
    zonas = [json.load(open(os.path.join(ROOT, "config", f"inmuebles_zonas_{n}.json"), encoding="utf-8")) for n in ("mx", "mundo")]
    out += I.features_zonas(zonas)
    return out


ARA_SADASI_SITIO = "https://dominusosint.com/data/vivos/ara_sadasi.json"


def leer_ara_sadasi(ua):
    """Desarrollos de ARA y SADASI del propio proyecto (tools/inmuebles/ara_sadasi.py): copia local de vivos, la publicada
    en el sitio de Geopolítica o, si no hay, la base guardada en config. No depende de otro repositorio."""
    for ruta in (os.path.join(ROOT, "vivos", "ara_sadasi.json"),):
        if os.path.exists(ruta):
            return json.load(open(ruta, encoding="utf-8"))["developments"]
    try:
        req = urllib.request.Request(ARA_SADASI_SITIO, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["developments"]
    except Exception:  # noqa: BLE001
        return json.load(open(os.path.join(ROOT, "config", "inmuebles_desarrollos", "_ara_sadasi_base.json"), encoding="utf-8"))["developments"]


def fronteras():
    """Cruces fronterizos con nombre (OSM barrier=border_control)."""
    els = overpass(['nwr["barrier"="border_control"]["name"]'], "fronteras")
    return _osm(els, lambda t: "cruce_fronterizo", lambda st, t: 6, lambda t: t.get("operator", ""), Paises())


def desaladoras():
    """Plantas desaladoras: OpenStreetMap (water_works=desalination, «desal» en el nombre, en español o inglés) y Wikidata
    (clase «planta desalinizadora»), sin duplicar las que OSM ya enlaza a Wikidata."""
    # Selectores sin expresiones regulares sobre etiquetas muy comunes y cajas 4 veces más chicas desde el inicio:
    # la consulta anterior (regex de «product» sobre todos los man_made=works del mundo) no terminaba en 5 de las 8
    # cajas grandes y se comía el plazo interno.
    try:
        # Nombres en otros idiomas: «dessalement» (fr), «dessalinização» (pt), «Entsalzung» (de), «تحلية» (ar),
        # «淡化» (zh/ja), «התפלה» (he). OSM solo tiene ~130 plantas etiquetadas como desaladoras (taginfo, nov 2026).
        nombres = "desal|dessal|entsalz|تحلية|淡化|התפלה"
        els = overpass(['nwr["water_works"="desalination"]', 'nwr["man_made"="desalination_plant"]',
                        'nwr["industrial"="desalination"]', f'nwr["man_made"="water_works"]["name"~"{nombres}",i]',
                        f'nwr["man_made"="works"]["name"~"{nombres}",i]'], "desaladoras",
                       cajas=[c for caja in CAJAS for c in dividir(caja)])
    except Exception as e:  # noqa: BLE001
        print(f"   OSM sin datos: {e}")
        els = []
    out = _osm(els, lambda t: "desaladora", lambda st, t: 5, lambda t: t.get("operator", ""), Paises())
    import sitios as S
    try:
        en_osm = {e.get("tags", {}).get("wikidata") for e in els}
        wd = S.leer(_sparql(S.Q_LUGAR % ("Q51932686", 0)), ("Q51932686", "desaladora", 0, "lugar", 5))
        out += S.features({q: r for q, r in wd.items() if q not in en_osm}, feat, punto)
        print(f"   Wikidata: {len(wd)} plantas")
    except Exception as e:  # noqa: BLE001
        print(f"   Wikidata: {e}")
    if not out:
        raise RuntimeError("sin plantas desaladoras")
    return out


def lugares_culto():
    """Todos los lugares de culto de OSM por religión (tools/capas/culto.py): descarga por cajas con rotación."""
    import culto as K
    cajas = K.Cajas(os.path.join(SALIDA, "culto_cajas"))
    plazo = min(60 * float(os.environ.get("PLAZO_CULTO_MIN", "35")), queda() - 300)
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hechas, partidas, errores = K.actualizar(cajas, lambda q: _overpass_caja(q, intentos=1), max(0, plazo), ahora)
    listas, total = cajas.completas()
    print(f"   cajas: {hechas} descargadas, {partidas} partidas en 4, {listas}/{total} con datos; errores: {errores[:5]}")
    if listas < total:
        FALTANTES.setdefault("lugares_culto", []).append(f"{total - listas} de {total} zonas aún sin descargar (se completan en las próximas corridas)")
    import culto as K
    return _feats_culto(cajas, lambda st: st not in K.CRISTIANOS)


def _feats_culto(cajas, incluir):
    import culto as K
    return [feat(punto(lon, lat), {"id": f"osm:{i}", "n": n, "st": st, "x": x}, K.ZOOM_MIN.get(st, 5))
            for i, lon, lat, st, n, x in cajas.todas() if incluir(st)]


def _culto_solo_lectura(fid, subtipo):
    """Iglesias católicas o de otras denominaciones cristianas (~700 mil cada una): misma descarga por cajas que
    «lugares_culto» (se hace allí); aquí solo se arma su archivo, aparte para que ninguno pase de 100 MB."""
    import culto as K
    cajas = K.Cajas(os.path.join(SALIDA, "culto_cajas"))
    listas, total = cajas.completas()
    if listas < total:
        FALTANTES.setdefault(fid, []).append(f"{total - listas} de {total} zonas aún sin descargar (se completan en las próximas corridas)")
    return _feats_culto(cajas, lambda st: st == subtipo)


def lugares_culto_catolico():
    return _culto_solo_lectura("lugares_culto_catolico", "pc_catolicismo")


def lugares_culto_cristiano():
    return _culto_solo_lectura("lugares_culto_cristiano", "pc_cristianismo")


FAMILIAS = {"zonas": zonas, "rutas_maritimas": rutas_maritimas, "lugares_culto": lugares_culto, "lugares_culto_cristiano": lugares_culto_cristiano,
            "lugares_culto_catolico": lugares_culto_catolico, "aeropuertos": aeropuertos, "puertos": puertos, "centrales": centrales,
            "centros_datos": centros_datos, "embajadas": embajadas, "recursos": recursos, "militar": militar,
            "cables": cables, "cables_osm": cables_osm, "camaras": camaras, "presas": presas, "ductos": ductos, "conflicto": conflicto, "religiones": religiones,
            "gobierno_forma": gobierno_forma, "gobierno_orientacion": gobierno_orientacion, "lugares_religiosos": lugares_religiosos,
            "grupos_criminales": grupos_criminales, "ferrocarriles": ferrocarriles, "autopistas": autopistas,
            "nuclear": nuclear, "investigacion": investigacion, "espacio": espacio, "farmaceuticas": farmaceuticas,
            "petroleo_gas": petroleo_gas, "actividades": actividades, "minas": minas, "empresas": empresas, "top_empresas": top_empresas, "denue_grandes": denue_grandes, "fronteras": fronteras, "desaladoras": desaladoras,
            "densidad_poblacion": densidad_poblacion, "turismo": turismo,
            "fiscal_ue": fiscal_ue, "recaudacion": recaudacion, "sector_primario": sector_primario,
            "sector_secundario": sector_secundario, "sector_terciario": sector_terciario,
            "cultivos_pais": cultivos_pais, "acuicultura_pais": acuicultura_pais,
            "pagos_cbdc": pagos_cbdc, "pagos_cripto": pagos_cripto, "pagos_efectivo": pagos_efectivo, "tasas_bc": tasas_bc, "nodos_bitcoin": nodos_bitcoin,
            "inmuebles_pais": inmuebles_pais, "inmuebles_mx": inmuebles_mx, "inmuebles_seguimiento": inmuebles_seguimiento}


def _punto_ref(ft):
    """Coordenada representativa de un feature (punto, o primer vértice de una línea o polígono)."""
    c = ft["geometry"]["coordinates"]
    while isinstance(c[0], list):
        c = c[0]
    return c[0], c[1]


def _en_caja(lon, lat, caja):
    s_, w, n, e = caja
    return s_ <= lat <= n and w <= lon <= e


def ruta_crudo(fid):
    return os.path.join(SALIDA, f"{fid}.crudo.ndjson.gz")


def leer_crudo(fid):
    import gzip
    ruta = ruta_crudo(fid)
    if not os.path.exists(ruta):
        return []
    with gzip.open(ruta, "rt", encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def guardar_crudo(fid, feats):
    """Copia de los objetos de la familia (no se publica en el sitio): sirve para rellenar zonas que fallen después."""
    import gzip
    with gzip.open(ruta_crudo(fid), "wt", encoding="utf-8") as f:
        for ft in feats:
            f.write(json.dumps(ft, ensure_ascii=False, separators=(",", ":")) + "\n")


def cajas_previas(info):
    """Cajas sin respuesta en la corrida anterior: campo «faltantes» o, en manifiestos viejos, la lista al final del error."""
    if info.get("faltantes"):
        return [tuple(c) for c in info["faltantes"]]
    m = re.search(r"(\[\[.*\]\])\s*$", info.get("error") or "")
    try:
        return [tuple(c) for c in json.loads(m.group(1))] if m else []
    except ValueError:
        return []


def rellenar_faltantes(feats, previos, cajas):
    """Agrega de la corrida anterior los objetos que caen en las cajas que no respondieron ahora.
    Devuelve (feats completos, cuántos se reusaron)."""
    ids = {ft["properties"]["id"] for ft in feats}
    extra = [ft for ft in previos if ft["properties"]["id"] not in ids and any(_en_caja(*_punto_ref(ft), c) for c in cajas)]
    return feats + extra, len(extra)


def tippecanoe(familia, ruta_ndjson, geometria):
    destino = os.path.join(SALIDA, f"{familia}.pmtiles")
    base = ["tippecanoe", "-o", destino, "--force", "-l", familia, "-Z0", "--quiet",
            "--maximum-tile-bytes=600000", "--attribution=Ver SOURCES.md"]
    if geometria == "punto":
        # Lugares de culto: ~2 millones; mosaicos hasta z13 para que se vean todos al acercarse a una ciudad.
        zmax = 10 if familia.startswith("lugares_culto") else ZOOM_MAX_PUNTOS
        cmd = base + [f"-z{zmax}", "-r1", "--no-feature-limit", "--drop-densest-as-needed"]
    else:
        cmd = base + [f"-z{ZOOM_MAX_AREAS}", "--simplification=10", "--coalesce-densest-as-needed", "--detect-shared-borders"]
    subprocess.run(cmd + [ruta_ndjson], check=True)
    # GitHub rechaza archivos de más de 100 MB: si una familia grande se pasa, se rehace sin nombres ni detalle.
    if os.path.getsize(destino) > 95e6:
        print(f"   {familia}: {os.path.getsize(destino) / 1e6:.0f} MB; se rehace sin nombres para quedar bajo 100 MB")
        subprocess.run(cmd + ["-x", "n", "-x", "x", ruta_ndjson], check=True)
    return destino


def main(pedidas):
    os.makedirs(SALIDA, exist_ok=True)
    # Corrida pedida solo para lugares de culto: casi todo el plazo es para su descarga por cajas.
    if pedidas and pedidas <= {"lugares_culto", "lugares_culto_catolico", "lugares_culto_cristiano"}:
        os.environ.setdefault("PLAZO_CULTO_MIN", "58")
        import culto as K
        if K.Cajas(os.path.join(SALIDA, "culto_cajas")).al_dia(dias=25):
            # Todas las cajas descargadas hace menos de 25 días: no se descarga ni se publica (corrida cada 4 h).
            open(os.path.join(SALIDA, ".sin_cambios"), "w").close()
            print("lugares de culto: completos y recientes; nada que hacer")
            return 0
    cfg = json.load(open(os.path.join(ROOT, "config", "capas.json"), encoding="utf-8"))
    ruta_manifest = os.path.join(SALIDA, "manifest.json")
    manifest = json.load(open(ruta_manifest, encoding="utf-8")) if os.path.exists(ruta_manifest) else {"familias": {}}

    def guardar():
        manifest["generado_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(ruta_manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)

    # Primero las familias rápidas; luego las de Overpass, de la más antigua a la más reciente,
    # para que cada corrida avance aunque el plazo no alcance para todas.
    def orden(fam):
        osm = fam["id"] in FAMILIAS_OSM
        # Lugares de culto al final: usa el plazo que sobre (descarga por partes, se completa en varias corridas).
        return ({"lugares_culto": 2, "lugares_culto_catolico": 3, "lugares_culto_cristiano": 3}.get(fam["id"], int(osm)), manifest["familias"].get(fam["id"], {}).get("actualizado_utc", "") if osm else "")

    for fid_, info in manifest["familias"].items():
        PREVIAS[fid_] = cajas_previas(info)
    for fam in sorted(cfg["familias"], key=orden):
        fid = fam["id"]
        HASTA[0] = PLAZO  # el tope de la familia anterior no se hereda
        if pedidas and fid not in pedidas:
            continue
        if not fam["habilitada"] or fid not in FAMILIAS:
            if not fam["habilitada"]:
                manifest["familias"].pop(fid, None)  # una familia deshabilitada no se anuncia en el mapa
            print(f"[{fid}] omitida ({fam.get('motivo', 'sin constructor')})")
            continue
        if fid in FAMILIAS_OSM and queda() < 600:
            print(f"[{fid}] pendiente: el plazo interno no alcanza; se conserva la versión anterior")
            continue
        if queda() < 120:
            print(f"[{fid}] pendiente: el plazo interno se agotó; se conserva la versión anterior")
            continue
        t0 = time.time()
        # Las familias de OSM fijan su propio plazo en overpass(); lugares de culto usa el que sobre.
        if fid not in FAMILIAS_OSM and not fid.startswith("lugares_culto"):
            HASTA[0] = time.time() + PLAZO_FAMILIA
        print(f"[{fid}] descargando… (quedan {queda() / 60:.0f} min de plazo)")
        try:
            feats = FAMILIAS[fid]()
            if not feats:
                # Sin objetos (p. ej. el plazo se agotó antes de la primera caja): tippecanoe fallaría y
                # dejaría un archivo inválido. Se conserva la versión anterior y la familia queda pendiente.
                print(f"[{fid}] sin objetos en esta corrida; se conserva la versión anterior")
                previo = manifest["familias"].get(fid, {})
                if not previo.get("archivo"):
                    previo = {"estado": "pendiente", "error": "Aún sin datos: Overpass no respondió a tiempo; se reintenta en la próxima corrida."}
                manifest["familias"][fid] = previo
                destino = os.path.join(SALIDA, f"{fid}.pmtiles")
                if not previo.get("archivo") and os.path.exists(destino):
                    os.remove(destino)
                guardar()
                continue
            reusados = 0
            if fid in FAMILIAS_OSM:
                if FALTANTES.get(fid):
                    feats, reusados = rellenar_faltantes(feats, leer_crudo(fid), FALTANTES[fid])
                    print(f"[{fid}] {reusados} objetos reusados de la corrida anterior en {len(FALTANTES[fid])} zona(s) sin respuesta")
                guardar_crudo(fid, feats)
            if fid in FAMILIAS_GEOJSON:
                destino = os.path.join(SALIDA, f"{fid}.geojson")
                with open(destino, "w", encoding="utf-8") as f:
                    json.dump({"type": "FeatureCollection", "features": [{k: v for k, v in ft.items() if k != "tippecanoe"} for ft in feats]},
                              f, ensure_ascii=False, separators=(",", ":"))
            else:
                ruta = os.path.join(TMP, f"{fid}.ndjson")
                with open(ruta, "w", encoding="utf-8") as f:
                    for ft in feats:
                        f.write(json.dumps(ft, ensure_ascii=False) + "\n")
                destino = tippecanoe(fid, ruta, fam["geometria"])
            if fid in BUSCABLES:
                with open(os.path.join(SALIDA, f"buscar_{fid}.json"), "w", encoding="utf-8") as f:
                    json.dump(indice_busqueda(feats), f, ensure_ascii=False, separators=(",", ":"))
            # Grupos por zona (círculo con el número al alejar): el navegador no puede agrupar mosaicos vectoriales.
            grupos_pub = ZG.escribir(SALIDA, fid, feats) if fam["geometria"] in ("punto", "mixta") else None  # mixta: solo sus puntos
            subtipos, zoom_st = {}, {}
            for ft in feats:
                st_ = ft["properties"]["st"]
                subtipos[st_] = subtipos.get(st_, 0) + 1
                zoom_st[st_] = min(zoom_st.get(st_, 99), int(ft["properties"].get("z", 0)))
            manifest["familias"][fid] = {
                "archivo": f"data/capas/{os.path.basename(destino)}", "objetos": len(feats), "por_subtipo": subtipos, "zoom_por_subtipo": zoom_st,
                **({"formato": "geojson"} if fid in FAMILIAS_GEOJSON else {}),
                **({"indice": f"data/capas/buscar_{fid}.json"} if fid in BUSCABLES else {}),
                **({"grupos": grupos_pub} if grupos_pub else {}),
                "bytes": os.path.getsize(destino), "fuente": fam["fuente"],
                **({"fuentes": dict(CAM_FUENTES)} if fid == "camaras" else {}),
                "estado": "parcial" if FALTANTES.get(fid) else "ok",
                **({"faltantes": FALTANTES[fid]} if FALTANTES.get(fid) else {}),
                "error": (f"sin respuesta en {len(FALTANTES[fid])} zona(s); se reusaron {reusados} objetos de la corrida anterior en esas zonas: {FALTANTES[fid]}"
                          if FALTANTES.get(fid) else None),
                "actualizado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "segundos": round(time.time() - t0),
            }
            print(f"[{fid}] {len(feats)} objetos → {os.path.getsize(destino) / 1e6:.2f} MB")
        except Exception as e:  # noqa: BLE001
            print(f"[{fid}] ERROR: {e}")
            previo = manifest["familias"].get(fid, {})
            if previo.get("archivo") and previo.get("estado") in ("ok", "parcial", "desactualizada"):
                # Hay una versión anterior buena: sigue visible en el mapa, marcada como desactualizada.
                previo.update({"estado": "desactualizada", "error": f"La actualización del {datetime.now(timezone.utc):%Y-%m-%d} falló: {e}"[:300]})
            else:
                previo.update({"estado": "error", "error": str(e)[:300]})
            manifest["familias"][fid] = previo
        guardar()  # tras cada familia: si el job muere, lo ya construido no se pierde
    guardar()
    return 0


if __name__ == "__main__":
    sys.exit(main(set(sys.argv[1:])))

