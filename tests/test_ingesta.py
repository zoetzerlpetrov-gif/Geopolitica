"""Pruebas de la ingesta (Fase 2) sin red: filas de GDELT y feeds RSS/Atom sintéticos.

Ejecutar:  python3 -m pytest -q tests/test_ingesta.py
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "ingest"))
import fuentes as F  # noqa: E402
import run as R  # noqa: E402
from classify import Clasificador  # noqa: E402
from geo import Gazetteer, Paises  # noqa: E402
from validate import validar  # noqa: E402

with open(os.path.join(ROOT, "config", "fuentes.json"), encoding="utf-8") as f:
    CFG = json.load(f)
with open(os.path.join(ROOT, "config", "taxonomy.json"), encoding="utf-8") as f:
    TAX = json.load(f)
GAZ, PAISES, CLS = Gazetteer(), Paises(), Clasificador(TAX)
T = datetime(2026, 10, 8, 12, 0, tzinfo=timezone.utc)


def fila(raiz="19", codigo="190", articulos="40", gold="-10", lat="50.45", lon="30.52",
         a1="RUSSIA", a2="UKRAINE", lugar="Kyiv, Kyyiv, Misto, Ukraine", fecha="20261008110000",
         url="https://example.com/2026/10/08/russian-missile-strike-kyiv-power-grid"):
    f = [""] * 61
    f[0], f[6], f[16], f[25], f[26], f[28] = "1234567", a1, a2, "1", codigo, raiz
    f[30], f[32], f[33], f[52], f[56], f[57], f[59], f[60] = gold, "12", articulos, lugar, lat, lon, fecha, url
    return f


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>Ataques con drones dejan sin electricidad a Kiev</title><link>https://example.org/a1</link>
<pubDate>Thu, 08 Oct 2026 10:00:00 GMT</pubDate><description><![CDATA[<p>Texto del medio que NO se guarda</p>]]></description></item>
<item><title>Sin enlace</title><link></link></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>x</title>
<entry><title>Mexico and US agree new tariffs review under USMCA</title><link href="https://example.net/b1"/>
<updated>2026-10-08T09:30:00Z</updated><summary>Resumen del medio</summary></entry></feed>"""

RDF = b"""<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item><title>Protestas masivas en Serbia contra el gobierno</title><link>https://example.de/c1</link>
<dc:date>2026-10-08T08:00:00Z</dc:date></item></rdf:RDF>"""

FEED = {"id": "x", "nombre": "Medio de prueba", "tipo": "noticia"}


# ---------------- GDELT ----------------
def test_fila_gdelt_valida():
    c = F.fila_gdelt(fila(), CFG["gdelt"])
    assert c["titulo"].startswith("Combate: Russia → Ukraine")
    assert c["severidad"] == 4  # Goldstein -10 (+2) y 40 artículos (+1)
    assert c["area_sugerida"] == "seguridad"
    assert c["fecha_utc"] == "2026-10-08T11:00:00Z"
    assert "missile" in c["texto_clasificar"]  # palabras del enlace, solo para clasificar


@pytest.mark.parametrize("cambio", [
    {"raiz": "04"},            # cooperación verbal: fuera de los códigos de conflicto
    {"articulos": "2"},        # menos del mínimo de artículos
    {"lat": ""},               # sin coordenada
])
def test_fila_gdelt_filtrada(cambio):
    assert F.fila_gdelt(fila(**cambio), CFG["gdelt"]) is None


def test_cameo_especial_sanciones_es_geoeconomia():
    c = F.fila_gdelt(fila(raiz="16", codigo="163"), CFG["gdelt"])
    assert c["area_sugerida"] == "geoeconomia"


@pytest.mark.parametrize("g,a,esperado", [(0, 5, 1), (-5, 5, 2), (-9, 5, 3), (-9, 60, 5), (3, 100, 3)])
def test_severidad_gdelt(g, a, esperado):
    assert F.severidad_gdelt(g, a) == esperado


# ---------------- RSS / Atom / RDF ----------------
def test_rss2_guarda_solo_titulo_fecha_enlace():
    out = F.parsear_rss(RSS, FEED)
    assert len(out) == 1  # el item sin enlace se descarta
    c = out[0]
    assert c["titulo"] == "Ataques con drones dejan sin electricidad a Kiev"
    assert c["fecha_utc"] == "2026-10-08T10:00:00Z"
    assert c["resumen"] is None  # el resumen lo redacta el sistema, no el medio


def test_atom_y_rdf():
    a = F.parsear_rss(ATOM, FEED)[0]
    assert a["url"] == "https://example.net/b1" and a["fecha_utc"] == "2026-10-08T09:30:00Z"
    r = F.parsear_rss(RDF, FEED)[0]
    assert r["url"] == "https://example.de/c1" and r["fecha_utc"] == "2026-10-08T08:00:00Z"


# ---------------- Geocodificación ----------------
@pytest.mark.parametrize("titulo,iso", [
    ("Ataques con drones dejan sin electricidad a Kiev", "UKR"),
    ("Protestas masivas en Serbia contra el gobierno", "SRB"),
    ("Mexico and US agree new tariffs review", "MEX"),
    ("Tensions rise in the South China Sea", "CHN"),
    ("Let us talk about the weather", None),  # "us" en minúsculas no es Estados Unidos
])
def test_pais_en_texto(titulo, iso):
    assert GAZ.pais_en_texto(titulo) == iso


def test_punto_en_poligono():
    assert PAISES.de(30.52, 50.45) == "UKR"
    assert PAISES.de(-99.13, 19.43) == "MEX"
    assert PAISES.de(-30.0, 0.0) is None  # océano


# ---------------- Corrida completa (sin red) ----------------
def _candidatos():
    return ([F.fila_gdelt(fila(), CFG["gdelt"])]
            + F.parsear_rss(RSS, FEED)
            + F.parsear_rss(RSS, {**FEED, "nombre": "Otro medio"})   # misma nota, otra fuente
            + F.parsear_rss(ATOM, FEED) + F.parsear_rss(RDF, FEED))


def _procesar(cands, anteriores=()):
    return R.procesar(cands, list(anteriores), CFG, T, GAZ, PAISES, CLS, TAX)


def _data(eventos):
    return {"version_esquema": "1.0", "generado_utc": R.iso(T), "modo": "produccion", "total": len(eventos), "eventos": eventos}


def test_corrida_cumple_esquema():
    eventos, desc = _procesar(_candidatos())
    assert validar(_data(eventos), TAX) == []
    assert desc["sin_clasificar"] == 0


def test_dedup_agrupa_fuentes_y_marca_verificado():
    eventos, _ = _procesar(_candidatos())
    kiev = [e for e in eventos if "Kiev" in e["titulo"]]
    assert len(kiev) == 1
    assert {f["fuente"] for f in kiev[0]["fuentes"]} == {"Medio de prueba", "Otro medio"}
    assert kiev[0]["verificado"] is True


def test_clasificacion_y_mexico():
    eventos, _ = _procesar(_candidatos())
    por = {e["url"]: e for e in eventos}
    assert por["https://example.org/a1"]["area_principal"] in {"infraestructura", "seguridad"}
    assert por["https://example.org/a1"]["pais_iso3"] == "UKR"
    mx = por["https://example.net/b1"]
    assert mx["pais_iso3"] == "MEX" and mx["impacto_mexico"] == "Ocurre en México."
    assert mx["area_principal"] == "geoeconomia"
    assert por["https://example.de/c1"]["region"] == "europa_este_rusia"


def test_no_se_guarda_texto_del_medio():
    eventos, _ = _procesar(_candidatos())
    txt = json.dumps(eventos, ensure_ascii=False)
    assert "NO se guarda" not in txt and "Resumen del medio" not in txt
    assert all("texto_clasificar" not in e for e in eventos)


def test_ventana_de_72_horas():
    viejo = F.parsear_rss(RSS.replace(b"08 Oct 2026", b"01 Oct 2026"), FEED)
    eventos, desc = _procesar(viejo)
    assert eventos == [] and desc["fuera_de_ventana"] == 1


def test_delta_entre_corridas():
    primera, _ = _procesar(_candidatos())
    assert {e["delta"] for e in primera} == {"nuevo"}
    gd = next(e for e in primera if e["id"].startswith("gd-"))
    # La misma fila con más artículos sube la severidad -> "escala".
    otra = F.fila_gdelt(fila(articulos="80"), CFG["gdelt"])
    segunda, _ = _procesar([otra], primera)
    e2 = next(e for e in segunda if e["id"] == gd["id"])
    assert e2["severidad"] > gd["severidad"] and e2["delta"] == "escala"
    # Los eventos anteriores dentro de la ventana se conservan.
    assert len(segunda) == len(primera)


def test_tope_de_eventos_publicados():
    cands = [F.fila_gdelt(fila(url=f"https://example.com/n{i}", lat=str(10 + i * 0.5), lon="20",
                               a1=f"ACTOR{i}", lugar=f"Lugar{i}", articulos=str(5 + i)), CFG["gdelt"]) for i in range(30)]
    eventos, _ = R.procesar(cands, [], {**CFG, "max_eventos_publicados": 10}, T, GAZ, PAISES, CLS, TAX)
    assert len(eventos) == 10
    # Con 20 artículos o más la severidad sube a 4 (i = 15..29): los 10 publicados salen de ese grupo.
    assert {e["severidad"] for e in eventos} == {4}


def test_historial_y_poda(tmp_path):
    eventos, _ = _procesar(_candidatos())
    for e in eventos:
        e.setdefault("nivel_alerta", "RUTINA")
    carpeta = tmp_path / "historial"
    carpeta.mkdir()
    (carpeta / "2026-06-01.json").write_text('{"dia":"2026-06-01","total":0,"eventos":[]}')
    borrados = R.actualizar_historial(str(carpeta), eventos, T, 90)
    assert borrados == 1 and not (carpeta / "2026-06-01.json").exists()
    dia = json.loads((carpeta / "2026-10-08.json").read_text())
    assert dia["total"] == len(eventos)
    assert set(dia["eventos"][0]) == {"id", "fecha_utc", "titulo", "resumen", "url", "fuente", "tipo_fuente", "pais_iso3", "lat", "lon",
                                      "area_principal", "severidad", "nivel_alerta", "impacto_mexico"}
    ind = R.indice_historial(str(carpeta))
    assert [d["dia"] for d in ind] == ["2026-10-08"] and ind[0]["total"] == len(eventos) and ind[0]["bytes"] > 0
    assert len(R.leer_historial(str(carpeta), (T - timedelta(days=30)).strftime("%Y-%m-%d"))) == len(eventos)


def test_proxima_corrida_minuto_17():
    assert R.proxima_corrida(datetime(2026, 10, 8, 12, 5, tzinfo=timezone.utc)).strftime("%H:%M") == "12:17"
    assert R.proxima_corrida(datetime(2026, 10, 8, 12, 20, tzinfo=timezone.utc)).strftime("%H:%M") == "13:17"


def test_seguridad_en_eua_no_marca_impacto_mexico():
    assert R.impacto_mexico("USA", "seguridad", [], "Shooting in Chicago", GAZ) is None
    assert R.impacto_mexico("USA", "geoeconomia", [], "New tariffs on steel", GAZ).startswith("Estados Unidos")
    # Hechos menores (severidad 1-2) en un socio no cuentan.
    assert R.impacto_mexico("USA", "geoeconomia", [], "Bank fined in New York", GAZ, severidad=2) is None


@pytest.mark.parametrize("texto,esperado", [
    ("Agresión: New Mexico (New Mexico, United States)", None),
    ("Wildfire spreads in Nuevo México", None),
    ("Mexican peso falls after tariff threat", "Menciona a México de forma directa."),
])
def test_new_mexico_no_es_mexico(texto, esperado):
    assert R.impacto_mexico("USA", "seguridad", [], texto, GAZ, severidad=4) == esperado


def test_new_mexico_se_geocodifica_en_eua():
    assert GAZ.pais_en_texto("Governor of New Mexico signs water bill") == "USA"


def test_feeds_deshabilitados_no_se_piden(monkeypatch):
    pedidos = []
    monkeypatch.setattr(F, "rss", lambda feed: pedidos.append(feed["id"]) or [])
    cfg = {**CFG, "gdelt": {**CFG["gdelt"], "habilitada": False}, "reliefweb": {"habilitada": False}, "humanitarias": {},
           "rss": [{"id": "a", "nombre": "A"}, {"id": "b", "nombre": "B", "habilitada": False}]}
    _, salud = R.recolectar(cfg, "")
    assert pedidos == ["a"] and [s["id"] for s in salud] == ["a"]


def test_nota_sin_pais_se_agrupa_con_la_que_si_lo_trae():
    con = F.parsear_rss(RSS, FEED)[0]
    sin = {**F.parsear_rss(RSS, {**FEED, "nombre": "Otro medio"})[0], "titulo": "Ataques con drones dejan sin electricidad a la capital", "url": "https://example.org/a2"}
    sin["texto_clasificar"] = sin["titulo"]
    eventos, _ = _procesar([sin, con])
    assert len(eventos) == 1, [e["titulo"] for e in eventos]
    assert eventos[0]["pais_iso3"] == "UKR" and len(eventos[0]["fuentes"]) == 2


def test_calidad_de_la_corrida():
    eventos, _ = _procesar(_candidatos())
    q = R.calidad(eventos)
    assert q["eventos"] == len(eventos) and sum(q["por_area"].values()) == len(eventos)
    assert q["con_varias_fuentes"] >= 1 and 0 <= q["confianza_media"] <= 1


@pytest.mark.parametrize("titulo,fuera", [
    ("Harmanpreet Kaur: The captain who changed how India's women played cricket", True),
    ("Messi llora, Ronaldo huye: adiós a la selección", True),
    ("Ataque en un estadio de fútbol deja 20 muertos", False),   # grave: no se descarta
    ("Golfo de México: nueva ruta comercial", False),            # «golfo» no es «golf»
    ("Actor estatal detrás del ciberataque", False),             # «actor» no está en la lista
])
def test_fuera_de_tema(titulo, fuera):
    assert R.fuera_de_tema(titulo, titulo) is fuera


@pytest.mark.parametrize("texto,area", [
    ("Sébastien Lecornu: la responsabilidad del parlamento es darle al país un presupuesto", None),  # "un" no es UN
    ("She made India fall in love with women's cricket", None),                                        # "who" no es WHO
    ("UN Security Council meets on Sudan", "instituciones"),
    ("WHO declares mpox emergency", "salud_nrbq"),
    ("COP30 talks stall in Belem", "clima"),
])
def test_siglas_solo_en_mayusculas(texto, area):
    assert CLS.clasificar(texto)["area_principal"] == area


@pytest.mark.parametrize("titulo,iso", [
    ("Berlín recuerda a las víctimas", "DEU"),
    ("Tropas en la región etíope de Tigray", "ETH"),
    ("¿Qué advertencias recibió Netanyahu?", "ISR"),
    ("Guatemala: crecida de río Pinula", "GTM"),   # «río» no es Brasil
])
def test_gentilicios_regiones_y_lideres(titulo, iso):
    assert GAZ.pais_en_texto(titulo) == iso


@pytest.mark.parametrize("titulo,iso", [
    ("Russian missile kills 19 in Kyiv", "UKR"),                 # el lugar gana al gentilicio
    ("Ucrania ataca una refinería en Rusia", "RUS"),
    ("Tanker hit by projectiles off Qatar, UKMTO says", "QAT"),
    ("Israel y Hamás negocian una tregua", "ISR"),               # sin preposición: el primero
    ("Saudi Arabia confirms three dead in Houthi strikes on its airports", "SAU"),   # «Houthi» es actor, no lugar
    ("Más de una veintena de muertos por ataques rusos en el norte de Ucrania", "UKR"),
    ("Pro-Palestine groups march in London on October 7 anniversary", "GBR"),
    ("Tanker hit by multiple projectiles off north coast of Qatar", "QAT"),
    ("Children killed as Russian missile kills 19 in block of flats", "RUS"),       # solo hay actor: se usa
])
def test_pais_por_preposicion_de_lugar(titulo, iso):
    assert GAZ.pais_en_texto(titulo) == iso


# ---------------- Bluesky, YouTube y Mastodon ----------------
BSKY = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>CIDOB</title>
<item><link>https://bsky.app/profile/cidobbarcelona.bsky.social/post/3abc</link>
<description>Nuevo an\xc3\xa1lisis: las elecciones en Moldavia y la presi\xc3\xb3n de Rusia sobre la frontera oriental de la UE. Lee el informe completo aqu\xc3\xad.</description>
<pubDate>08 Oct 2026 10:00 +0000</pubDate></item></channel></rss>"""

YOUTUBE = b"""<?xml version="1.0" encoding="UTF-8"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
 xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom"><title>Elcano</title>
<entry><title>Seminario: la OTAN y el flanco sur</title><link rel="alternate" href="https://www.youtube.com/watch?v=abc123"/>
<published>2026-10-08T09:00:00+00:00</published><updated>2026-10-08T11:00:00+00:00</updated>
<media:group><media:title>x</media:title><media:description>Debate sobre seguridad en el Mediterr\xc3\xa1neo y el Sahel.</media:description></media:group>
</entry></feed>"""

MASTODON = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>#geopolitics</title>
<item><guid>https://mastodon.social/@persona/1</guid><link>https://mastodon.social/@persona/1</link>
<pubDate>Thu, 08 Oct 2026 10:00:00 +0000</pubDate>
<description>&lt;p&gt;Opini\xc3\xb3n personal: Taiwan and China naval drills raise tension near the strait&lt;/p&gt;</description></item>
<item><link>https://mastodon.social/@otra/2</link><pubDate>Thu, 08 Oct 2026 10:00:00 +0000</pubDate>
<description>Geopolitics is fascinating, no place mentioned</description></item>
</channel></rss>"""


def test_bluesky_sin_titulo_usa_la_primera_frase():
    c = F.parsear_rss(BSKY, {"nombre": "CIDOB (Bluesky)", "tipo": "analisis", "modo": "titulo_desde_texto"})[0]
    assert c["titulo"] == "Nuevo análisis: las elecciones en Moldavia y la presión de Rusia sobre la frontera oriental de la UE."
    assert c["url"].startswith("https://bsky.app/") and c["fecha_utc"] == "2026-10-08T10:00:00Z"


def test_primera_frase_corta_en_palabra_completa():
    assert F.primera_frase("palabra " * 40, maximo=30).endswith("…")
    assert len(F.primera_frase("palabra " * 40, maximo=30)) <= 31


def test_youtube_atom_con_descripcion_media_y_fecha_de_publicacion():
    c = F.parsear_rss(YOUTUBE, {"nombre": "Elcano (YouTube)", "tipo": "analisis", "max_items": 15})[0]
    assert c["url"] == "https://www.youtube.com/watch?v=abc123"
    assert c["fecha_utc"] == "2026-10-08T09:00:00Z"
    assert "Sahel" in c["texto_clasificar"]


def test_mastodon_solo_enlace_sin_texto_ni_autor_publicado():
    feed = {"nombre": "Mastodon #geopolitics", "tipo": "red_social", "modo": "solo_enlace", "etiqueta": "geopolitics", "idioma": "en"}
    cands = F.parsear_rss(MASTODON, feed)
    assert len(cands) == 2 and all(c["anonimo"] for c in cands)
    eventos, desc = _procesar(cands)
    assert len(eventos) == 1 and desc["red_social_sin_pais"] == 1
    e = eventos[0]
    assert e["titulo"].startswith("Publicación pública en Mastodon con #geopolitics sobre ")
    assert e["tipo_fuente"] == "red_social" and e["actores"] == []
    publicado = json.dumps(e, ensure_ascii=False)
    assert "Opinión personal" not in publicado and "naval drills" not in publicado and "persona" not in e["titulo"]


def test_mastodon_nunca_va_a_la_ia():
    feed = {"nombre": "Mastodon #geopolitics", "tipo": "red_social", "modo": "solo_enlace", "etiqueta": "geopolitics"}
    vistos = {}
    R.procesar(F.parsear_rss(MASTODON, feed), [], CFG, T, GAZ, PAISES, CLS, TAX, resumidor=lambda ev, textos: vistos.update(textos))
    assert vistos == {}


def test_robots_txt_se_respeta():
    F._ROBOTS.clear()
    reglas = "User-agent: *\nDisallow: /privado/\n"
    assert F.permitido_por_robots("https://ej.org/feed.xml", leer=lambda u: reglas)
    assert not F.permitido_por_robots("https://ej.org/privado/feed.xml", leer=lambda u: reglas)
    F._ROBOTS.clear()


def test_feeds_nuevos_configurados():
    ids = {f["id"]: f for f in CFG["rss"]}
    assert ids["mastodon_geopolitics"]["modo"] == "solo_enlace"
    assert ids["cidob_bluesky"]["modo"] == "titulo_desde_texto"
    assert "youtube.com/feeds" in ids["elcano_youtube"]["url"]


def test_fuentes_humanitarias_sin_datos_personales():
    import fuentes as F
    oms = F.oms_brotes({"value": [{"Title": "Ebola disease - Democratic Republic of the Congo", "UrlName": "2026-DON619",
                                   "PublicationDateAndTime": "2026-10-08T16:06:26Z", "Summary": "texto largo que no se guarda"}]})
    assert oms[0]["url"].endswith("/2026-DON619") and oms[0]["fecha_utc"] == "2026-10-08T16:06:26Z" and oms[0]["resumen"] is None
    go = F.ifrc_emergencias({"results": [{"id": 7, "name": "Paraguay: Population Movement", "dtype": {"name": "Population Movement"},
        "countries": [{"iso3": "PRY", "name": "Paraguay"}], "ifrc_severity_level_display": "Yellow", "disaster_start_date": "2026-10-09T00:00:00Z",
        "field_reports": [{"contacts": [{"name": "Persona", "email": "a@b.org", "phone": "123"}]}]}]})
    c = go[0]
    assert (c["pais_iso3"], c["severidad"], c["area_sugerida"], c["url"]) == ("PRY", 2, "demografia", "https://go.ifrc.org/emergencies/7")
    texto = str(go)
    assert "a@b.org" not in texto and "Persona" not in texto and "123" not in texto


# ---------------- Medios mexicanos ----------------
RSS_MX = b"""<?xml version="1.0"?><rss><channel>
<item><title>Detectan toma clandestina de huachicol en ducto de Pemex en Hidalgo</title><link>https://example.mx/n1</link>
<pubDate>Wed, 08 Oct 2026 09:00:00 GMT</pubDate></item>
<item><title>Brasil y Argentina firman acuerdo comercial</title><link>https://example.mx/n2</link>
<pubDate>Wed, 08 Oct 2026 09:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_medio_mexicano_ubica_en_mexico_si_no_nombra_otro_pais():
    feed = {**FEED, "nombre": "Medio mexicano", "pais_defecto": "MEX"}
    eventos, _ = _procesar(F.parsear_rss(RSS_MX, feed))
    por = {e["url"]: e for e in eventos}
    huachicol = por["https://example.mx/n1"]
    assert huachicol["pais_iso3"] == "MEX" and huachicol["area_principal"] == "energia"
    assert "petroleo_gas" in huachicol["subtemas"]
    assert por["https://example.mx/n2"]["pais_iso3"] != "MEX"


def test_priorizar_limita_gdelt_sin_desplazar_notas():
    base = {"severidad": 3, "fuentes": [{}], "fecha_utc": "2026-10-08T09:00:00Z"}
    gd = [{**base, "id": f"g{i}", "fuente": "GDELT 2.0", "severidad": 4} for i in range(10)]
    notas = [{**base, "id": f"n{i}", "fuente": "Medio"} for i in range(5)]
    out = R.priorizar(gd + notas, 8, max_gdelt=3)
    assert sum(e["fuente"].startswith("GDELT") for e in out) == 3
    assert sum(not e["fuente"].startswith("GDELT") for e in out) == 5


def test_titular_demasiado_corto_se_descarta_sin_tumbar_la_ingesta():
    # 17-dic-2026: «G-20» (4 caracteres) no pasaba el esquema y la ingesta fallaba cada hora sin publicar nada.
    cands = _candidatos()
    corto = {**F.parsear_rss(RSS, FEED)[0], "titulo": "G-20", "url": "https://example.org/g20"}
    eventos, desc = _procesar(cands + [corto])
    assert all(e["url"] != "https://example.org/g20" for e in eventos)
    assert desc.get("titulo_corto") == 1
    assert validar(_data(eventos), TAX) == []
