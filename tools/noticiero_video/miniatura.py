"""Miniatura de Brújula Diaria (1280×720, diseño «titular grande»): el titular de la primera nota del día en letra grande,
dos palabras resaltadas, la franja «HOY · 9 DIC», el segundo titular como «Además:» y cuántas noticias más trae el video.

Uso:  python3 tools/noticiero_video/miniatura.py DIR   (DIR con guion.json → DIR/miniatura.png)
Se arma con Chromium (Playwright, miniatura.mjs). Si no se puede, se conserva la miniatura que ya hubiera.
Solo usa el titular público de la nota (sin fotos de los medios ni texto completo)."""
import html
import json
import os
import re
import shutil
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
# Separadores con el nombre del medio que algunos titulares traen al final («… - El Universal», «… | Expansión»).
SEPARADORES = (" | ", " - ", " – ", " — ")
# Palabras que no pueden quedar al final de un titular recortado.
COLGANTES = {"a", "al", "con", "de", "del", "el", "en", "la", "las", "lo", "los", "o", "para", "por", "que", "se", "sin",
             "su", "sus", "tras", "un", "una", "y", "e", "ante", "entre", "sobre", "hacia", "desde", "contra"}
# Notas «en vivo» que se actualizan todo el día (20-dic-2026: la miniatura del domingo decía «EN VIVO | … hoy sábado 19 de
# diciembre: dictan prisión…»). Se quita la etiqueta y, si trae «: », se usa solo la noticia que va después.
EN_VIVO = re.compile(r"^\s*(en vivo|minuto a minuto|[uú]ltima hora|al momento)\b\s*[|:\-–—]?\s*", re.I)


def sin_en_vivo(t):
    if not EN_VIVO.match(t):
        return t
    resto = EN_VIVO.sub("", t, count=1)
    _, sep, noticia = resto.partition(": ")
    return noticia[:1].upper() + noticia[1:] if sep and len(noticia) >= 20 else resto


def limpiar(titulo, medio="", maximo=80):
    """Titular sin el nombre del medio al final y recortado en palabra completa."""
    t = sin_en_vivo(" ".join(str(titulo or "").split()))
    if medio and t.lower().endswith(medio.lower()):
        t = t[: -len(medio)].rstrip(" |-–—")
    else:
        for sep in SEPARADORES:
            cabeza, _, cola = t.rpartition(sep)
            if cabeza and len(cabeza) >= 30 and 2 <= len(cola) <= 40:
                t = cabeza
                break
    if len(t) > maximo:
        palabras = t[: maximo - 1].rsplit(" ", 1)[0].split(" ")
        while len(palabras) > 3 and palabras[-1].lower().strip(",;:.") in COLGANTES:  # sin «…detenidos en el…»
            palabras.pop()
        t = " ".join(palabras).rstrip(",;:.") + "…"
    return t


def resaltado(titulo):
    """(antes, resaltado, después): las dos primeras palabras con peso después de los dos puntos, si los hay."""
    pre, sep, resto = titulo.partition(": ")
    base, cuerpo = (pre + sep, resto) if sep and len(pre) <= 30 else ("", titulo)
    palabras = cuerpo.split(" ")
    k = next((i for i, w in enumerate(palabras) if len(re.sub(r"[^\w]", "", w)) > 3), None)
    if k is None:
        return titulo, "", ""
    return base + " ".join(palabras[:k]) + (" " if k else ""), " ".join(palabras[k:k + 2]), (" " + " ".join(palabras[k + 2:])).rstrip()


def datos(g):
    """Datos de la miniatura a partir del guion: primera nota (titular), segunda (Además:) y cuántas notas más."""
    notas = [e for e in g.get("escenas", []) if e.get("tipo") == "nota" and e.get("titulo_original")]
    if not notas:
        return None
    # Portada: la primera nota que no sea agenda de la presidenta sin señalamiento (17-dic-2026: la miniatura repetía a
    # Sheinbaum casi a diario porque Política va primero en el video).
    agenda = re.compile(r"sheinbaum|\bla presidenta\b|\bla mandataria\b", re.I)
    critica = re.compile(r"corrup|nepotis|soborn|desv[ií]o|moches|fraude|peculado|lavado de dinero|tr[aá]fico de influencias|investiga", re.I)
    a = next((n for n in notas if not agenda.search(n["titulo_original"]) or critica.search(n["titulo_original"])), notas[0])
    f = str(g.get("fecha", ""))[:10]
    fecha = f"{int(f[8:10])} {MESES[int(f[5:7]) - 1]}" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) else ""
    resto = [n for n in notas if n is not a]
    otra = next((n for n in resto if n.get("seccion") != a.get("seccion")), resto[0] if resto else None)
    return {"seccion": str(a.get("encabezado", "")).upper(), "titular": limpiar(a["titulo_original"], a.get("medio", "")),
            "ademas": limpiar(otra["titulo_original"], otra.get("medio", ""), 90) if otra else "",
            "fecha": fecha, "mas": max(0, len(notas) - (2 if otra else 1))}


def tamano(titular):
    n = len(titular)
    return 96 if n <= 40 else 84 if n <= 60 else 72


def pagina(d):
    """HTML de la miniatura (sin red: letras locales Inter o DejaVu)."""
    e = html.escape
    antes, marca, despues = resaltado(d["titular"])
    ademas = f'<p class="ademas">Además: {e(d["ademas"])}</p>' if d.get("ademas") else ""
    mas = f'+ {d["mas"]} noticias más del día' if d.get("mas") else "México y el mundo, en minutos"
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; margin: 0; }}
body {{ width: 1280px; height: 720px; overflow: hidden; background: #0B2530; color: #fff; font-family: Inter, "DejaVu Sans", sans-serif; }}
.lienzo {{ position: relative; width: 1280px; height: 720px; padding: 52px 64px; display: flex; flex-direction: column; justify-content: space-between; }}
.aro {{ position: absolute; border-radius: 50%; border: 2px solid #1E4652; }}
.arriba, .abajo {{ display: flex; justify-content: space-between; align-items: center; position: relative; }}
.marca {{ display: flex; align-items: center; gap: 14px; font-weight: 800; font-size: 26px; letter-spacing: 2px; }}
.hoy {{ background: #F5C518; color: #0B2530; font-weight: 900; font-size: 30px; padding: 10px 22px; border-radius: 6px; }}
.centro {{ display: flex; flex-direction: column; gap: 22px; position: relative; }}
.seccion {{ align-self: flex-start; border: 2px solid #fff; font-weight: 700; font-size: 22px; padding: 6px 16px; border-radius: 40px; letter-spacing: 1px; }}
h1 {{ font-weight: 900; font-size: {tamano(d["titular"])}px; line-height: 1.04; max-width: 1120px; letter-spacing: -1px; }}
h1 span {{ color: #F5C518; }}
.ademas {{ font-size: 30px; color: #C9DCE1; max-width: 1040px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
.abajo {{ font-size: 20px; color: #8FB1BA; }}
</style></head><body><div class="lienzo">
<div class="aro" style="right:-120px;top:-120px;width:520px;height:520px"></div><div class="aro" style="right:-40px;top:-40px;width:360px;height:360px"></div>
<div class="arriba"><div class="marca"><svg width="44" height="44" viewBox="0 0 44 44" fill="none" stroke="#F5C518" stroke-width="3"><circle cx="22" cy="22" r="19"/><path d="M22 8 L27 22 L22 36 L17 22 Z"/></svg>BRÚJULA DIARIA</div>
<div class="hoy">HOY · {e(d["fecha"])}</div></div>
<div class="centro"><div class="seccion">{e(d["seccion"])}</div><h1>{e(antes)}<span>{e(marca)}</span>{e(despues)}</h1>{ademas}</div>
<div class="abajo"><span>{e(mas)}</span><span>dominusosint.com</span></div>
</div></body></html>"""


def armar(directorio):
    """Escribe DIR/miniatura.png. Devuelve True si se generó."""
    with open(os.path.join(directorio, "guion.json"), encoding="utf-8") as f:
        d = datos(json.load(f))
    node = shutil.which("node")
    if not d or not node:
        print("miniatura: sin notas o sin node; se conserva la miniatura del video")
        return False
    archivo = os.path.join(directorio, "miniatura.html")
    with open(archivo, "w", encoding="utf-8") as f:
        f.write(pagina(d))
    destino = os.path.join(directorio, "miniatura.png")
    r = subprocess.run([node, os.path.join(AQUI, "miniatura.mjs"), archivo, destino + ".tmp.png"], timeout=180)
    if r.returncode != 0 or not os.path.exists(destino + ".tmp.png"):
        print("::warning title=Miniatura::No se pudo generar la miniatura con el titular; se conserva la del video.")
        return False
    os.replace(destino + ".tmp.png", destino)
    print(f"miniatura: {d['titular']}")
    return True


if __name__ == "__main__":
    armar(sys.argv[1] if len(sys.argv) > 1 else "salida")
