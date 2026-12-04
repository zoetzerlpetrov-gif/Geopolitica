"""Índice oficial AIRE Y SALUD del SIMAT: lectura del reporte horario (sin red)."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "clima"))
import aire_simat as S  # noqa: E402

PAGINA = """<div id="textohora">10:00 h,
    viernes 04 de diciembre de 2026
  </div>
<div>&Iacute;ndice AIRE Y SALUD: <strong>MALA</strong>&nbsp<span>&#9679;</span></div>
<div>Contaminante(s): PM<sub>10</sub>,PM<sub>2.5</sub></div>
<div>Riesgo: ALTO</div>
<table>
<tr><td colspan="5"><strong>CDMX</strong></td></tr>
<tr><td align="center"><strong>AJM</strong></td><td>Tlalpan</td><td><img src="images/reportes/colores/aceptable.svg" /></td><td>PM2.5</td></tr>
<tr><td align="center"><strong>BJU</strong></td><td>Benito Ju&aacute;rez</td><td><img src="images/reportes/colores/mala.svg" /></td><td>PM2.5</td></tr>
<tr><td align="center"><strong>SFE</strong></td><td>Cuajimalpa</td><td><img src="images/reportes/colores/sin.svg" /></td><td></td></tr>
<tr><td colspan="5"><strong>Estado de M&eacute;xico</strong></td></tr>
<tr><td align="center"><strong>XAL</strong></td><td>Ecatepec</td><td><img src="images/reportes/colores/buena.svg" /></td><td>NO2</td></tr>
</table>"""


def test_lee_indice_y_estaciones():
    d = S.leer(PAGINA)
    assert d["indice"] == "Mala" and d["nivel"] == 2 and d["riesgo"] == "Alto" and d["contaminantes"] == "PM10,PM2.5"
    assert d["hora_reporte"] == "10:00 h, viernes 04 de diciembre de 2026"
    est = {e["clave"]: e for e in d["estaciones"]}
    assert est["BJU"]["lugar"] == "Benito Juárez" and est["BJU"]["nivel"] == 2 and est["BJU"]["entidad"] == "CDMX"
    assert est["SFE"]["nivel"] is None and est["SFE"]["categoria"] == "Sin dato"
    assert est["XAL"]["entidad"] == "Estado de México" and est["XAL"]["categoria"] == "Buena"


def test_pagina_sin_indice():
    assert S.leer("<html>mantenimiento</html>") is None


PORTADA = """<div id='colorhnc2' class='oculto' style='background:url(images/hnc/hnc/azul.gif);'><strong>9 y 0</strong></div>
<a class='slideshow' href='https://www.aire.cdmx.gob.mx/contingencias/notas/comunicado54_12022026.pdf' target='_blank'>
  <img src='contingencias/thumbs/thumb.jpg' alt='x'><h3>SE MANTIENE LA FASE I DE CONTINGENCIA AMBIENTAL ATMOSFÉRICA POR OZONO EN LA ZONA METROPOLITANA DEL VALLE DE MÉXICO</h3></a>"""


def test_contingencia_y_hoy_no_circula():
    from datetime import datetime, timezone
    d = S.leer_portada(PORTADA)
    c = d["contingencia"]
    assert d["hoy_no_circulan"] == "9 y 0"
    assert c["fase"] == "Fase I" and c["contaminante"] == "ozono" and c["accion"] == "mantiene" and c["boletin"] == 54
    publicado = datetime(2026, 12, 4, 16, 22, tzinfo=timezone.utc)
    assert S.fechar(dict(c), publicado, datetime(2026, 12, 4, 19, 0, tzinfo=timezone.utc))["vigente"] is True
    # Un boletín de hace días ya no cuenta como vigente aunque siga en la portada.
    assert S.fechar(dict(c), publicado, datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc))["vigente"] is False
    suspendida = S.leer_portada(PORTADA.replace("SE MANTIENE", "SE SUSPENDE"))["contingencia"]
    assert S.fechar(suspendida, publicado, datetime(2026, 12, 4, 19, 0, tzinfo=timezone.utc))["vigente"] is False


def test_pronostico_nd():
    p = '<div id="pronosticoaire"><div>AIRE Hoy:</div><div>MALA</div><div>Ma&ntilde;ana:</div><div>N/D</div>\n</div>\n</div>'
    assert S.pronostico(p) == {"hoy": "Mala", "manana": None}


def test_concentraciones_por_estacion_toma_la_ultima_hora_con_dato():
    pagina = """<table><tr><td>Promedios horarios de O3 ppb.</td></tr>
    <tr><th>&nbsp;Fecha&nbsp;</th><th>Hora</th><th>ACO</th><th>AJM</th><th>BJU</th><th>MER</th><th>PED</th><th>TLI</th></tr>
    <tr><td>04-12-2026</td><td>14</td><td>103</td><td>124</td><td>nr</td><td>90</td><td>88</td><td>140</td></tr>
    <tr><td>04-12-2026</td><td>15</td><td>107</td><td>145</td><td>nr</td><td>95</td><td>99.5</td><td>155</td></tr>
    <tr><td>04-12-2026</td><td>16</td><td>nr</td><td>nr</td><td>nr</td><td>nr</td><td>nr</td><td>nr</td></tr></table>"""
    r = S.concentraciones(pagina)
    assert r == {"fecha": "2026-12-04", "hora": 15, "valores": {"ACO": 107, "AJM": 145, "MER": 95, "PED": 99.5, "TLI": 155}}
    assert S.concentraciones("<html>sin tabla</html>") is None


def test_leer_concentraciones_el_dia_1_usa_el_mes_anterior_si_aun_no_hay_dato():
    from datetime import datetime, timezone
    pedidos = []

    def bajar(url):
        pedidos.append(url)
        if "qmes=11" in url:
            return "<tr><th>Fecha</th><th>Hora</th><th>A</th><th>B</th><th>C</th><th>D</th><th>E</th></tr><tr><td>30-11-2026</td><td>24</td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td></tr>"
        return "<html></html>"
    r = S.leer_concentraciones(datetime(2026, 12, 1, 7, tzinfo=timezone.utc), bajar=bajar)
    assert set(r) == {"o3", "pm2", "pm10"} and r["o3"]["fecha"] == "2026-11-30" and r["o3"]["unidad"] == "ppb"
    assert any("anio=2026&qmes=12" in u for u in pedidos)


def test_titulares_de_contingencia_que_siguen_vigentes_o_terminan():
    from datetime import datetime, timezone
    pub, ahora = datetime(2026, 12, 4, 21, 11, tzinfo=timezone.utc), datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)
    def portada(titulo):
        p = f"<a href='contingencias/notas/comunicado55_12022026.pdf'>x</a><h3>{titulo}</h3>"
        return S.fechar(S.leer_portada(p)["contingencia"], pub, ahora)
    assert portada("CONTINÚA LA FASE I DE CONTINGENCIA AMBIENTAL ATMOSFÉRICA POR OZONO")["vigente"] is True
    assert portada("SE ACTIVA LA FASE I DE CONTINGENCIA AMBIENTAL ATMOSFÉRICA POR OZONO")["vigente"] is True
    assert portada("SE SUSPENDE LA FASE I DE CONTINGENCIA AMBIENTAL ATMOSFÉRICA POR OZONO")["vigente"] is False
    assert portada("CONCLUYE LA FASE I DE CONTINGENCIA AMBIENTAL")["vigente"] is False
