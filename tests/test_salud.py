"""Salud: brotes oficiales (OMS, CDC, ECDC) y señales en noticias (GDELT). Textos de ejemplo tomados de las fuentes (octubre de 2026)."""
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "salud"))
import salud as S  # noqa: E402

AHORA = datetime(2026, 10, 17, tzinfo=timezone.utc)


def test_titulares_de_brotes():
    assert S.tipo_de_titulo("Dengue cases surge in Mexico")[0] == "dengue"
    assert S.tipo_de_titulo("Brote de cólera deja 12 muertos en Haití")[0] == "colera"
    assert S.tipo_de_titulo("Norovirus outbreak sickens 200 on cruise ship")[2] == "gastro"
    assert S.tipo_de_titulo("Lab leak suspected at research facility")[0] == "laboratorio"
    assert S.tipo_de_titulo("Yakima County resident tests positive for avian influenza")[0] == "aviar"
    # Sin contexto de brote o con otro sentido: no cuenta.
    assert S.tipo_de_titulo("Flu season tips for families") is None
    assert S.tipo_de_titulo("Stock price of vaccine maker drops after flu cases rise") is None
    assert S.tipo_de_titulo("New computer virus spreads through email") is None


def test_paises_por_nombre_y_alias():
    P = S.Paises()
    assert P.ubicar("Kingdom of Saudi Arabia")[4] == "SAU"
    assert P.ubicar("the Russian Federation")[4] == "RUS"
    assert P.ubicar("Colombia")[4] == "COL"  # no Colombo (Sri Lanka)
    assert P.ubicar("Bolivia")[4] == "BOL"
    assert P.ubicar("Ebola disease outbreak in the Democratic Republic of the Congo")[4] == "COD"
    assert P.ubicar("Republic of the Congo")[4] == "COG"
    assert P.ubicar("Niger")[4] == "NER" and P.ubicar("Nigeria")[4] == "NGA"
    assert P.ubicar("Weekly threats report") is None


def test_oms_un_punto_por_pais_y_ventana():
    d = {"value": [{"UrlName": "a", "PublicationDateAndTime": "2026-10-15T16:00:00Z", "Title": "Middle East respiratory syndrome coronavirus - Kingdom of Saudi Arabia"},
                   {"UrlName": "b", "PublicationDateAndTime": "2026-10-08T15:16:26Z", "Title": "Ebola disease caused by Bundibugyo virus - Democratic Republic of the Congo"},
                   {"UrlName": "c", "PublicationDateAndTime": "2025-01-01T00:00:00Z", "Title": "Cholera - Haiti"}]}
    f = S.oms(d, S.Paises(), AHORA)
    assert [x["properties"]["enf_id"] for x in f] == ["mers", "ebola"]
    assert f[1]["properties"]["grupo"] == "grave" and f[1]["properties"]["nivel"] == 3
    assert f[0]["properties"]["url"].endswith("/item/a")


RSS_CDC = b"""<?xml version="1.0"?><rss><channel>
<item><title>Level 1 - Global Dengue</title><link>https://wwwnc.cdc.gov/travel/notices/level1/dengue-global</link>
<description><![CDATA[Dengue is a year-round risk. Country List :  Colombia, Vietnam, Bolivia, Colombia Country List :  Colombia]]></description><pubDate>Thu, 02 Oct 2026 04:00:00 GMT</pubDate></item>
<item><title>Level 2 - Chikungunya in Cuba</title><link>https://x</link><description>Outbreak</description><pubDate>Thu, 02 Oct 2026 04:00:00 GMT</pubDate></item>
<item><title>Travel notices overview</title><link>https://y</link><description></description><pubDate></pubDate></item>
</channel></rss>"""


def test_cdc_paises_y_nivel():
    f = S.cdc(RSS_CDC, S.Paises(), AHORA)
    paises = [(x["properties"]["pais_iso3"], x["properties"]["nivel_cdc"]) for x in f]
    assert paises == [("COL", 1), ("VNM", 1), ("BOL", 1), ("CUB", 2)]  # sin repetir Colombia
    assert f[-1]["properties"]["enfermedad"] == "Chikungunya" and f[-1]["properties"]["date"] == "2026-10-02T04:00:00Z"


def test_ecdc_ubica_por_titulo():
    rss = b"""<rss><channel><item><title>Ebola disease outbreak in the Democratic Republic of the Congo</title><link>https://ecdc/x</link>
    <pubDate>Wed, 14 Oct 2026 17:36:21 +0200</pubDate></item><item><title>Communicable disease threats report, week 41</title><link>https://ecdc/y</link>
    <pubDate>Wed, 14 Oct 2026 17:36:21 +0200</pubDate></item></channel></rss>"""
    f = S.ecdc(rss, S.Paises(), AHORA)
    assert len(f) == 1 and f[0]["properties"]["pais_iso3"] == "COD" and f[0]["properties"]["date"] == "2026-10-14T15:36:21Z"


def _fila(titulo, url="https://medio.example/nota"):
    f = [""] * 27
    f[1], f[3], f[4], f[26] = "20261016233000", "medio.example", url, f"<PAGE_TITLE>{titulo}</PAGE_TITLE>"
    return f


def test_noticia_corta_el_nombre_del_medio_y_prefiere_el_pais():
    ft = S.fila_a_feature(_fila("Kenya records third Ebola case, linked to first patient who died - Grenada Chronicle – Daily news"), "ingles")
    assert ft and ft["properties"]["pais_iso3"] == "KEN" and ft["properties"]["enfermedad"] == "Ébola" and ft["properties"]["severe"]
    assert S.fila_a_feature(_fila("Flu season tips for families"), "ingles") is None


def test_mas_enfermedades_y_comodin_para_brotes_que_empiezan():
    assert S.tipo_de_titulo("Mysterious new virus detected in village in Peru, 3 hospitalized")[0] == "indeterminada"
    assert S.tipo_de_titulo("Brote de bacteria carnívora en Japón deja 5 muertos")[0] == "estreptococo"
    assert S.tipo_de_titulo("Superbug Candida auris outbreak at hospital")[0] == "superbacteria"
    assert S.tipo_de_titulo("Swine flu H1N2v case detected in Ohio")[0] == "porcina"
    assert S.tipo_de_titulo("Brote de paperas en escuela de Monterrey")[0] == "paperas"
    assert S.tipo_de_titulo("Virus spreads among cattle in Brazil")[0] == "otra_infeccion"
    assert S.tipo_de_titulo("Antivirus software update") is None
    assert S.HORAS_OFICIAL == 6


def test_dr_congo_no_es_republica_del_congo():
    ft = S.fila_a_feature(_fila("WHO Reports 5900 Ebola Deaths In DR Congo, 94 Attacks On Health Facilities"), "ingles")
    assert ft["properties"]["pais_iso3"] == "COD"


def test_vigilancia_en_curso_nuevos_y_eco():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "salud"))
    import vigilancia as V
    from datetime import datetime, timezone
    ahora = datetime(2026, 11, 28, 18, tzinfo=timezone.utc)
    pt = lambda **p: {"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]}, "properties": p}  # noqa: E731
    noticias = {"features": [
        pt(enfermedad="Ébola", kind="ebola", grupo="grave", severe=True, state="Kinshasa", pais_iso3="COD", notas=120, date="2026-11-28T10:00:00Z", desde="2026-11-10T00:00:00Z", url="u1", source="m1"),
        pt(enfermedad="Ébola", kind="ebola", grupo="grave", severe=True, state="Canada", pais_iso3="CAN", notas=4, date="2026-11-28T09:00:00Z", desde="2026-11-27T00:00:00Z", url="u2", source="m2"),
        pt(enfermedad="Enfermedad de causa no determinada", kind="indeterminada", grupo="grave", severe=True, state="Loreto", notas=2, date="2026-11-28T08:00:00Z", desde="2026-11-28T01:00:00Z", url="u3", source="m3"),
        pt(enfermedad="Dengue", kind="dengue", grupo="vectores", state="Mérida", notas=30, date="2026-11-20T08:00:00Z", desde="2026-11-01T00:00:00Z", url="u4", source="m4"),  # fuera de 72 h
    ]}
    lista = V.focos(None, noticias, ahora=ahora)
    assert [x["kind"] for x in lista] == ["ebola", "indeterminada", "ebola"]  # en curso primero, luego lo nuevo
    assert [x["kind"] for x in V.alerta(lista)] == ["indeterminada"]  # Ébola en Canadá es eco del brote del Congo
    # Para el público: nunca el número de notas o fuentes; sí las cifras del titular y qué hace la enfermedad.
    assert V.frase(lista[1]).endswith("primeros reportes") and V.frase(lista[0]).endswith("brote en curso")
    assert "notas" not in V.voz(lista) and "fluidos" in V.voz(lista)
    assert V.voz(lista).startswith("Vigilancia de brotes") and V.voz([]) == ""
    assert V.lugar_corto("Kano, Kano, Nigeria", "NGA").startswith("Kano, ")


def test_cifras_del_titular_y_lugar_publico():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "salud"))
    import vigilancia as V
    assert V.cifras("WHO Reports 5900 Ebola Deaths In DR Congo") == "5,900 muertes"
    assert V.cifras("En el Congo supera brote de ébola los 12 mil casos") == "12 mil casos"
    assert V.cifras("Measles cases climb to 1,204 in Texas, 3 dead") == "1,204 casos, 3 muertes"
    assert V.cifras("Dengue cases rise") == ""
    # Una ciudad sin el país en el titular se dice tal cual (no se adivina el país).
    assert V.lugar_publico("Santa Bárbara", "HND", "estado", "Santa Barbara outbreak") == "Santa Bárbara"
    assert V.lugar_publico("Kano, Kano, Nigeria", "NGA", "ciudad", "Lassa fever in Kano, Nigeria").startswith("Kano, ")


def test_golpe_de_calor_no_es_brote_y_santa_barbara_no_es_santa_fe():
    t = "Santa Barbara half marathon mystery illness investigation points to heat after 30 runners hospitalized"
    assert S.tipo_de_titulo(t) is None
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "clima"))
    import tornados as T
    assert T.nomenclator().ubicar("Santa Barbara hospital outbreak")[0] != "Santa Fe"
    ft = S.fila_a_feature(_fila("Dengue cases rise in Santa Fe province"), "ingles")
    assert ft["properties"]["pais_iso3"] == "ARG"  # «Dengue» ya no se confunde con Denguélé


def test_no_son_brotes_anuncios_plomeria_ni_fin_de_brote():
    """23-dic-2026: el reel de brotes dijo «Ébola en Kenia: primeros reportes» con notas de que el brote TERMINÓ,
    e «Incidente de bioseguridad en laboratorio» con un anuncio de centrifugadora («Centrifugadora» contiene «fuga»)
    y uno de plomería («Slab-Leak» contiene «lab-leak»)."""
    for t in ["Centrifugadora De Laboratorio INTUBUYING – 8 Tubos De 15 Ml, 4000 RPM",
              "Desert Hot Springs Slab-Leak Detection: A Local Plumber Guide",
              "Kenya declares end of Ebola outbreak after 42-day countdown",
              "Nigerian government declares country Ebola-free after 42 days with no new infections",
              "Kenya Ends First Ebola Outbreak as Congo Epidemic Continues",
              "Kenia declara el fin del brote de ébola"]:
        assert S.tipo_de_titulo(t) is None, t
    assert S.tipo_de_titulo("Lab leak suspected after workers infected in Wuhan")[0] == "laboratorio"
    assert S.tipo_de_titulo("Fuga en laboratorio expone a trabajadores a bacteria")[0] == "laboratorio"
    assert S.tipo_de_titulo("Ebola cases top 13,400 at 7-month mark: Africa CDC")[0] == "ebola"
    assert S.tipo_de_titulo("Marburg outbreak in Ethiopia: 3 deaths confirmed")[0] == "marburgo"


def test_hantavirus_con_su_nombre_y_chapare_region_no_es_virus():
    """25-dic-2026: el reel decía «Fiebre hemorrágica (otra)» para el hantavirus de San Martín de los Andes, y «Alerta roja
    en el Chapare» (crecida de ríos en Bolivia) contaba como fiebre hemorrágica."""
    t = S.tipo_de_titulo("Confirman un caso de hantavirus en San Martín de los Andes y activan el protocolo")
    assert t[0] == "hantavirus" and t[1] == "Hantavirus"
    assert S.tipo_de_titulo("Alerta roja en el Chapare: advierten posibles desbordes de los ríos Ichilo y Chapare") is None
    assert S.tipo_de_titulo("Brote de fiebre hemorrágica deja 3 muertos en Bolivia")[1] == "Fiebre hemorrágica"
    assert all("(otra)" not in n for _, n, _, _ in S.ENFERMEDADES if _ != "otra_infeccion")


def test_vigilancia_reclasifica_notas_viejas_y_junta_el_mismo_brote_por_pais():
    """26-dic-2026: el reel repetía el mismo caso de hantavirus como «Fiebre hemorrágica (otra) en Los Andes»,
    «Hantavirus en Neuquen» y «Fiebre hemorrágica (otra) en Neuquen» (notas guardadas con la clasificación vieja)."""
    import vigilancia as V
    from datetime import datetime, timezone

    def f(enf, titulo, state, notas, url):
        return {"properties": {"enfermedad": enf, "grupo": "grave", "kind": "hemorragica", "title": titulo, "state": state,
                               "pais_iso3": "", "precision": "ciudad", "notas": notas, "url": url,
                               "desde": "2026-12-25T10:00:00Z", "date": "2026-12-25T15:00:00Z"}}
    noticias = {"features": [
        f("Fiebre hemorrágica (otra)", "Confirman caso de hantavirus en San Martín de los Andes", "Los Andes, Mendoza, Argentina", 4, "a"),
        f("Hantavirus", "Alerta sanitaria en Neuquén por hantavirus", "Neuquen, Neuquén, Argentina", 3, "b"),
        f("Fiebre hemorrágica (otra)", "Alerta por hantavirus en Neuquén: joven grave", "Neuquen, Neuquén, Argentina", 3, "c")]}
    fs = V.focos({}, noticias, ahora=datetime(2026, 12, 26, 12, tzinfo=timezone.utc))
    assert len(fs) == 1
    assert fs[0]["enfermedad"] == "Hantavirus" and fs[0]["lugar"] == "Argentina" and fs[0]["notas"] == 10
    assert "(otra)" not in V.frase(fs[0])
