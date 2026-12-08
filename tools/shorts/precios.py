"""Reel semanal de «Precios»: qué está subiendo en México, con datos oficiales y no con titulares.

Fuentes:
  economia/precios_mx.json (tools/economia/precios_mx.py, rama datos-economia): precios al mayoreo del SNIIM en la
    Central de Abasto de la CDMX (promedio mensual) y gasolina de la CRE (promedio nacional diario).
  config/precios_referencia.json: salario mínimo (Conasami) y canasta del INEGI (Líneas de Pobreza), a mano cada mes.
Solo se dicen cifras que están en esos archivos; la «familia de 4» es una cuenta propia y así se declara.
"""
import json
import os
from datetime import date

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
REFERENCIA = os.path.join(RAIZ, "config", "precios_referencia.json")
SNIIM_URL = "https://www.economia-sniim.gob.mx/nuevo/Consultas/MercadosNacionales/PreciosDeMercado/Agricolas/"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAS_MES = 30.4  # la Conasami calcula el salario mensual con 30.4 días
CANASTA_DIAS_MAX = 80
SUBIDA_MIN = 5.0  # % mínimo para contar un producto como «sube»

TEMA_PRECIOS = {"seccion": "economia", "nombre": "Precios", "gancho": "Lo que está subiendo de precio", "icono": "🛒",
                "hashtags": ["Precios", "CanastaBásica", "Inflación", "México"],
                "sub": "{n} precios que hay que ver 👇",
                "intro": "{gancho} esta semana, con datos oficiales.",
                "cierre_titulo": "Cuida tu bolsillo",
                "cierre": "Compara antes de comprar. Cuéntanos qué te subió más y comparte.",
                "cta": ["💬 Cuéntanos", "🔁 Comparte", "🔔 Síguenos"]}


def leer_json(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return None


def pesos(x):
    """1234.5 → «1,235»; 58.91 → «58.91» (menos de 100 se dice con centavos)."""
    return f"{x:,.0f}" if x >= 100 else f"{x:.2f}".rstrip("0").rstrip(".")


def _mes_anterior(d):
    return date(d.year - 1, 12, 1) if d.month == 1 else date(d.year, d.month - 1, 1)


def subidas_mayoreo(precios, hoy):
    """Productos del SNIIM cuyo último promedio mensual (este mes o el anterior) sube frente al mes previo, de mayor a menor."""
    actual = date(hoy.year, hoy.month, 1)
    validos = {actual.isoformat(), _mes_anterior(actual).isoformat()}
    out = []
    for s in (precios or {}).get("series", []):
        if s.get("grupo") not in ("Verduras", "Frutas", "Granos") or not str(s.get("unidad", "")).startswith("pesos por kg"):
            continue
        pts = s.get("puntos") or []
        if len(pts) < 2 or pts[-1][0] not in validos or not pts[-2][1]:
            continue
        ult, prev = pts[-1], pts[-2]
        if date.fromisoformat(prev[0]) != _mes_anterior(date.fromisoformat(ult[0])):
            continue
        pct = (ult[1] / prev[1] - 1) * 100
        if pct >= SUBIDA_MIN:
            out.append({"id": s["id"], "nombre": s["nombre"], "precio": ult[1], "antes": prev[1], "pct": pct,
                        "mes": date.fromisoformat(ult[0]), "mes_antes": date.fromisoformat(prev[0])})
    return sorted(out, key=lambda x: -x["pct"])


def item_mayoreo(x, hoy):
    en_curso = x["mes"].year == hoy.year and x["mes"].month == hoy.month
    cuando = f"en lo que va de {MESES[x['mes'].month - 1]}" if en_curso else f"en {MESES[x['mes'].month - 1]}"
    return {"titulo": f"{x['nombre']}: {pesos(x['precio'])} pesos el kilo al mayoreo",
            "detalle": f"En {MESES[x['mes_antes'].month - 1]}, {pesos(x['antes'])}: sube {x['pct']:.0f} % {cuando}, Central de Abasto CDMX",
            "medio": "SNIIM", "url": SNIIM_URL}


def salario_vigente(ref, hoy):
    vig = [s for s in (ref or {}).get("salario_minimo", []) if s.get("desde", "9999") <= hoy.isoformat()]
    return max(vig, key=lambda s: s["desde"]) if vig else None


def item_canasta(ref, hoy):
    """Canasta del INEGI frente al salario mínimo vigente (si la canasta tiene menos de 75 días)."""
    c, sal = (ref or {}).get("canasta") or {}, salario_vigente(ref, hoy)
    if not c.get("periodo") or not sal or not c.get("pobreza_ingresos_urbana"):
        return None
    a, m = (int(v) for v in c["periodo"].split("-")[:2])
    if (hoy - date(a, m, 1)).days > CANASTA_DIAS_MAX:
        return None
    familia = 4 * c["pobreza_ingresos_urbana"]
    mensual = sal["diario"] * DIAS_MES
    veces = familia / mensual
    return {"titulo": f"Una familia de 4 necesita {veces:.1f} salarios mínimos para lo básico",
            "detalle": f"Comer cuesta {c['var_anual_alimentaria_urbana']} % más que hace un año; lo básico suma {pesos(familia)} pesos al mes",
            "medio": "DOMINUS con datos del INEGI", "url": c.get("url") or sal.get("url")}


def item_gasolina(precios):
    for s in (precios or {}).get("series", []):
        if s.get("id") == "gasolina_regular" and s.get("puntos"):
            pts = s["puntos"]
            hoy_p = pts[-1]
            antes = [p for p in pts if (date.fromisoformat(hoy_p[0]) - date.fromisoformat(p[0])).days >= 28]
            cambio = ""
            if antes and antes[-1][1]:
                pct = (hoy_p[1] / antes[-1][1] - 1) * 100
                cambio = f"; hace un mes costaba {pesos(antes[-1][1])}" if abs(pct) >= 0.5 else "; casi igual que hace un mes"
            return {"titulo": f"Gasolina regular: {pesos(hoy_p[1])} pesos el litro en promedio",
                    "detalle": f"Promedio nacional{cambio}",
                    "medio": "CRE", "url": "https://www.gob.mx/cre"}
    return None


def items_precios(precios, ref, hoy, n=3):
    """Hasta n escenas: las mayores subidas al mayoreo y, al final, la canasta frente al salario (o la gasolina)."""
    cierre = item_canasta(ref, hoy) or item_gasolina(precios)
    sube = [item_mayoreo(x, hoy) for x in subidas_mayoreo(precios, hoy)[: n - (1 if cierre else 0)]]
    return sube + ([cierre] if cierre else [])
