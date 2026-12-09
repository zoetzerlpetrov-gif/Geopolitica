"""Mapa con marcador para las escenas de nota (Brújula Diaria y reels).

ubicar(texto) busca en el titular un lugar conocido: primero ciudades y estados de México (config/mx_estados.json),
después países (data/base/etiquetas-paises.geojson). mapa_de(texto, seccion) devuelve el dibujo ya proyectado
(contornos de data/base/countries-110m.geojson, dominio público de Natural Earth) para que la plantilla solo lo anime.

Reglas para no inventar: solo se marca un lugar escrito en el titular o en el resumen; «México» solo no basta
(sería toda la pantalla); la ubicación es aproximada (capital o centro urbano) y la escena lo dice."""
import json
import math
import os
import re
import unicodedata
from functools import lru_cache

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
# Secciones donde el lugar es parte de la noticia. En espectáculos, gastronomía o moda un país suele ser adorno
# («chile en nogada», «moda de Italia») y el mapa confundiría.
SECCIONES = {"politica_mx", "geopolitica", "organismos", "salud", "clima", "eventos_impacto", "economia", "energia",
             "crisis_energetica", "nearshoring", "empresas", "sectores", "agenda2030", "ciberseguridad", "metales", "oro"}
# Estados que también son apellidos o personajes: solo cuentan precedidos de «en», «de» o «estado de».
AMBIGUOS = {"Hidalgo", "Morelos", "Guerrero", "Colima", "Durango", "Campeche", "Tabasco", "Zacatecas"}
ALIAS_PAIS = {"EU": "USA", "EUA": "USA", "EE.UU.": "USA", "EEUU": "USA", "EE. UU.": "USA", "Corea del Sur": "KOR",
              "Corea del Norte": "PRK", "Gaza": "PSE", "Cisjordania": "PSE", "Taiwán": "TWN", "Inglaterra": "GBR"}
# Países cuyo nombre también es palabra común en español: solo con mayúscula y no al inicio del titular.
PAISES_AMBIGUOS = {"Chile", "Turquía", "Georgia", "Guinea", "Chad", "Togo", "Jordania"}
ANCHO, ALTO = 560, 470  # tamaño del recuadro del mapa en la escena (px)


def normalizar(t):
    t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


@lru_cache(maxsize=1)
def _nomenclator():
    with open(os.path.join(RAIZ, "config", "mx_estados.json"), encoding="utf-8") as f:
        mx = json.load(f)
    with open(os.path.join(RAIZ, "data", "base", "etiquetas-paises.geojson"), encoding="utf-8") as f:
        et = json.load(f)
    paises = {x["properties"]["n"]: (x["properties"]["iso3"], *x["geometry"]["coordinates"]) for x in et["features"]}
    centro = {iso: (lon, lat) for iso, lon, lat in paises.values()}
    for alias, iso in ALIAS_PAIS.items():
        if iso in centro:
            paises.setdefault(alias, (iso, *centro[iso]))
    return mx, paises


@lru_cache(maxsize=1)
def _contornos():
    with open(os.path.join(RAIZ, "data", "base", "countries-110m.geojson"), encoding="utf-8") as f:
        return [(x["properties"].get("iso3", ""), x["geometry"]) for x in json.load(f)["features"]]


def ubicar(texto):
    """{"lugar", "lon", "lat", "iso3", "precision"} o None."""
    mx, paises = _nomenclator()
    t = normalizar(texto)
    for c in mx["ciudades"]:
        if normalizar(c["nombre"]) in t:
            return {"lugar": f'{c["nombre"]}, {c["estado"]}', "lon": c["lon"], "lat": c["lat"], "iso3": "MEX", "precision": "ciudad"}
    for e in mx["estados"]:
        for n in [e["nombre"], *e.get("alias", [])]:
            nn = normalizar(n).strip()
            hallado = re.search(rf" (en|de|del estado de|estado de) {re.escape(nn)} ", t) if n in AMBIGUOS else f" {nn} " in t
            if hallado:
                return {"lugar": e["nombre"], "lon": e["lon"], "lat": e["lat"], "iso3": "MEX", "precision": "estado"}
    texto = str(texto or "")
    norm = normalizar(texto)
    halladas = []  # (posición, país): gana el que aparece primero en el texto
    for nombre, (iso, lon, lat) in paises.items():
        if iso == "MEX":
            continue
        if nombre in PAISES_AMBIGUOS:
            m = re.search(rf"(?<=\s){re.escape(nombre)}\b", texto)
            pos = m.start() / max(len(texto), 1) if m else None
        elif len(nombre) <= 4 and nombre.isupper() or "." in nombre:  # siglas: tal cual
            m = re.search(rf"(?<![\w.]){re.escape(nombre)}(?![\w])", texto)
            pos = m.start() / max(len(texto), 1) if m else None
        else:
            i = norm.find(f" {normalizar(nombre).strip()} ")
            pos = i / max(len(norm), 1) if i >= 0 else None
        if pos is not None:
            halladas.append((pos, -len(nombre), nombre, iso, lon, lat))
    if not halladas:
        return None
    _, _, nombre, iso, lon, lat = min(halladas)
    if nombre in ALIAS_PAIS:
        nombre = next(n for n, v in paises.items() if v[0] == iso and n not in ALIAS_PAIS)
    return {"lugar": nombre, "lon": lon, "lat": lat, "iso3": iso, "precision": "país"}


def _anillos(geom):
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    if geom["type"] == "MultiPolygon":
        return [r for p in geom["coordinates"] for r in p]
    return []


def _proyectar(lon0, lon1, lat0, lat1, ancho=ANCHO, alto=ALTO):
    """Equirectangular corregida por la latitud media, ajustada al recuadro ancho×alto."""
    k = math.cos(math.radians((lat0 + lat1) / 2))
    w, h = (lon1 - lon0) * k, lat1 - lat0
    esc = min(ancho / w, alto / h)
    dx, dy = (ancho - w * esc) / 2, (alto - h * esc) / 2
    return lambda lon, lat: (round(dx + (lon - lon0) * k * esc, 1), round(dy + (lat1 - lat) * esc, 1))


def mapa_de(texto, seccion=None, ancho=ANCHO, alto=ALTO):
    """Dibujo del mapa para la plantilla: {"lugar", "precision", "x", "y", "fondo", "resalta"} o None."""
    if seccion is not None and seccion not in SECCIONES:
        return None
    u = ubicar(texto)
    if not u:
        return None
    if u["iso3"] == "MEX":
        caja = (-118.5, -86.0, 13.5, 33.5)
    else:  # ventana de 70°×45° alrededor del país, sin salirse del mapa
        lon0 = min(max(u["lon"] - 35, -180), 110)
        lat0 = min(max(u["lat"] - 22, -58), 40)
        caja = (lon0, lon0 + 70, lat0, lat0 + 45)
    p = _proyectar(*caja, ancho=ancho, alto=alto)
    fondo, resalta = [], []
    for iso, geom in _contornos():
        for anillo in _anillos(geom):
            if not any(caja[0] - 5 <= lon <= caja[1] + 5 and caja[2] - 5 <= lat <= caja[3] + 5 for lon, lat in anillo):
                continue
            pts = [p(lon, lat) for lon, lat in anillo[::2] or anillo]
            d = "M" + "L".join(f"{x},{y}" for x, y in pts) + "Z"
            (resalta if iso == u["iso3"] else fondo).append(d)
    x, y = p(u["lon"], u["lat"])
    return {"lugar": u["lugar"], "precision": u["precision"], "x": x, "y": y, "fondo": "".join(fondo), "resalta": "".join(resalta),
            "ancho": ancho, "alto": alto}
