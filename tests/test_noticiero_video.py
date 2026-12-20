"""Noticiero en video: selección de notas, guion, voz y metadatos de YouTube (sin red ni ffmpeg)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video"))
import guion as G  # noqa: E402
import subir as S  # noqa: E402


def nota(i, resumen, pais="MEX", sev=3, area="politica", **k):
    return {"id": f"n{i}", "resumen": resumen, "fuente": f"Medio {i}", "url": f"https://ejemplo.mx/{i}", "fecha_utc": "2026-11-11T10:00:00Z",
            "severidad": sev, "pais_iso3": pais, "area": area, "automatico": False, **k}


def test_fecha_larga_y_numeros_para_la_voz():
    assert G.fecha_larga("2026-11-11") == "miércoles 11 de noviembre de 2026"
    assert G.para_voz("FIX 18.67 y 3.75%") == "fix 18 punto 67 y 3 punto 75 por ciento"  # FIX se dice «fix», no deletreado
    assert G.para_voz("11 000 casos") == "11000 casos"


def test_descarta_plantillas_automaticas_y_repetidas():
    ds = [
        nota(1, "Energía y recursos en México (Norteamérica). Nota en español de Zeta Tijuana."),
        nota(2, "El gobierno de Baja California Sur usa herramientas de geolocalización para combatir la extorsión, que creció 44 % en 2026.", sev=4),
        nota(3, "Señal automática de GDELT con texto de plantilla sobre protestas en una ciudad del país.", automatico=True),
        nota(4, "Colombia, a tres meses del terremoto, critica la falta de una estrategia de reconstrucción en Pereira.", pais="COL", area="desastres"),
        nota(5, "Tres meses después del terremoto en Colombia, un fotógrafo denuncia que el fondo de reconstrucción no llegó.", pais="COL", area="sociedad"),
        nota(6, "Rusia expulsó a un diplomático de Moldavia como represalia en medio de la tensión entre ambos gobiernos.", pais="MDA", area="diplomacia"),
    ]
    mx = G.elegir(ds, 5)
    assert [x["id"] for x in mx] == ["n2", "n4", "n6"]
    assert G.elegir(ds, 5, excluir_pais="MEX")[0]["id"] == "n4"


def test_candidatos_une_destacados_y_secciones_sin_repetir():
    rep = {"destacados": [nota(1, "x" * 70)], "secciones": [{"eventos": [nota(1, "x" * 70), nota(2, "y" * 70)]}]}
    assert [x["id"] for x in G.candidatos(rep)] == ["n1", "n2"]


NOTI = {"generado_utc": "2026-11-12T00:00:00Z", "notas": [
    {"t": "Banxico recorta su tasa de interés a 6.75 por ciento", "u": "https://a.mx/1", "m": "El Economista", "f": "2026-11-11T20:00:00Z", "s": ["economia", "indicadores"]},
    {"t": "Banxico baja la tasa de interés a 6.75 por ciento, informa el banco central", "u": "https://b.mx/1", "m": "El Financiero", "f": "2026-11-11T19:00:00Z", "s": ["economia"]},
    {"t": "La inflación de octubre sube en Estados Unidos", "u": "https://c.mx/1", "m": "Expansión", "f": "2026-11-11T18:00:00Z", "s": ["economia"]},
    {"t": "Nvidia Preparing To Fire Huang After Affair Report", "u": "https://d.com/1", "m": "ZeroHedge", "f": "2026-11-11T21:00:00Z", "s": ["tecnologia"]},
    {"t": "El CEO de Nvidia, Jensen Huang, enfrenta presión de la junta", "u": "https://e.mx/1", "m": "Infobae", "f": "2026-11-11T21:30:00Z", "s": ["empresas"]},
    {"t": "There are no tropical cyclones at this time.", "u": "https://nhc/1", "m": "NHC", "f": "2026-11-11T22:00:00Z", "s": ["clima"]},
    {"t": "Frente frío número 12 traerá lluvias y descenso de temperatura al norte de México", "u": "https://f.mx/1", "m": "SMN", "f": "2026-11-11T22:00:00Z", "s": ["clima"]},
    {"t": "Nota vieja de política", "u": "https://g.mx/1", "m": "X", "f": "2026-11-05T10:00:00Z", "s": ["politica_mx"]},
]}
CALOR = {"features": [
    {"properties": {"name": "Ciudad de Mexico", "serie": [["2026-11-12", 20.3, 13.8, 20.3, 30, 2.9]]}},
    {"properties": {"name": "Madrid", "onda_calor": False, "serie": [["2026-11-12", 15.2, 6.1, 15, 30, 2]]}},
    {"properties": {"name": "Hermosillo", "onda_calor": True, "calor_nivel": 1, "serie": [["2026-11-12", 36, 20, 37, 30, 2]]},
     "geometry": {"type": "Point", "coordinates": [-110.96, 29.07]}},
    {"properties": {"name": "Wau", "onda_calor": True, "calor_nivel": 3, "serie": [["2026-11-12", 40, 25, 41, 30, 2]]},
     "geometry": {"type": "Point", "coordinates": [28.0, 7.7]}},
]}
CICLONES = {"features": [{"properties": {"storm_name": "PENA-26"}}, {"properties": {"storm_name": "PENA-26"}}]}


def test_candidatos_por_seccion_lo_relevante_sin_repetir_ni_vacios():
    c = G.candidatos_seccion(NOTI)
    assert "politica_mx" not in c, "nota de hace 6 días fuera de la ventana de 36 h"
    assert [n["titulo"] for n in c["clima"]] == ["Frente frío número 12 traerá lluvias y descenso de temperatura al norte de México"]
    eco = c["economia"]
    assert eco[0]["url"] == "https://a.mx/1" and eco[0]["eco"] == 2, "la más repetida por otros medios va primero"
    assert len(eco) == 2, "las dos notas de Banxico son el mismo tema: una sola candidata"
    elegidas = G.elegir_sin_ia(c)
    assert sum(1 for n in elegidas if "Nvidia" in n["titulo"]) == 1, "la historia de Nvidia no se repite en dos secciones"
    assert all(G.en_espanol(n["titulo"]) for n in elegidas)


def test_guion_completo_con_noticiero_clima_economia_portafolio_y_descripcion():
    elegidas = G.elegir_sin_ia(G.candidatos_seccion(NOTI))
    elegidas[0] = {**elegidas[0], "resumen": "El Banco de México redujo su tasa de referencia y mencionó la evolución reciente de la inflación."}
    ind = {"indicadores": [{"id": "mx_fix", "puntos": [["2026-11-10", 18.6678]]}, {"id": "mx_tasa", "puntos": [["2026-11-11", 6.25]]}]}
    port = [{"ticker": "V", "name": "Visa", "ok": True, "current_price": 352.1, "currency": "USD", "sparkline_12m": [340.0, 350.0, 352.1],
             "news": [{"title": "Visa incorpora una red nueva de pagos", "publisher": "El Economista", "link": "https://e.mx/v", "date": "2026-11-12T10:00:00+00:00"}]},
            {"ticker": "X", "name": "Vieja", "ok": True, "current_price": 1.0, "currency": "USD", "sparkline_12m": [1.0, 2.0],
             "news": [{"title": "Nota vieja", "publisher": "M", "link": "https://m/x", "date": "2026-10-01T10:00:00+00:00"}]}]
    import guion as _G
    _orig = _G.mercados
    _G.mercados = lambda p, ahora_iso=None, **k: _orig(p, ahora_iso="2026-11-12T12:00:00Z", **k)
    try:
        g = G.guion("2026-11-12", elegidas, ind, port, {"calor": CALOR, "ciclones": CICLONES})
    finally:
        _G.mercados = _orig
    tipos = [e["tipo"] for e in g["escenas"]]
    assert tipos[0] == "portada" and tipos[-1] == "cierre" and "clima" in tipos and "economia" in tipos and "mercados" in tipos
    merc = next(e for e in g["escenas"] if e["tipo"] == "mercados")
    assert [f["ticker"] for f in merc["filas"]] == ["V"], "solo instrumentos con noticia de las últimas 48 h"
    assert "sube 0 punto 60 por ciento" in merc["voz"] and "352 punto 10 dólares" in merc["voz"] and "No es asesoría" in merc["voz"]
    assert "#BrújulaDiaria" in g["descripcion"] and "inteligencia artificial" in g["descripcion"]
    assert g["titulo"].startswith("Brújula Diaria · Jueves 12 de noviembre de 2026")
    clima = next(e for e in g["escenas"] if e["tipo"] == "clima")
    assert clima["mx"] == [("Ciudad de México", 20, 14)] and clima["ciclones"] == ["Pena"] and clima["alertas"] == ["Onda de calor: Hermosillo"]
    assert "no es un aviso oficial" in clima["voz"]
    secs = [e.get("seccion") for e in g["escenas"]]
    assert secs[tipos.index("clima") - 1] == "clima", "el bloque del clima va justo después de la sección Clima"
    eco = next(e for e in g["escenas"] if e["tipo"] == "economia")
    assert eco["filas"][0]["valor"] == "18.67 pesos por dólar" and "18 punto 67" in eco["voz"]
    assert "comprar" not in merc["voz"].lower()
    primera = next(e for e in g["escenas"] if e["tipo"] == "nota")
    assert primera["voz"].startswith("Economía. El Banco de México redujo") and "Fuente" not in primera["voz"]  # la fuente solo en pantalla
    assert "https://a.mx/1" in g["descripcion"] and "MET Norway" in g["descripcion"] and "voz es sintética" in g["descripcion"]
    import json
    json.dumps(g, ensure_ascii=False)  # sin conjuntos internos


def test_redactar_con_ia_elige_valida_y_cae_a_titulares_en_espanol():
    import redactar as R
    c = G.candidatos_seccion(NOTI)
    llamadas = []

    def pedir(url, seccion, lista):
        llamadas.append(seccion)
        if seccion == "Economía":
            return '{"elegida": 1, "resumen": "El Banco de México redujo su tasa de interés de referencia en un cuarto de punto, hasta seis punto setenta y cinco por ciento."}'
        if seccion == "Tecnología":
            return '{"elegida": 1, "resumen": "Nvidia Preparing To Fire Huang After Affair Report"}'  # copia del título: se rechaza
        if seccion == "Clima y desastres":
            return '{"elegida": null}'  # ninguna corresponde: la sección se omite
        return '{"elegida": 9, "resumen": "x"}'  # número inexistente

    elegidas = R.elegir_y_redactar(c, "http://ia", pedir_fn=pedir)
    por_sec = {n["seccion"]: n for n in elegidas}
    assert por_sec["economia"]["resumen"].startswith("El Banco de México redujo")
    assert "tecnologia" not in por_sec, "resumen inválido y título en inglés: no se lee"
    assert "clima" not in por_sec
    assert R.elegir_y_redactar(c, None) == G.elegir_sin_ia(c)
    assert R.valida("Texto con enlace https://x.com y suficientes palabras para pasar el mínimo de diez palabras aquí", "t") is None


def test_metadatos_youtube_privado_y_voz_sintetica_declarada():
    m = S.metadatos({"titulo": "t" * 150}, "d", "public")
    assert len(m["snippet"]["title"]) == 100 and m["snippet"]["categoryId"] == "25"
    assert m["status"]["containsSyntheticMedia"] is True
    assert m["status"]["privacyStatus"] == "private", "solo administración: nunca público aunque se pida"


def test_subir_sin_llaves_no_hace_nada(monkeypatch, tmp_path):
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    assert S.subir(str(tmp_path)) is None


def test_sin_llaves_en_el_codigo():
    raiz = os.path.join(os.path.dirname(__file__), "..")
    for f in ("tools/noticiero_video/guion.py", "tools/noticiero_video/render.py", "tools/noticiero_video/subir.py", "tools/noticiero_video/autorizar.py", ".github/workflows/noticiero-video.yml"):
        t = open(os.path.join(raiz, f), encoding="utf-8").read()
        assert "GOCSPX-" not in t and "1//0" not in t, f
    wf = open(os.path.join(raiz, ".github/workflows/noticiero-video.yml"), encoding="utf-8").read()
    assert "${{ github.event.inputs.fecha }}" not in wf.split("run:")[-1], "la fecha manual va por variable de entorno"


def test_permiso_caducado_da_aviso_claro():
    """Con la app en modo Prueba el refresh token dura 7 días: Google responde invalid_grant y se avisa qué hacer."""
    import io
    import urllib.error
    import pytest
    import subir

    def abrir(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error": "invalid_grant"}'))

    with pytest.raises(subir.PermisoCaducado):
        subir.token_de_acceso("id", "secreto", "token", abrir=abrir)
    assert "autorizar.py" in subir.AVISO_CADUCO and "YT_REFRESH_TOKEN" in subir.AVISO_CADUCO
    assert subir.AVISO_CADUCO.startswith("::error")


def test_explica_los_403_de_youtube_en_espanol():
    import json
    import subir
    cuerpo = json.dumps({"error": {"code": 403, "message": "The request cannot be completed",
                                   "errors": [{"reason": "youtubeSignupRequired", "domain": "youtube.header"}]}})
    motivo, texto = subir.explicar_error(cuerpo)
    assert motivo == "youtubeSignupRequired" and "canal" in texto
    motivo, texto = subir.explicar_error(json.dumps({"error": {"message": "x", "details": [{"reason": "SERVICE_DISABLED"}]}}))
    assert motivo == "SERVICE_DISABLED" and "Biblioteca" in texto
    assert subir.explicar_error("no es json") == ("", "")


def test_el_video_no_menciona_dominus():
    """El canal es independiente del proyecto: ni el guion, ni las pantallas, ni las etiquetas dicen DOMINUS."""
    import os
    base = os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video")
    for nombre in ("guion.py", "render.py", "subir.py"):
        assert "dominus" not in open(os.path.join(base, nombre), encoding="utf-8").read().lower(), nombre


def test_escenas_animadas_deterministas_y_sin_recursos_externos():
    """La plantilla se graba cuadro por cuadro (aTiempo congela las animaciones) y no carga nada de internet."""
    base = os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video")
    html = open(os.path.join(base, "plantilla.html"), encoding="utf-8").read()
    assert "window.aTiempo" in html and "getAnimations" in html and "window.escena" in html
    assert "http://" not in html and "https://" not in html and "<script src" not in html
    js = open(os.path.join(base, "grabar.mjs"), encoding="utf-8").read()
    assert "aTiempo" in js and "image2pipe" in js
    wf = open(os.path.join(base, "..", "..", ".github", "workflows", "noticiero-video.yml"), encoding="utf-8").read()
    assert "playwright@" in wf and "PLAYWRIGHT_MODULE" in wf


def test_voz_de_brujula_es_kokoro_ef_dora_con_respaldo_piper(monkeypatch, tmp_path):
    import render as R
    wf = open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "noticiero-video.yml"), encoding="utf-8").read()
    assert 'VOZ_MOTOR: "kokoro:ef_dora"' in wf and "kokoro==" in wf and "espeak-ng" in wf
    usados = []
    monkeypatch.setenv("VOZ_MOTOR", "kokoro:ef_dora")
    monkeypatch.setattr(R, "voz_kokoro", lambda t, w, v: usados.append(v) or True)
    assert R.voz("Hola", str(tmp_path / "a.wav"), None) and usados == ["ef_dora"]

    def falla(*a):
        raise RuntimeError("sin modelo")
    monkeypatch.setattr(R, "voz_kokoro", falla)
    monkeypatch.setattr(R.shutil, "which", lambda n: None)  # sin Piper tampoco: no hay voz, pero no truena
    assert R.voz("Hola", str(tmp_path / "b.wav"), None) is False


def test_voz_dominios_numeros_y_pronunciacion():
    assert G.medio_para_voz("razon.com.mx") == "razon punto com punto eme equis"
    assert G.convencion("https://www.lafm.com.co/x") == "eu" and G.convencion("https://expansion.mx/a") == "mx" and G.convencion("El Economista") == "mx"
    assert G.para_voz(G.normalizar_numeros("Gasto de 3.830 millones y alza de 3,5 %", "eu")) == "Gasto de 3830 millones y alza de 3 punto 5 por ciento"
    assert G.para_voz("Ingresos por 3,830 millones y FIX de 18.62") == "Ingresos por 3830 millones y fix de 18 punto 62"
    v = G.para_voz("El Dow Jones sube y el nearshoring atrae stablecoins")
    assert "Dau Yons" in v and "nírchoring" in v and "esteibolcoins" in v
    assert G.cierre_frase("Titular sin punto") == "Titular sin punto." and G.cierre_frase("Ya tiene.") == "Ya tiene."


def test_cifras_del_dia_junto_a_la_nota_y_pausa_antes_de_fuente():
    ind = {"grupos": [{"datos": [{"id": "SF43718", "corto": "Dólar FIX", "valor": 18.6192, "previo": 18.6678, "unidad": "MXN por USD", "fecha": "2026-11-11"},
                                 {"id": "SF61745", "corto": "Tasa objetivo Banxico", "valor": 6.25, "previo": 6.5, "unidad": "%", "fecha": "2026-11-12"}]}]}
    d = G.datos_por_seccion(ind)
    assert "18.6192 MXN (-0.26 %)" in d["forex"]["texto"] and "baja 0.26 %" in d["forex"]["voz"]
    assert "-0.25 pts" in d["indicadores"]["texto"] and "baja 0.25 puntos" in d["indicadores"]["voz"]
    n = [{"seccion": "forex", "seccion_nombre": "Divisas", "titulo": "El peso cae ante el dólar por la inflación en EU", "medio": "excelsior.com.mx", "url": "https://excelsior.com.mx/1"}]
    v = G.con_resumen(n, {}, d)[0]["voz"]
    assert v.index("Titular") if "Titular" in v else True
    assert v.startswith("El peso cae ante el dólar por la inflación en Estados Unidos. ‖ Últimos datos disponibles: el dólar fix está en 18 punto 62 pesos")
    assert "excelsior" not in v and "Fuente" not in v  # sin «medio publica» ni fuente en la voz
    r = G.con_resumen(n, {"https://excelsior.com.mx/1": "El peso perdió frente al dólar tras el dato de inflación de EUA"}, {})[0]["voz"]
    assert r == "El peso perdió frente al dólar tras el dato de inflación de Estados Unidos."  # EUA se dice completo


def test_hashtags_y_efectos():
    h = G.hashtags([{"seccion": "cripto"}, {"seccion": "nearshoring"}, {"seccion": "cripto"}]).split()
    assert h[0] == "#BrújulaDiaria" and "#Criptomonedas" in h and "#Nearshoring" in h and len(h) <= 15 and len(set(h)) == len(h)
    import render as R
    esc = [{"tipo": "portada"}, {"tipo": "nota", "seccion": "a"}, {"tipo": "nota", "seccion": "a"}, {"tipo": "nota", "seccion": "b"}, {"tipo": "cierre"}]
    assert [R.efecto_de(esc, i) for i in range(5)] == ["intro", "seccion", "nota", "seccion", "cierre"]


def test_frases_de_mercados_validadas():
    import redactar as R
    filas = [{"titulo": "Nvidia shares jump after earnings beat", "medio": "Reuters", "url": "u1"},
             {"titulo": "Apple to buy back stock", "medio": "CNBC", "url": "u2"}]
    def pedir(url, titulo, medio):
        return '{"resumen": "Las acciones de Nvidia suben tras reportar resultados mejores a lo esperado"}' if "Nvidia" in titulo \
            else '{"resumen": "Conviene comprar Apple ahora porque recomprará acciones propias"}'  # recomendación: se rechaza
    out = R.frases_titulares(filas, "http://ia", pedir_fn=pedir)
    assert list(out) == ["u1"] and R.frases_titulares(filas, None) == {}


def test_miles_con_punto_en_la_redaccion_de_la_ia():
    assert G.miles_redaccion("bajan de los 4.000 dólares") == "bajan de los 4,000 dólares"
    assert G.miles_redaccion("un enlace de 7.300 millones y 1.234.567 personas") == "un enlace de 7,300 millones y 1,234,567 personas"
    assert G.miles_redaccion("el euro en 1.1081 y el FIX en 18.62; 0.125 %") == "el euro en 1.1081 y el FIX en 18.62; 0.125 %"
    assert "4000 dólares" in G.para_voz(G.miles_redaccion("4.000 dólares"))


def test_la_misma_cifra_se_dice_una_sola_vez():
    datos = {"cripto": {"texto": "Bitcoin: 71,670 USD", "voz": "Dato del día: el bitcóin está en 71670 dólares."}}
    datos["blockchain"] = datos["cripto"]
    notas = [{"url": f"https://x.com/{i}", "medio": "x.com", "titulo": "t", "seccion": s} for i, s in enumerate(["cripto", "blockchain"])]
    out = G.con_resumen(notas, {n["url"]: "Resumen propio de la nota." for n in notas}, datos)
    assert out[0]["dato"] and not out[1]["dato"]
    assert "Dato del día" in out[0]["voz"] and "Dato del día" not in out[1]["voz"]


def test_miles_en_divisas_y_cripto_solo_antes_de_millones():
    assert G.miles_redaccion("el euro en 1.108 dólares", "forex") == "el euro en 1.108 dólares"
    assert G.miles_redaccion("cayó en 14.200 millones de dólares", "cbdc") == "cayó en 14,200 millones de dólares"
    assert G.miles_redaccion("Munich Re ganó 5.700 millones de euros", "eventos_impacto") == "Munich Re ganó 5,700 millones de euros"


def test_cada_cifra_una_sola_vez_aunque_cambie_la_combinacion():
    ind = {"grupos": [{"datos": [{"id": "SF43718", "corto": "Dólar FIX", "valor": 18.62, "previo": 18.66, "unidad": "MXN por USD", "fecha": "2026-11-11"},
                                 {"id": "EURUSD", "corto": "EUR/USD", "valor": 1.1081, "previo": 1.11, "unidad": "USD", "fecha": "2026-11-12"}]}]}
    notas = [{"url": f"https://x.mx/{s}", "medio": "x.mx", "titulo": "t", "seccion": s} for s in ("economia", "forex")]
    out = G.con_resumen(notas, {n["url"]: "Resumen propio de la nota del día." for n in notas}, G.datos_por_seccion(ind))
    assert "FIX" in out[0]["dato"] and "FIX" not in out[1]["dato"] and "EUR/USD" in out[1]["dato"]
    assert "10 nov" not in out[0]["dato"] and "11 nov" in out[0]["dato"]


def test_politica_incluye_lo_que_se_le_senala_al_gobierno_e_infantil_sobre_ninos():
    noti = {"generado_utc": "2026-11-12T12:00:00Z", "notas": [
        {"t": "Sheinbaum inaugura hospital en Oaxaca", "m": "A", "u": "u1", "f": "2026-11-12T10:00:00Z", "s": ["politica_mx"]},
        {"t": "Sheinbaum inaugura un hospital del IMSS en Oaxaca", "m": "B", "u": "u2", "f": "2026-11-12T10:00:00Z", "s": ["politica_mx"]},
        {"t": "ASF detecta desvío millonario en Segalmex y empresas fantasma de funcionarios", "m": "C", "u": "u3", "f": "2026-11-12T09:00:00Z", "s": ["economia"]},
        {"t": "Cold snaps put sea turtles at risk", "m": "Science News Explores", "u": "u4", "f": "2026-11-12T09:00:00Z", "s": ["infantil"]},
        {"t": "UNICEF alerta por niñas y niños sin escuela", "m": "BBC Newsround", "u": "u5", "f": "2026-11-12T08:00:00Z", "s": ["infantil"]},
    ]}
    c = G.candidatos_seccion(noti)
    assert [n["url"] for n in c["politica_mx_critica"]] == ["u3"] and "corrupción" in c["politica_mx_critica"][0]["tema"]
    assert [n["url"] for n in c["infantil"]] == ["u5"]
    assert G.CORTO["conspiracion"] == "Teorías de conspiración"


def test_diario_oficial_resumen_e_implicacion():
    bit = {"entradas": [
        {"id": "MEX:dof:1", "pais": "MEX", "fecha": "2026-11-11", "nivel": "ley", "impacto": "alto", "emisor": "PODER EJECUTIVO SECRETARIA DE GOBERNACION",
         "titulo": "Decreto por el que se reforman diversas disposiciones de la Ley Federal del Trabajo.", "url": "https://dof.gob.mx/1"},
        {"id": "MEX:dof:2", "pais": "MEX", "fecha": "2026-11-12", "nivel": "decreto", "impacto": "medio", "emisor": "X",
         "titulo": "Decreto por el que se declara de utilidad pública y se ordena la ocupación temporal de un predio", "url": "https://dof.gob.mx/2"},
        {"id": "MEX:dof:3", "pais": "MEX", "fecha": "2026-11-11", "nivel": "acuerdo", "impacto": "bajo", "emisor": "SHCP",
         "titulo": "Acuerdo por el cual se dan a conocer los montos de los estímulos fiscales aplicables a la gasolina, semana 1", "url": "https://dof.gob.mx/3"},
        {"id": "MEX:dof:4", "pais": "MEX", "fecha": "2026-11-12", "nivel": "acuerdo", "impacto": "bajo", "emisor": "SHCP",
         "titulo": "Acuerdo por el cual se dan a conocer los montos de los estímulos fiscales aplicables a la gasolina, semana 2", "url": "https://dof.gob.mx/4"},
        {"id": "MEX:dof:5", "pais": "MEX", "fecha": "2026-10-01", "nivel": "ley", "impacto": "alto", "emisor": "X", "titulo": "Ley vieja", "url": "u"},
    ]}
    d = G.notas_dof(bit, "2026-11-12")
    assert [n["url"] for n in d] == ["https://dof.gob.mx/1", "https://dof.gob.mx/4"]  # sin el predio, sin repetir, sin la vieja
    assert d[0]["emisor"] == "SECRETARIA DE GOBERNACION"
    import redactar as RD
    r = RD.redactar_dof(d, "http://ia", pedir_fn=lambda url, t, e: '{"resumen": "Se reforma la Ley Federal del Trabajo; '
                        'cambian obligaciones para empresas y personas trabajadoras, según el decreto publicado."}')
    assert r[0]["resumen"].startswith("Se reforma")
    elegidas = [{"seccion": "politica_mx"}, {"seccion": "geopolitica"}]
    assert [n["seccion"] for n in G.con_dof(elegidas, r)] == ["politica_mx", "dof", "dof", "geopolitica"]
    v = G.con_resumen(r, {r[0]["url"]: r[0]["resumen"]}, {})
    assert v[1]["titular"] and "Fuente" not in v[0]["voz"]


def test_sin_menos_cero_plural_y_fecha_mensual():
    ind = {"grupos": [{"datos": [{"id": "SF43718", "corto": "Dólar FIX", "valor": 18.6188, "previo": 18.6189, "unidad": "MXN por USD", "fecha": "2026-11-12"},
                                 {"id": "SF43936", "corto": "CETES 28 días", "valor": 6.2, "previo": 6.5, "unidad": "%", "fecha": "2026-11-12"}]}]}
    d = G.datos_por_seccion(ind)
    assert "(sin cambio)" in d["economia"]["texto"] and "-0.00" not in d["economia"]["texto"]
    assert "los CETES a 28 días están en" in d["bonos"]["voz"]
    filas = G.bloque_economia({"indicadores": [{"id": "mx_inflacion", "puntos": [["2026-10-01", 3.75]]}, {"id": "mx_tasa", "puntos": [["2026-11-12", 6.25]]}]})
    voz = " ".join(f["voz"] for f in filas)
    assert "dato de octubre de 2026" in voz and "dato del jueves 12 de noviembre de 2026" in voz


def test_estados_unidos_byd_y_nearshoring_en_voz():
    p = G.pronunciar
    assert p("Aranceles de EE.UU. y EE. UU. contra BYD") == "Aranceles de Estados Unidos y Estados Unidos contra bi güai di"
    assert p("La Fed de EUA y el déficit de EU") == "La Fed de Estados Unidos y el déficit de Estados Unidos"
    assert p("El nearshoring en México") == "El nírchoring en México"  # la voz en español no tiene «sh»: «ch» es lo más cercano
    assert p("EUROPA y BYDX sin cambio") == "EUROPA y BYDX sin cambio"


def test_no_repite_noticias_ni_mercados_de_videos_anteriores():
    hoy = "2026-11-13T12:00:00Z"
    port = [{"ok": True, "ticker": "NVDA", "name": "Nvidia", "current_price": 190, "currency": "USD", "sparkline_12m": [180, 185, 190],
             "news": [{"title": "Nvidia ayer", "link": "https://n/ayer", "date": "2026-11-12T20:00:00Z", "publisher": "R"},
                      {"title": "Nvidia hoy", "link": "https://n/hoy", "date": "2026-11-13T09:00:00Z", "publisher": "R"}]},
            {"ok": True, "ticker": "AAPL", "name": "Apple", "current_price": 250, "currency": "USD", "sparkline_12m": [249, 250],
             "news": [{"title": "Apple vieja", "link": "https://a/1", "date": "2026-11-11T09:00:00Z", "publisher": "R"}]}]
    f = G.mercados(port, ahora_iso=hoy, usadas={"https://n/hoy"})
    assert [x["url"] for x in f] == ["https://n/ayer"]  # la ya contada se salta; Apple (más de 24 h) no entra
    assert G.mercados(port, ahora_iso=hoy, usadas={"https://n/hoy", "https://n/ayer"}) == []
    noti = {"generado_utc": hoy, "notas": [
        {"t": "Sheinbaum anuncia programa de vivienda en Oaxaca", "m": "A", "u": "https://x/1", "f": "2026-11-13T08:00:00Z", "s": ["politica_mx"]},
        {"t": "Sheinbaum anuncia programa de vivienda", "m": "B", "u": "https://x/2", "f": "2026-11-13T08:00:00Z", "s": ["politica_mx"]}]}
    c = G.candidatos_seccion(noti, usadas={"https://x/1"})
    assert [n["url"] for n in c["politica_mx"]] == ["https://x/2"]


def test_manianera_fuera_y_nombramientos_sin_trayectoria_como_senalamiento():
    hoy = "2026-11-13T12:00:00Z"
    noti = {"generado_utc": hoy, "notas": [
        {"t": "Lo que dijo Sheinbaum en la mañanera de este jueves", "m": "A", "u": "https://x/1", "f": "2026-11-13T08:00:00Z", "s": ["politica_mx"]},
        {"t": "«Apenas» terminó la licenciatura y ya es subsecretaria en el gobierno de Oaxaca", "m": "Notus", "u": "https://x/2",
         "f": "2026-11-13T09:00:00Z", "s": ["politica_mx"]},
        {"t": "La nula trayectoria de la nueva encargada de una subsecretaría en Oaxaca", "m": "Ovaciones", "u": "https://x/3",
         "f": "2026-11-13T09:30:00Z", "s": ["politica_mx"]},
        {"t": "En la mañanera, acusan a funcionarios de Segalmex por desvío de recursos", "m": "C", "u": "https://x/4",
         "f": "2026-11-13T07:00:00Z", "s": ["politica_mx"]}]}
    c = G.candidatos_seccion(noti)
    urls = [n["url"] for n in c["politica_mx"]]
    assert "https://x/1" not in urls and "https://x/4" in urls  # la mañanera sola no es noticia; con señalamiento sí
    criticas = [n["url"] for n in c.get("politica_mx_critica", [])]
    assert "https://x/2" in criticas or "https://x/3" in criticas


def test_hashtags_con_los_temas_del_video():
    notas = [{"seccion": "politica_mx", "titulo": "Polémica en Oaxaca por subsecretaria de 23 años", "resumen": "La designación en Oaxaca recibió críticas."},
             {"seccion": "geopolitica", "titulo": "Sheinbaum viaja a la cumbre APEC", "resumen": "Sheinbaum hablará ante empresarios en APEC."}]
    h = G.hashtags(notas, [{"nombre": "Nvidia Corp"}]).split()
    assert h[:3] == ["#BrújulaDiaria", "#NoticiasMéxico", "#NoticiasHoy"]
    assert {"#Oaxaca", "#Sheinbaum", "#APEC", "#Nvidia"} <= set(h) and len(h) <= 15 and len({x.lower() for x in h}) == len(h)


def test_enlaces_usados_de_los_guiones_anteriores(tmp_path):
    import json as J
    import render as R
    (tmp_path / "a.json").write_text(J.dumps({"fecha": "2026-11-12", "usadas": ["https://n/1"]}))
    (tmp_path / "b.json").write_text(J.dumps({"fecha": "2026-11-05", "usadas": ["https://viejo"]}))
    (tmp_path / "c.json").write_text(J.dumps({"fecha": "2026-11-13", "usadas": ["https://mismo-dia"]}))
    (tmp_path / "d.json").write_text("no es json")
    assert R.enlaces_usados(str(tmp_path), "2026-11-13") == {"https://n/1"}
    assert R.enlaces_usados(None, "2026-11-13") == frozenset() and R.enlaces_usados("/no/existe", "2026-11-13") == frozenset()


def test_pares_de_divisas_se_dicen_sin_barra():
    import guion as G
    assert G.para_voz("EUR/MXN 21.35 y USD/MXN 18.55") == "Euro Peso 21 punto 35 y Dólar Peso 18 punto 55"
    assert G.pares_divisas("XYZ/MXN") == "XYZ/MXN"   # código desconocido: se deja igual


def test_nombres_de_instrumentos_en_ingles_salvo_fibras_y_nombres_en_espanol():
    import guion as G
    assert G.nombre_para_voz("Apple") == "⟪Apple⟫"
    assert G.nombre_para_voz("Vanguard S&P 500") == "⟪Vanguard S&P 500⟫"
    assert G.nombre_para_voz("Fibra Uno") == "Fibra Uno"
    assert G.nombre_para_voz("Mercados emergentes") == "Mercados emergentes"
    assert G.nombre_para_voz("IPC México") == "IPC México"
    v = G.voz_mercados([{"nombre": "Apple", "precio": 230.5, "moneda": "USD", "pct": 1.2, "titulo": "", "url": "u"}])
    assert v.startswith("⟪Apple⟫: 230 punto 50 dólares")          # el diccionario no cambia «Apple» dentro de ⟪ ⟫
    assert G.sin_marcas("⟪Apple⟫: 2 dólares") == "Ápol: 2 dólares"  # Piper: sin inglés, con el diccionario


def test_mercados_no_menciona_portafolio():
    import guion as G
    filas = [{"ok": True, "ticker": "AAPL", "name": "Apple", "current_price": 230.5, "currency": "USD", "sparkline_12m": [220, 230.5],
              "news": [{"title": "Apple presenta resultados", "link": "https://x.com/a", "publisher": "X", "date": "2099-01-01T00:00:00+00:00"}]}]
    g = G.guion("2026-11-17", [], portafolio=filas)
    m = [e for e in g["escenas"] if e["tipo"] == "mercados"]
    assert m and "portafolio" not in (m[0]["voz"] + m[0]["texto"]).lower()


def test_tramos_de_voz_en_ingles():
    import render as R
    assert R.tramos_voz("⟪Apple⟫: 230 dólares.") == [("Apple", True), (": 230 dólares.", False)]
    assert R.tramos_voz("Fibra Uno: 25 pesos.") == [("Fibra Uno: 25 pesos.", False)]


def test_jeans_y_escena_de_vigilancia_de_brotes():
    assert G.pronunciar("Unos jeans y un jean azul") == "Unos yiins y un yiin azul"
    pt = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]},
          "properties": {"enfermedad": "Marburgo", "kind": "marburgo", "grupo": "grave", "severe": True, "state": "Kigali", "pais_iso3": "RWA", "notas": 3,
                         "date": "2099-01-01T00:00:00Z", "desde": "2099-01-01T00:00:00Z", "url": "https://medio.example/m", "source": "medio.example"}}
    from datetime import datetime, timezone
    e = G.escena_brotes({"noticias": {"features": [pt]}}, ahora=datetime(2099, 1, 1, 6, tzinfo=timezone.utc))
    assert e["encabezado"] == "Vigilancia de brotes" and e["texto"].startswith("• Marburgo en Kigali") and "autoridad sanitaria" in e["voz"]
    assert G.escena_brotes({}) is None


def test_edicion_especial_buffett():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video"))
    import json
    import render as R
    ruta = os.path.join(os.path.dirname(__file__), "..", "config", "especiales", "2026-12-02-buffett-video.json")
    g = R.guion_especial(ruta)
    assert g["especial"] and g["usadas"] == [] and g["noticias"] == []  # no bloquea la nota prioritaria de mañana
    assert g["escenas"][0]["tipo"] == "portada" and g["escenas"][-1]["tipo"] == "cierre"
    assert "⟪Warren Buffett⟫" in g["escenas"][0]["voz"]
    assert "https://www.berkshirehathaway.com/dec0126.pdf" in g["descripcion"].split()
    assert all(e.get("url", "").startswith("https://") for e in g["escenas"] if e["tipo"] == "nota")
    pr = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "noticiero_video_prioridades.json"), encoding="utf-8"))
    n = next(x for x in pr["notas"] if x["id"] == "buffett-2026-12-01")
    assert n["desde"] <= "2026-12-03" <= n["hasta"] and n["url"] == g["escenas"][1]["url"]


def test_documental_de_programas_sociales_neutral_y_con_fuentes():
    """Documental del 9-dic-2026: narración en tercera persona, fuentes oficiales y de dónde sale el dinero."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero_video"))
    import re
    import render as R
    g = R.guion_especial(os.path.join(os.path.dirname(__file__), "..", "config", "especiales", "2026-12-09-programas-sociales-video.json"))
    voz = " ".join(e["voz"] for e in g["escenas"])
    assert g["escenas"][0]["tipo"] == "portada" and g["escenas"][-1]["tipo"] == "cierre"
    assert all(e.get("url", "").startswith("https://") for e in g["escenas"] if e["tipo"] == "nota")
    assert not re.search(r"\b(yo|nosotros|creemos|opinamos|en mi opinión|nuestra opinión)\b", voz, re.I)
    assert "impuestos" in voz and "contribuyentes" in voz and "Ley de Ingresos" in voz
    for presidente in ("Cárdenas", "Ávila Camacho", "Zedillo", "Fox", "Calderón", "Peña Nieto", "López Obrador", "Sheinbaum"):
        assert presidente in voz
    assert len(voz.split()) < 1000  # unos 5 a 6 minutos


# --- Miniatura de Brújula Diaria (diseño «titular grande») -------------------------------------------------------------

def _miniatura():
    import importlib
    import sys
    sys.path.insert(0, "tools/noticiero_video")
    return importlib.import_module("miniatura")


def test_miniatura_titular_sin_medio_y_recortado():
    m = _miniatura()
    assert m.limpiar("Edomex: giran segunda orden contra exalcaldesa de Valle de Bravo - SDP Noticias", "SDP Noticias") == \
        "Edomex: giran segunda orden contra exalcaldesa de Valle de Bravo"
    assert m.limpiar("Alcaldesa de Malinalco pide licencia y no se sabe dónde está | Expansión Política") == \
        "Alcaldesa de Malinalco pide licencia y no se sabe dónde está"
    largo = m.limpiar("palabra " * 30)
    assert len(largo) <= 80 and largo.endswith("…")


def test_miniatura_resalta_dos_palabras_despues_de_los_dos_puntos():
    m = _miniatura()
    assert m.resaltado("Edomex: segunda orden contra exalcaldesa") == ("Edomex: ", "segunda orden", " contra exalcaldesa")


def test_miniatura_datos_del_guion():
    m = _miniatura()
    g = {"fecha": "2026-12-09", "escenas": [{"tipo": "portada"},
         {"tipo": "nota", "encabezado": "Política MX", "seccion": "politica_mx", "titulo_original": "Nota uno", "medio": "A"},
         {"tipo": "nota", "encabezado": "Política MX", "seccion": "politica_mx", "titulo_original": "Nota dos", "medio": "B"},
         {"tipo": "nota", "encabezado": "Mundo", "seccion": "mundo", "titulo_original": "Nota tres", "medio": "C"},
         {"tipo": "nota", "encabezado": "Modus operandi", "seccion": "ciberseguridad", "texto": "orientación"}]}
    d = m.datos(g)
    assert d == {"seccion": "POLÍTICA MX", "titular": "Nota uno", "ademas": "Nota tres", "fecha": "9 DIC", "mas": 1}
    assert "HOY · 9 DIC" in m.pagina(d) and "<script" not in m.pagina({**d, "titular": "<script>x</script>"})
    assert m.datos({"fecha": "2026-12-09", "escenas": [{"tipo": "portada"}]}) is None  # edición especial: sin titulares


def test_subir_pone_la_miniatura_y_no_falla_si_youtube_la_rechaza(tmp_path, capsys):
    import io
    import sys
    import urllib.error
    sys.path.insert(0, "tools/noticiero_video")
    from subir import poner_miniatura
    png = tmp_path / "miniatura.png"
    png.write_bytes(b"\x89PNG")
    vistos = []

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def ok(req, timeout=0):
        vistos.append(req.full_url)
        return R()

    assert poner_miniatura("tok", "abc", str(png), abrir=ok) is True
    assert vistos == ["https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId=abc"]

    def rechaza(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(b'{"error":{"errors":[{"reason":"forbidden"}]}}'))

    assert poner_miniatura("tok", "abc", str(png), abrir=rechaza) is False
    assert "youtube.com/verify" in capsys.readouterr().out
    assert poner_miniatura("tok", "abc", str(tmp_path / "no.png"), abrir=ok) is False


def test_miniatura_no_termina_en_preposicion():
    m = _miniatura()
    t = m.limpiar("Van nueve funcionarios del Edomex procesados tras ser detenidos en el operativo Enjambre contra la corrupción municipal")
    assert t == "Van nueve funcionarios del Edomex procesados tras ser detenidos…"


def test_solo_miniatura_valida_el_video_y_las_llaves(monkeypatch, tmp_path):
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    assert S.solo_miniatura("no-valido", str(tmp_path)) is False
    assert S.solo_miniatura("WWnwoTZ51Wg", str(tmp_path)) is False  # sin llaves no hace nada


def test_solo_miniatura_usa_la_imagen_del_directorio(monkeypatch, tmp_path):
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setattr(S, "token_de_acceso", lambda *a: "acceso")
    vistos = []
    monkeypatch.setattr(S, "poner_miniatura", lambda acceso, vid, archivo: vistos.append((acceso, vid, archivo)) or True)
    assert S.solo_miniatura("WWnwoTZ51Wg", str(tmp_path)) is True
    assert vistos == [("acceso", "WWnwoTZ51Wg", os.path.join(str(tmp_path), "miniatura.png"))]


def test_lo_que_viene_una_sola_nota_por_ley():
    # 18-dic-2026: dos notas de la misma Ley de Rentas de la CDMX en «Lo que viene».
    s = lambda t, p, u: {"estado": "en curso", "titulo": t, "probabilidad": p, "actualizado": "2026-12-18", "url": u,  # noqa: E731
                         "etapa_nombre": "Aprobada", "horizonte_meses": "1–3"}
    agenda = {"senales": [s("Ley de Rentas Justas no aplicará a contratos existentes; entrará en vigor hasta 2027", 0.9, "https://a.mx/1"),
                          s("Aprueban nueva ley de rentas en CDMX", 0.8, "https://b.mx/2"),
                          s("Senado aprueba reforma a la Ley de Aguas Nacionales", 0.7, "https://c.mx/3")]}
    titulos = [n["titulo"][:20] for n in G.notas_agenda(agenda, "2026-12-18")]
    assert len(titulos) == 2 and not any(t.startswith("Aprueban nueva ley") for t in titulos)


def test_miniatura_quita_etiqueta_en_vivo_y_fecha_del_dia_anterior():
    """20-dic-2026: la miniatura del domingo decía «EN VIVO | … hoy sábado 19 de diciembre: dictan prisión…»."""
    t = ("EN VIVO | Seguridad, crimen y narcotráfico en México hoy sábado 19 de diciembre: dictan prisión preventiva "
         "a alcaldesa de Donato Guerra, Edomex, por peculado")
    m = _miniatura()
    r = m.limpiar(t, "")
    assert r.startswith("Dictan prisión preventiva a alcaldesa de Donato Guerra")
    assert "EN VIVO" not in r and "sábado 19" not in r
    assert m.limpiar("Minuto a minuto: Sismo sacude Oaxaca y deja daños en tres municipios", "") == \
        "Sismo sacude Oaxaca y deja daños en tres municipios"
    assert m.limpiar("Envían vivos a los rehenes", "") == "Envían vivos a los rehenes"
