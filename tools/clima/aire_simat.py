#!/usr/bin/env python3
"""Índice oficial AIRE Y SALUD de la Zona Metropolitana del Valle de México (SIMAT, SEDEMA CDMX), cada hora.

El indicador «Calidad del aire en la CDMX» mostraba solo el US AQI de Sensor.Community: en la CDMX hay 2 sensores
ciudadanos a ~13 km del centro y es un promedio de 24 h, así que casi no cambia y puede diferir mucho del dato
oficial (4-dic-2026 10:00: SIMAT «MALA» por PM10 y PM2.5; sensores: US AQI 52).
Se lee una sola página pública (último reporte horario) y se guardan solo hechos: hora del reporte, categoría
del índice, contaminantes, riesgo y la categoría de cada estación. Respeta robots.txt (sin robots.txt = permitido).
También lee la portada (default.php): el boletín más reciente de contingencia de la CAMe (titular, fecha, enlace) y el
«Hoy no circulan» oficial, y el pronóstico de calidad del aire del reporte.
Salida: vivos/aire_simat.json (si falla, se conserva el anterior).
"""
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "ingest"))
import fuentes as F  # noqa: E402

URL = "http://www.aire.cdmx.gob.mx/ultima-hora-reporte.php"
PORTADA = "http://www.aire.cdmx.gob.mx/default.php"  # contingencia vigente (boletín de la CAMe) y Hoy No Circula oficial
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


def pronostico(pagina):
    """Pronóstico de calidad del aire del reporte («AIRE Hoy» y «Mañana»); None donde dice N/D."""
    bloque = (re.search(r'id="pronosticoaire">(.*?)</div>\s*</div>', pagina, re.S) or [None, ""])[1]
    vals = [_texto(v) for v in re.findall(r"<div[^>]*>(.*?)</div>", bloque, re.S)]
    pares = dict(zip(vals[0::2], vals[1::2]))
    limpio = lambda v: None if not v or v.upper() in ("N/D", "ND") else v.capitalize()  # noqa: E731
    return {"hoy": limpio(next((v for k, v in pares.items() if "HOY" in k.upper()), None)),
            "manana": limpio(next((v for k, v in pares.items() if "ANA" in k.upper()), None))}


def leer_portada(pagina):
    """Portada del SIMAT → contingencia del boletín más reciente de la CAMe y Hoy No Circula oficial.

    El boletín se reconoce por su enlace (contingencias/notas/comunicadoN_….pdf) y su titular. Si está vigente lo
    decide fechar() con la fecha de publicación del PDF."""
    out = {"contingencia": None, "hoy_no_circulan": None}
    m = re.search(r"href='([^']*contingencias/notas/comunicado(\d+)_\d+\.pdf)'.*?<h3>(.*?)</h3>", pagina, re.S)
    if m:
        url, num, titulo = m.groups()
        titulo = _texto(titulo)
        fecha = None  # el número del nombre del archivo no es la fecha del boletín (4-dic-2026 se llamaba …_12022026.pdf)
        t = titulo.upper()
        # «Se mantiene», «continúa», «permanece» o «sigue»: la contingencia sigue vigente (boletín 55 del 4-dic-2026: «CONTINÚA LA FASE I…»).
        # Ante un titular desconocido que no diga «suspende» se asume vigente: es preferible avisar de más que de menos.
        accion = ("suspende" if re.search(r"SUSPEND|CONCLUY|TERMINA|LEVANTA|DESACTIVA", t) else
                  "mantiene" if re.search(r"MANTIENE|CONTIN[ÚU]A|PERMANECE|SIGUE|PERSISTE", t) else
                  "activa" if re.search(r"ACTIVA|INICIA|DECLARA", t) else "otra")
        fase = "Fase II" if "FASE II" in t else "Fase I" if "FASE I" in t else "Precontingencia" if "PRECONTINGENCIA" in t else None
        contaminante = "ozono" if "OZONO" in t else "partículas" if "PART" in t else "ozono y partículas" if "COMBINADA" in t else None
        out["contingencia"] = {"titulo": titulo, "fecha": fecha, "boletin": int(num), "fase": fase, "contaminante": contaminante, "accion": accion,
                               "vigente": False,  # lo decide fechar() con la fecha de publicación del boletín
                               "url": url if url.startswith("http") else "https://www.aire.cdmx.gob.mx/" + url.lstrip("/")}
    h = re.search(r"id='colorhnc2'[^>]*>(.*?)</div>", pagina, re.S)
    if h and _texto(h.group(1)):
        out["hoy_no_circulan"] = _texto(h.group(1))
    return out


# Concentraciones oficiales por estación (promedios horarios de la consulta pública del SIMAT): los números que
# sustituyen a los «puntos IMECA», que ya no son el índice oficial. Una consulta por contaminante y por hora.
CONC = "http://www.aire.cdmx.gob.mx/estadisticas-consultas/concentraciones/respuesta.php?qtipo=HORARIOS&parametro={p}&anio={a}&qmes={m:02d}"
PARAMETROS = [("o3", "Ozono (O₃)", "ppb"), ("pm2", "PM2.5", "µg/m³"), ("pm10", "PM10", "µg/m³")]


def _numero(v):
    try:
        x = float(v)
    except ValueError:
        return None
    return int(x) if x.is_integer() else round(x, 1)


def concentraciones(pagina):
    """HTML de «Promedios horarios» → {fecha (AAAA-MM-DD), hora (1–24 del SIMAT), valores {clave: número}} de la
    hora más reciente con dato en al menos 5 estaciones; None si no hay. «nr» = no reportado (se omite)."""
    claves, ultima = None, None
    for fila in re.findall(r"<tr[^>]*>(.*?)</tr>", pagina, re.S):
        celdas = [_texto(c.replace("&nbsp;", " ")) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", fila, re.S)]
        if len(celdas) > 3 and celdas[0] == "Fecha" and celdas[1] == "Hora":
            claves = celdas[2:]
            continue
        if not claves or len(celdas) != len(claves) + 2 or not re.fullmatch(r"\d{2}-\d{2}-\d{4}", celdas[0]):
            continue
        valores = {k: n for k, v in zip(claves, celdas[2:]) if (n := _numero(v)) is not None}
        if len(valores) >= 5:
            d, m, a = celdas[0].split("-")
            ultima = {"fecha": f"{a}-{m}-{d}", "hora": int(celdas[1]), "valores": valores}
    return ultima


def leer_concentraciones(ahora, bajar=None):
    """Consulta el mes en curso (hora de la CDMX); el primer día del mes, si aún no hay dato, el mes anterior."""
    bajar = bajar or _bajar
    local = ahora - timedelta(hours=6)
    meses = [(local.year, local.month)]
    if local.day == 1:
        meses.append((local.year - 1, 12) if local.month == 1 else (local.year, local.month - 1))
    out = {}
    for clave, nombre, unidad in PARAMETROS:
        for a, m in meses:
            url = CONC.format(p=clave, a=a, m=m)
            try:
                dato = concentraciones(bajar(url))
            except Exception as e:  # noqa: BLE001
                print(f"SIMAT concentraciones {clave}: {e}")
                dato = None
            if dato:
                out[clave] = {"nombre": nombre, "unidad": unidad, **dato}
                break
    return out


def fechar(cont, publicado, ahora):
    """Fecha del boletín (Last-Modified del PDF) → vigente si se activa o se mantiene y tiene menos de 30 h."""
    if not cont or not publicado:
        return cont
    cont["fecha"] = publicado.strftime("%Y-%m-%dT%H:%M:%SZ")
    cont["vigente"] = cont["accion"] in ("activa", "mantiene", "otra") and 0 <= (ahora - publicado).total_seconds() < 30 * 3600
    return cont


def _publicado(url):
    """Last-Modified de un archivo con una sola petición HEAD (no se descarga el boletín)."""
    from email.utils import parsedate_to_datetime
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": F.UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        lm = r.headers.get("Last-Modified")
    return parsedate_to_datetime(lm).astimezone(timezone.utc) if lm else None


def _bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": F.UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        crudo = r.read()
    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError:
        return crudo.decode("latin-1")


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
        pagina = _bajar(URL)
        datos = leer(pagina)
        if datos:
            datos["pronostico"] = pronostico(pagina)
    except Exception as e:  # noqa: BLE001
        print(f"SIMAT: {e}; se conserva el anterior")
        return 0
    if not datos:
        print("SIMAT: la página no trae el índice; se conserva el anterior")
        return 0
    try:
        portada = leer_portada(_bajar(PORTADA))
        c = portada.get("contingencia")
        if c and F.permitido_por_robots(c["url"]):
            fechar(c, _publicado(c["url"]), datetime.now(timezone.utc))
        datos.update(portada)
    except Exception as e:  # noqa: BLE001
        print(f"SIMAT portada: {e}")
    if F.permitido_por_robots(CONC.format(p="o3", a=2026, m=1)):
        datos["concentraciones"] = leer_concentraciones(datetime.now(timezone.utc))
    datos = {"generado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "fuente": "SIMAT, SEDEMA (Gobierno de la CDMX)", "url": "https://www.aire.cdmx.gob.mx/", **datos}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    c = datos.get("contingencia") or {}
    resumen = ", ".join(f"{k} {v['fecha']} h{v['hora']} ({len(v['valores'])} est.)" for k, v in (datos.get("concentraciones") or {}).items()) or "sin dato"
    print(f"SIMAT {datos['hora_reporte']}: {datos['indice']} ({datos['contaminantes']}); {len(datos['estaciones'])} estaciones; "
          f"contingencia {'VIGENTE ' + str(c.get('fase')) if c.get('vigente') else 'no vigente'}; hoy no circulan {datos.get('hoy_no_circulan')}; "
          f"concentraciones: {resumen}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
