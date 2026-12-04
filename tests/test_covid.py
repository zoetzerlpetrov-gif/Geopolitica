import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "salud"))
import covid as C  # noqa: E402

AHORA = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)
PAGINA = """<div>Currently circulating variants of interest (VOIs) (as of 2 December 2024)</div>
<table><tr><th>Pango lineage</th><th>Clade</th><th>Features</th><th>Earliest</th><th>Designation</th></tr>
<tr><td>JN.1 #</td><td>24A</td><td>BA.2.86 + S:L455S</td><td>25-08-2023</td><td>18-12-2023 <a href="/docs/jn1.pdf">JN.1 Initial Risk Evaluation</a></td></tr></table>
<div>Currently circulating variants under monitoring (VUMs) (as of 19 November 2026)</div>
<table><tr><th>Pango lineage</th><th>Clade</th><th>Features</th><th>Earliest</th><th>Designation</th></tr>
<tr><td>XFG</td><td>25C</td><td>JN1 + S:T22N</td><td>27-01-2025</td><td>25-06-2025 XFG Initial Risk Evaluation</td></tr>
<tr><td>PJ.2.1</td><td></td><td>MC.10.1.7 + M:H155N</td><td>25-05-2026</td><td>19-11-2026 <a href="https://www.who.int/pj21.pdf">PJ.2.1</a></td></tr></table>"""
FILAS = [{"usa_or_hhsregion": "USA", "week_ending": "2026-10-24 00:00:00", "variant": "PJ.2.1", "share": "0.196"},
         {"usa_or_hhsregion": "USA", "week_ending": "2026-10-24 00:00:00", "variant": "XFG.1.1", "share": "0.033"},
         {"usa_or_hhsregion": "USA", "week_ending": "2026-10-24 00:00:00", "variant": "TA.1", "share": "0.12"},
         {"usa_or_hhsregion": "USA", "week_ending": "2026-10-24 00:00:00", "variant": "Other", "share": "0.01"},
         {"usa_or_hhsregion": "USA", "week_ending": "2026-09-26 00:00:00", "variant": "PJ.2.1", "share": "0.085"},
         {"usa_or_hhsregion": "USA", "week_ending": "2026-09-26 00:00:00", "variant": "XFG.1.1", "share": "0.05"},
         {"usa_or_hhsregion": "10", "week_ending": "2026-10-24 00:00:00", "variant": "SW.2", "share": "0.9"}]


def test_lee_las_listas_de_la_oms():
    o = C.oms_variantes(PAGINA)
    assert [v["linaje"] for v in o["voi"]] == ["JN.1"] and o["voi"][0]["url"] == "https://www.who.int/docs/jn1.pdf"
    assert [v["linaje"] for v in o["vum"]] == ["XFG", "PJ.2.1"]
    assert o["vum"][1]["designada"] == "2026-11-19" and o["al_dia"]["vum"] == "19 November 2026"


def test_proporciones_de_los_cdc_comparan_con_el_periodo_anterior():
    c = C.cdc_proporciones(FILAS)
    assert c["periodo"] == "2026-10-24" and c["anterior"] == "2026-09-26"
    pj = c["linajes"][0]
    assert pj == {"linaje": "PJ.2.1", "pct": 19.6, "antes": 8.5, "cambio": 11.1, "nuevo": False}
    assert next(x for x in c["linajes"] if x["linaje"] == "TA.1")["nuevo"] is True
    assert all(x["linaje"] != "Other" and x["linaje"] != "SW.2" for x in c["linajes"])
    assert C.cdc_proporciones([]) is None


def test_estatus_por_ancestro_y_nivel():
    o = C.oms_variantes(PAGINA)
    assert C.estatus_oms("XFG.1.1", o)[0] == "VUM" and C.estatus_oms("XFG.1.1", o)[1]["linaje"] == "XFG"
    assert C.estatus_oms("XFGX.1", o) is None and C.estatus_oms("SW.2", o) is None
    valor, motivos = C.nivel(o, C.cdc_proporciones(FILAS), AHORA)
    assert valor == "atención"
    assert any("PJ.2.1" in m and "2026-11-19" in m for m in motivos) and any("8.5 % a 19.6 %" in m for m in motivos)
    assert C.nivel({"voc": [{"linaje": "ZZ.1"}]}, None, AHORA)[0] == "alto"
    assert C.nivel({"vum": [{"linaje": "XFG", "designada": "2025-06-25"}]}, None, AHORA)[0] == "bajo"


def test_explicacion_con_reglas_fijas():
    o, c = C.oms_variantes(PAGINA), C.cdc_proporciones(FILAS)
    e = C.explicar("PJ.2.1, la variante de COVID-19 que se expande por 18 países", o, c)
    assert "variante bajo monitoreo (VUM) desde el 2026-11-19" in e and "19.6 %" in e
    assert "no aparece en las listas" in C.explicar("New strain SW.2 detected", o, c)
    assert "más casos u hospitalizaciones" in C.explicar("Worcester hospital reports steep rise in flu and Covid", o, c)
    e2 = C.explicar("New COVID variant spreads across 18 countries", o, c)
    assert "No nombra la variante" in e2 and "PJ.2.1 (VUM, 2026-11-19)" in e2 and "probable" in e2
    assert "vacunas" in C.explicar("Nueva vacuna contra COVID", o, c)


def test_noticias_traduce_reusa_y_detecta_portugues():
    salud = {"features": [{"properties": {"enfermedad": "COVID-19", "state": "EUA", "enlaces": [
        {"title": "COVID-19 activity rising with new variant spreading", "url": "https://a/1", "source": "a.com", "date": "2026-12-04T10:00:00Z"},
        {"title": "COVID-19 activity rising with new variant spreading – Brandon Sun", "url": "https://b/1", "source": "b.com", "date": "2026-12-04T09:00:00Z"},
        {"title": "Casos graves de Covid-19 aumentam em dez estados", "url": "https://c/1", "source": "c.br", "date": "2026-12-04T08:00:00Z"},
        {"title": "Nota vieja de COVID", "url": "https://d/1", "source": "d.mx", "date": "2026-11-01T08:00:00Z"}]}},
        {"properties": {"enfermedad": "Dengue", "enlaces": [{"title": "x", "url": "https://e/1", "date": "2026-12-04T08:00:00Z"}]}}]}
    pedidos = []
    def traducir(t):
        pedidos.append(t)
        return "La actividad de COVID-19 sube con una nueva variante" if t.startswith("COVID") else "Casos graves de COVID-19 aumentan en diez estados"
    idioma = lambda t: "en" if t.startswith("COVID") else "es"  # noqa: E731  (el detector confunde el portugués)
    n = C.noticias(salud, AHORA, None, traducir, idioma)
    assert [x["url"] for x in n] == ["https://a/1", "https://c/1"]  # sin duplicado sindicado, sin nota vieja ni dengue
    assert n[0]["titulo"].startswith("La actividad") and n[0]["traducido"] and n[0]["original"].startswith("COVID")
    assert n[1]["idioma"] == "pt" and n[1]["traducido"]
    # La siguiente corrida reusa la traducción sin volver a llamar a la IA.
    pedidos.clear()
    n2 = C.noticias(salud, AHORA, n, traducir, idioma)
    assert not pedidos and n2[0]["titulo"] == n[0]["titulo"]
    # Sin IA: el titular queda en su idioma, marcado.
    n3 = C.noticias(salud, AHORA, None, None, idioma)
    assert n3[0]["titulo"].startswith("COVID") and n3[0]["traducido"] is False and n3[0]["idioma"] == "en"
