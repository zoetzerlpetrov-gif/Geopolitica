#!/usr/bin/env python3
"""Índice oficial AIRE Y SALUD de la Zona Metropolitana del Valle de México (SIMAT, SEDEMA CDMX), cada hora.

El indicador «Calidad del aire en la CDMX» mostraba solo el US AQI de Sensor.Community: en la CDMX hay 2 sensores
ciudadanos a ~13 km del centro y es un promedio de 24 h, así que casi no cambia y puede diferir mucho del dato
oficial (4-dic-2026 10:00: SIMAT «MALA» por PM10 y PM2.5; sensores: US AQI 52).
Se lee una sola página pública (último reporte horario) y se guardan solo hechos: hora del reporte, categoría
del índice, contaminantes, riesgo y la categoría de cada estación. Respeta robots.txt (sin robots.txt = permitido).
Salida: vivos/aire_simat.json (si falla, se conserva el anterior).
"""
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "ingest"))
import fuentes as F  # noqa: E402

URL = "http://www.aire.cdmx.gob.mx/ultima-hora-reporte.php"
OUT = os.path.join(ROOT, "vivos", "aire_simat.json")
# Categorías del índice AIRE Y SALUD (NOM-172-SEMARNAT-2019): imagen de la tabla → (nivel 0–5, etiqueta).
CATEGORIAS = {"buena": (0, "Buena"), "aceptable": (1, "Aceptable"), "mala": (2, "Mala"), "muy-mala": (3, "Muy mala"),
              "extremadamente-mala": (4, "Extremadamente mala"), "peligrosa": (5, "Peligrosa")}
POR_ETIQUETA = {v[1].upper(): k for k, v in CATEGORIAS.items()}


def _texto(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def leer(pagina):
    """HTML del último reporte → dict con hora, índice general y estaciones; None si la página no trae el índice."""
    m = re.search(r"AIRE Y SALUD:\s*<strong>([^<]+)</strong>", pagina)
    if not m:
        return None
    indice = _texto(m.group(1)).upper()
    clave = POR_ETIQUETA.get(indice)
    hora = _texto((re.search(r'id="textohora">(.*?)</div>', pagina, re.S) or [None, ""])[1])
    cont = _texto((re.search(r"Contaminante\(s\):(.*?)</div>", pagina, re.S) or [None, ""])[1])
    riesgo = _texto((re.search(r"Riesgo:(.*?)</div>", pagina, re.S) or [None, ""])[1])
    estaciones, entidad = [], "CDMX"
    for fila in re.findall(r"<tr>(.*?)</tr>", pagina, re.S):
        if "Estado de M" in fila and "colspan" in fila:
            entidad = "Estado de México"
            continue
        celdas = re.findall(r"<td[^>]*>(.*?)</td>", fila, re.S)
        img = re.search(r"colores/([a-z-]+)\.svg", fila)
        if len(celdas) < 4 or not img or not re.fullmatch(r"[A-Z]{3}", _texto(celdas[0])):
            continue
        cat = CATEGORIAS.get(img.group(1))
        estaciones.append({"clave": _texto(celdas[0]), "lugar": _texto(celdas[1]), "entidad": entidad,
                           "nivel": cat[0] if cat else None, "categoria": cat[1] if cat else "Sin dato", "parametros": _texto(celdas[3])})
    return {"hora_reporte": hora, "indice": CATEGORIAS[clave][1] if clave else indice.capitalize(),
            "nivel": CATEGORIAS[clave][0] if clave else None, "contaminantes": cont, "riesgo": riesgo.capitalize(), "estaciones": estaciones}


def main():
    if os.path.exists(OUT):
        try:
            gen = datetime.strptime(json.load(open(OUT, encoding="utf-8"))["generado_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - gen).total_seconds() < 45 * 60:
                print("SIMAT: reporte reciente; se conserva (una consulta por hora)")
                return 0
        except (OSError, ValueError, KeyError):
            pass
    if not F.permitido_por_robots(URL):
        print("SIMAT: robots.txt no lo permite; se omite")
        return 0
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": F.UA})
        with urllib.request.urlopen(req, timeout=40) as r:
            datos = leer(r.read().decode("latin-1"))
    except Exception as e:  # noqa: BLE001
        print(f"SIMAT: {e}; se conserva el anterior")
        return 0
    if not datos:
        print("SIMAT: la página no trae el índice; se conserva el anterior")
        return 0
    datos = {"generado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "fuente": "SIMAT, SEDEMA (Gobierno de la CDMX)", "url": "https://www.aire.cdmx.gob.mx/", **datos}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    print(f"SIMAT {datos['hora_reporte']}: {datos['indice']} ({datos['contaminantes']}); {len(datos['estaciones'])} estaciones")
    return 0


if __name__ == "__main__":
    sys.exit(main())
