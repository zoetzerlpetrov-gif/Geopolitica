"""Mapa con marcador en las escenas de nota (tools/noticiero_video/mapa.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video"))
from mapa import mapa_de, ubicar  # noqa: E402


def test_ciudad_y_estado_de_mexico():
    assert ubicar("Edomex: segunda orden contra exalcaldesa de Valle de Bravo")["lugar"] == "Valle de Bravo, Estado de México"
    assert ubicar("Ataque en Culiacán")["precision"] == "ciudad"
    assert ubicar("Lluvias en Guerrero")["lugar"] == "Guerrero"


def test_no_inventa_lugares():
    assert ubicar("Vicente Guerrero propone reforma") is None  # apellido, no estado
    assert ubicar("Gobierno de México anuncia plan") is None  # «México» solo no basta
    assert ubicar("Récord de ventas de chile en nogada") is None
    assert ubicar("Alcaldesa de Malinalco pide licencia") is None  # no está en el nomenclátor: sin mapa


def test_pais_que_aparece_primero_y_siglas():
    assert ubicar("Rusia y Ucrania negocian")["iso3"] == "RUS"
    assert ubicar("Aranceles de EU a China")["lugar"] == "Estados Unidos"
    assert ubicar("Elecciones en Chile")["iso3"] == "CHL"


def test_dibujo_y_secciones():
    m = mapa_de("Israel bombardea Gaza", "geopolitica")
    assert m["lugar"] == "Israel" and m["resalta"].startswith("M") and 0 <= m["x"] <= m["ancho"] and 0 <= m["y"] <= m["alto"]
    assert mapa_de("Moda de Italia conquista París", "belleza_moda") is None  # en moda el país es adorno
    r = mapa_de("Sismo en Oaxaca", "eventos_impacto", ancho=936, alto=330)
    assert (r["ancho"], r["alto"]) == (936, 330) and 0 <= r["x"] <= 936 and 0 <= r["y"] <= 330
