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
