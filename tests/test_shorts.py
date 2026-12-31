"""Shorts temáticos de YouTube (tools/shorts): paletas legibles, tema rotativo, filtros de titulares y subida privada."""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(RAIZ, "tools", "shorts"))
import paletas as P  # noqa: E402
import shorts as S  # noqa: E402
import subir_short as U  # noqa: E402

AHORA = datetime(2026, 11, 26, 18, tzinfo=timezone.utc)


def nota(t, m="Medio A", s="gastronomia_viajes", f="2026-11-26T10:00:00Z", u="https://ejemplo.mx/n"):
    return {"t": t, "m": m, "s": [s], "f": f, "u": u}


def test_paletas_legibles_y_rotan():
    for p in P.PALETAS:
        assert P.contraste(p["tinta"], p["fondo"]) >= 7, p["nombre"]
        assert P.contraste(p["fondo"], p["acento"]) >= 4.5, p["nombre"]
    nombres = {P.paleta_del_dia(f"2026-11-{d:02d}")["nombre"] for d in range(1, 9)}
    assert len(nombres) == len(P.PALETAS)
    assert P.paleta_del_dia("2026-11-26")["nombre"] != P.paleta_del_dia("2026-11-26", desfase=3)["nombre"]


def test_temas_configurados_y_rotacion():
    cfg = S.config()
    secciones = [t["seccion"] for t in cfg["temas"]]
    assert len(secciones) == len(set(secciones)) >= 10
    assert all(t.get("icono") and t.get("gancho") and t.get("hashtags") for t in cfg["temas"])
    dias = {S.tema_del_dia(cfg["temas"], f"2026-11-{d:02d}")["seccion"] for d in range(1, 15)}
    assert len(dias) == len(cfg["temas"])
    assert S.tema_del_dia(cfg["temas"], "2026-11-26", "clima")["seccion"] == "clima"


def test_titulares_en_espanol_sin_tragedias_en_temas_ligeros_y_medios_distintos():
    n = {"notas": [
        nota("Adulto mayor muere atragantado en restaurante de Monterrey", "MVS", u="https://a.mx/1"),
        nota("Extorsiones en aeropuerto de Los Cabos alertan a turistas", "MVS", u="https://a.mx/2"),
        nota("The best tacos in town are here and now", "Inglés", u="https://a.mx/3"),
        nota("El Museo de Antropología encabeza una lista de destinos para viajar", "Medio A", u="https://a.mx/4"),
        nota("Oaxaca prepara su feria del mezcal con 200 productores", "Medio A", u="https://a.mx/5"),
        nota("Nueva ruta aérea conecta Mérida con Bogotá desde diciembre", "Medio B", u="https://a.mx/6"),
        nota("Chefs mexicanos ganan premio en la guía de restaurantes de este año", "Medio C", u="https://a.mx/7"),
        nota("Campeche abre temporada de avistamiento de flamencos en la costa", "Medio D", u="https://a.mx/8"),
        nota("Puebla presenta su calendario de festivales gastronómicos del invierno", "Medio E", u="https://a.mx/9"),
    ]}
    items = S.elegir_titulares(n, "gastronomia_viajes", 3, ahora=AHORA, ligero=True)
    titulos = " ".join(i["titulo"] for i in items)
    assert len(items) == 3 and "muere" not in titulos and "Extorsiones" not in titulos and "tacos" not in titulos
    assert len({i["medio"] for i in items}) == 3
    # Sin «ligero», la nota trágica sí puede entrar (temas como política o clima)
    assert any("muere" in i["titulo"] for i in S.elegir_titulares(n, "gastronomia_viajes", 3, ahora=AHORA))


def test_guion_con_fuentes_y_metadatos_privados():
    tema = S.config()["temas"][0]
    items = [{"titulo": "Titular uno de prueba", "medio": "Medio A", "url": "https://a.mx/1", "fecha": "2026-11-26"},
             {"titulo": "Titular dos de prueba", "medio": "Medio B", "url": "https://b.mx/2", "fecha": "2026-11-26"}]
    g = S.guion(tema, items, "2026-11-26")
    assert [e["tipo"] for e in g["escenas"]] == ["portada", "nota", "nota", "cierre"]
    assert "#Shorts" in g["titulo"] and len(g["titulo"]) <= 100
    assert "Voz sintética" in g["descripcion"]
    lineas = g["descripcion"].split("\n")
    assert "• Titular uno de prueba — Medio A (https://a.mx/1)" in lineas
    m = U.metadatos(g, g["descripcion"])
    assert m["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    assert len(m["snippet"]["tags"]) <= 15


def test_sin_llaves_no_sube(tmp_path, monkeypatch):
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "guion.json").write_text(json.dumps({"titulo": "x"}), encoding="utf-8")
    assert U.subir(str(tmp_path)) is None


def test_violencia_fuera_en_todos_los_temas_y_emoji_por_titular():
    n = {"notas": [nota("Balacera en la capital deja heridos", "Medio A", s="politica_mx", u="https://a.mx/1"),
                   nota("El Congreso aprueba la reforma educativa en lo general", "Medio B", s="politica_mx", u="https://a.mx/2"),
                   nota("Senado discute el presupuesto para el próximo año", "Medio C", s="politica_mx", u="https://a.mx/3")]}
    items = S.elegir_titulares(n, "politica_mx", 3, ahora=AHORA)
    assert [i["medio"] for i in items] == ["Medio B", "Medio C"]
    assert S.emoji_de("Nueva ruta de vuelo a Cancún", "🍽️") == "✈️"
    assert S.emoji_de("Sin coincidencias aquí", "🍽️") == "🍽️"
    g = S.guion(S.config()["temas"][0], items, "2026-11-26")
    assert g["escenas"][-2]["voz"].startswith("Y para cerrar")
    assert g["escenas"][1]["voz"].startswith("Número uno")
    assert all(e["total"] == 2 for e in g["escenas"])


def test_voz_del_short_con_las_reglas_del_video_diario():
    """Las cifras, fechas y palabras en inglés se leen igual que en Brújula Diaria (en pantalla queda el texto original)."""
    tema = S.config()["temas"][0]
    items = [{"titulo": "Invierten 12,000 millones y el dólar cierra en 18.00", "medio": "milenio.com", "url": "https://www.milenio.com/1", "fecha": "2026-11-26"},
             {"titulo": "España reparte 12.000 euros a 15.123 familias", "medio": "El País", "url": "https://elpais.es/2", "fecha": "2026-11-26"},
             {"titulo": "Chile fija la tasa en 13,00 y Wall Street sube", "medio": "Medio C", "url": "https://c.cl/3", "fecha": "2026-11-26"}]
    g = S.guion(tema, items, "2026-11-26")
    v = [e["voz"] for e in g["escenas"][1:4]]
    assert "12000 millones" in v[0] and "18 punto cero cero" in v[0] and "milenio punto com" in v[0]
    assert "12000 euros a 15123 familias" in v[1]
    assert "13 punto cero cero" in v[2] and "Uol Strit" in v[2]
    assert g["escenas"][1]["titulo"] == items[0]["titulo"]


def test_short_de_vigilancia_de_brotes(tmp_path):
    (tmp_path / "salud_oficial.geojson").write_text(json.dumps({"features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]},
        "properties": {"enfermedad": "Nipah", "enf_id": "nipah", "grupo": "grave", "lugar": "Kerala", "pais_iso3": "IND", "nivel": 3, "fuente": "OMS · Brotes",
                       "date": AHORA.isoformat(), "url": "https://www.who.int/x"}}]}), encoding="utf-8")
    salud = S.leer_salud(str(tmp_path))
    items = S.items_brotes(salud, ahora=AHORA)
    assert items[0]["titulo"].startswith("Nipah en Kerala") and items[0]["alerta"] and items[0]["medio"] == "OMS"
    g = S.guion(S.TEMA_BROTES, items, "2026-11-26")
    assert g["escenas"][1]["voz"].startswith("Número uno: Nipah") and "cerebro" in g["escenas"][1]["voz"] and "notas" not in g["escenas"][1]["voz"]
    assert g["escenas"][1]["detalle"].startswith("Virus de murciélagos")
    cierre = g["escenas"][-1]
    assert cierre["titulo"] == "Infórmate y cuídate" and "gustó" not in cierre["voz"] and "centro de salud" in cierre["voz"] and cierre["cta"]
    assert "cosas que pasaron" not in g["escenas"][0]["voz"]
    assert S.leer_salud(str(tmp_path / "no-existe")) == {}


def test_la_misma_alerta_no_repite_el_short_de_brotes_al_dia_siguiente(tmp_path):
    """Una alerta de hace más de 26 h sigue en la lista de brotes, pero ya no desplaza al tema del día."""
    from datetime import timedelta
    def con_fecha(fecha):
        (tmp_path / "salud_oficial.geojson").write_text(json.dumps({"features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]},
            "properties": {"enfermedad": "Nipah", "enf_id": "nipah", "grupo": "grave", "lugar": "Kerala", "pais_iso3": "IND", "nivel": 3, "fuente": "OMS",
                           "date": fecha.isoformat(), "url": "https://www.who.int/x"}}]}), encoding="utf-8")
        return S.items_brotes(S.leer_salud(str(tmp_path)), ahora=AHORA)
    assert con_fecha(AHORA - timedelta(hours=10))[0]["alerta"]
    ayer = con_fecha(AHORA - timedelta(hours=30))
    assert ayer and ayer[0]["titulo"].startswith("Nipah") and not ayer[0]["alerta"]


def test_idioma_y_traduccion_de_titulares():
    assert S.idioma("Chasse aux ceintures de sécurité frauduleuses : la ceinture infrarouge est arrivée. Comment ça marche ?") == "fr"
    assert S.idioma("Polícia prende suspeitos de golpe do Pix em São Paulo") == "pt"
    assert S.idioma("Scam calls surge ahead of holiday shopping") == "en"
    assert S.idioma("Truffa del falso operatore bancario: come difendersi") == "it"
    assert S.idioma("Firma Maru Paquete Económico 2027") == "es" and S.idioma("Vítkova CPI Property dál prodává majetek, část aktiv sloučí") == "otro"
    assert S.idioma("TRNs: South Africa uncovers massive vehicle registration fraud involving foreign crime gangs") != "es"
    assert S.idioma("लोकबंधु अस्पताल में डिलीवरी के नाम पर वसूली का आरोप - Lok Bandhu Hospital Delivery Scam") == "otro"
    for t in ["El fraude que se atribuye a Claudio Rivas suma ya más de 182 millones", "Estafa telefónica en Monterrey",
              'Fraude en examen de la UNAM: vinculan a proceso a Helen "N": ¿cómo operaba?']:
        assert S.idioma(t) == "es", t
    nota = lambda t, m, u: {"t": t, "m": m, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["ciberseguridad"]}  # noqa: E731
    noticiero = {"notas": [nota("Chasse aux ceintures de sécurité frauduleuses : la ceinture infrarouge est arrivée. Comment ça marche ?", "linternaute.com", "a"),
                           nota("Estafa telefónica en Monterrey", "milenio.com", "b")]}
    # Sin traductor: el titular en francés se omite (antes pasaba por tener acentos).
    assert [i["titulo"] for i in S.elegir_titulares(noticiero, "ciberseguridad", ahora=AHORA)] == ["Estafa telefónica en Monterrey"]
    trad = lambda t: "Persiguen cinturones de seguridad fraudulentos: llega el cinturón infrarrojo"  # noqa: E731
    items = S.elegir_titulares(noticiero, "ciberseguridad", ahora=AHORA, traducir=trad)
    assert items[0]["titulo"] == "Estafa telefónica en Monterrey"  # el español va primero
    assert items[1]["titulo"].startswith("Persiguen cinturones") and items[1]["traducido"] and items[1]["original"].startswith("Chasse")
    assert S.traductor_ia(None) is None


def test_cierre_de_temas_serios_y_ia_en_el_workflow():
    items = [{"titulo": "Estafa telefónica en Monterrey", "medio": "milenio.com", "url": "https://b"}] * 2
    g = S.guion({"seccion": "ciberseguridad", "nombre": "Estafas", "gancho": "Que no te estafen", "icono": "🛡️"}, items, "2026-12-01")
    c = g["escenas"][-1]
    assert "gustó" not in c["titulo"] and "CONDUSEF" in c["voz"] and "like" not in c["voz"].lower()
    g = S.guion({"seccion": "espectaculos", "nombre": "Espectáculos", "gancho": "Lo de hoy", "icono": "🎬", "ligero": True}, items, "2026-12-01")
    assert g["escenas"][-1]["titulo"] == "¿Cuál te gustó más?"
    wf = open(os.path.join(RAIZ, ".github", "workflows", "youtube-shorts.yml"), encoding="utf-8").read()
    assert "IA_LOCAL_URL: ${{ steps.ia.outputs.url }}" in wf and "llama-server" in wf


def test_primero_espanol_y_solo_si_faltan_traducciones():
    nota = lambda t, m, u, h=0: {"t": t, "m": m, "u": f"https://{u}", "f": AHORA.replace(hour=AHORA.hour - h).isoformat(), "s": ["ciberseguridad"]}  # noqa: E731
    noticiero = {"notas": [nota("Ofcom warns against Christmas party text message by scammers", "oxfordmail.co.uk", "a"),
                           nota("Jharkhand Cybercrime: Deoghar Police Arrest 8 For Online Fraud", "rediff.com", "b"),
                           nota("Fraude en examen de la UNAM: vinculan a proceso a Helen N", "ejecentral.com.mx", "c", 3),
                           nota("El fraude que se atribuye a Claudio Rivas suma ya más de 182 millones", "diariodeleon.es", "d", 4)]}
    pedidas = []
    trad = lambda t: pedidas.append(t) or "Ofcom alerta por mensajes de estafadores sobre fiestas de Navidad"  # noqa: E731
    items = S.elegir_titulares(noticiero, "ciberseguridad", ahora=AHORA, traducir=trad)
    assert [i["url"] for i in items] == ["https://c", "https://d", "https://a"]  # los dos en español primero
    assert len(pedidas) == 1 and items[2]["traducido"]


def test_titulares_largos_se_omiten():
    largo = ("Algunas empresas piden a sus empleados registrar salida en el reloj checador mientras los obligan a seguir trabajando, "
             "una práctica común que afecta directamente en las nóminas, pero también en la salud")
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["ciberseguridad"]}  # noqa: E731
    items = S.elegir_titulares({"notas": [nota(largo, "a"), nota("Estafa telefónica en Monterrey", "b")]}, "ciberseguridad", ahora=AHORA)
    assert [i["url"] for i in items] == ["https://b"]


def test_estafas_que_prometen_consejos_los_dan():
    it = [{"titulo": "Compras de diciembre 2026: cómo identificar las estafas y qué hacer si es víctima de un fraude", "medio": "telemetro.com", "url": "https://x"},
          {"titulo": "Detenido un empleado en Granada por estafar 2.500 euros en cupones regalo", "medio": "m", "url": "https://y"}]
    r = S.con_consejos(it, "ciberseguridad")
    assert "precios muy por debajo" in r[0]["detalle"] and "Profeco" in r[0]["detalle"] and r[0]["orientacion"]
    assert "detalle" not in r[1]  # no promete consejos: solo el titular
    assert S.con_consejos(it, "espectaculos") == it
    g = S.guion({"seccion": "ciberseguridad", "nombre": "Estafas", "gancho": "Que no te estafen", "icono": "🛡️"}, r, "2026-12-01")
    assert "Desconfía de precios" in g["escenas"][1]["voz"] and "orientación general" in g["descripcion"]
    assert len(g["escenas"][-1]["voz"]) < 120  # cierre corto cuando ya hubo consejos


def test_idioma_casos_reales_dificiles_y_misma_historia():
    for t, esperado in [("PF cumpre 64 mandados contra esquema de fraude em criptoativos", "pt"), ("COP31: por que é hora de trocar metas por ação", "pt"),
                        ("Ex-presidente do DAE e dois servidores são alvos de buscas por suspeita de fraude", "pt"),
                        ("El Niño Is Spoiling the Party for Natural Gas Bulls", "en"),
                        ("Severe drought grips Tonga as El Nino takes toll on South Pacific island nations", "en"),  # reel de clima, 12-dic-2026
                        ("Las inundaciones provocadas por El Niño afectan a miles de ecuatorianos", "es"), ("Comida para llevar", "es"), ("Contra el fraude digital", "es"),
                        ("Bolsa Mexicana cierra noviembre con avance del 3.11 %", "es"), ("Peña Nieto reaparece", "es"),
                        ("Cyber Monday, attenzione al phishing: attività criminali 13 volte sopra la media", "it")]:
        assert S.idioma(t) == esperado, t
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["ciberseguridad"]}  # noqa: E731
    items = S.elegir_titulares({"notas": [nota("La Policía Nacional detiene en Granada a un hombre por estafar presuntamente más de 2.500 euros en cupones regalo", "a"),
                                          nota("Detenido un empleado en Granada por estafar 2.500 euros en cupones regalo", "b"),
                                          nota("Estafa telefónica en Monterrey", "c")]}, "ciberseguridad", ahora=AHORA)
    assert [i["url"] for i in items] == ["https://a", "https://c"]  # la misma historia de Granada no se repite


def test_acelerar_voz_en_vez_de_cortar():
    assert S.acelerar_voz(50, 52) is None  # cabe
    f = S.acelerar_voz(60, 52)
    assert 1.15 < f < 1.18  # 60/52 ≈ 1.154 (+1 % de margen)
    assert S.acelerar_voz(80, 52) is None  # más de 1.3×: se oiría acelerado


def test_short_especial_buffett():
    esp = json.load(open(os.path.join(RAIZ, "config", "especiales", "2026-12-02-buffett-short.json"), encoding="utf-8"))
    g = S.guion(esp["tema"], esp["items"], "2026-12-02")
    assert g["escenas"][0]["voz"].startswith("Edición especial") and "gustó" not in g["escenas"][-1]["voz"]
    assert sum(S.duracion_estimada(e["voz"]) for e in g["escenas"]) < 58


def test_italiano_cop31_no_pasa_como_espanol():
    assert S.idioma("Cop31 meglio nessun accordo che un accordo avvelenato") == "it"
    assert S.idioma("Sube el precio de la pizza en CDMX") == "es"
    assert S.idioma("Warren Buffett deja Berkshire con un récord") == "es"


def test_quita_medio_al_final_del_titular():
    assert S.sin_medio("Muhamad cuestiona postura de Colombia en la COP31 – Publimetro Colombia", "publimetro.co") == \
        "Muhamad cuestiona postura de Colombia en la COP31"
    assert S.sin_medio("México y EU – acuerdo comercial", "eluniversal.com.mx") == "México y EU – acuerdo comercial"


def _serie(id_, nombre, puntos, grupo="Verduras", unidad="pesos por kg (mayoreo)"):
    return {"id": id_, "nombre": nombre, "grupo": grupo, "unidad": unidad, "puntos": puntos}


PRECIOS_PRUEBA = {"series": [
    _serie("jitomate_bola", "Jitomate bola", [["2026-10-01", 50.0], ["2026-11-01", 65.95], ["2026-12-01", 111.0]]),
    _serie("cebolla", "Cebolla bola", [["2026-11-01", 18.58], ["2026-12-01", 19.4]]),  # sube 4 %: no cuenta
    _serie("papa", "Papa alpha", [["2026-11-01", 18.95], ["2026-12-01", 28.0]]),
    _serie("mango", "Mango ataulfo", [["2026-09-01", 43.45], ["2026-10-01", 60.0]], grupo="Frutas"),  # dato viejo: no cuenta
    _serie("gasolina_regular", "Gasolina regular", [["2026-11-08", 23.5], ["2026-12-08", 23.69]], grupo="Combustibles", unidad="pesos por litro"),
]}


def test_reel_de_precios_con_datos_oficiales():
    import precios as PR
    from datetime import date
    ref = PR.leer_json(PR.REFERENCIA)
    items = PR.items_precios(PRECIOS_PRUEBA, ref, date(2026, 12, 9))
    assert [i["titulo"] for i in items[:2]] == ["Jitomate bola: 111 pesos el kilo al mayoreo", "Papa alpha: 28 pesos el kilo al mayoreo"]
    assert "sube 68 % en lo que va de diciembre" in items[0]["detalle"] and items[0]["medio"] == "SNIIM"
    # Canasta del INEGI (noviembre) frente al salario mínimo vigente en diciembre de 2026: 4 × 5,044.55 / (315.04 × 30.4).
    assert items[2]["titulo"] == "Una familia de 4 necesita 2.1 salarios mínimos para lo básico"
    assert "20,178 pesos" in items[2]["detalle"]
    # Desde enero rige el salario 2027; con la canasta vieja (más de 80 días) el cierre es la gasolina.
    assert PR.salario_vigente(ref, date(2027, 1, 2))["diario"] == 348.12
    # La canasta del archivo real se actualiza cada mes: «vieja» se calcula desde su periodo y no con una fecha fija.
    viejo = PR.items_precios(PRECIOS_PRUEBA, ref, max(date(2027, 1, 20), date.fromisoformat(ref["canasta"]["periodo"] + "-01") + timedelta(days=PR.CANASTA_DIAS_MAX + 45)))
    assert viejo[-1]["titulo"] == "Gasolina regular: 23.69 pesos el litro en promedio"
    assert PR.items_precios({}, {}, date(2026, 12, 9)) == []


def test_especial_por_fecha_y_precios_el_miercoles(tmp_path, monkeypatch):
    cfg = S.config()
    assert cfg["precios_dia_semana"] == 2
    ruta = os.path.join(RAIZ, "config", "especiales", "2026-12-08-salario-canasta-short.json")
    # Se lanzó a mano el 8 dic: sin archivo con fecha del 9, ese día no se repite (vuelve el turno normal).
    assert not os.path.exists(os.path.join(RAIZ, "config", "especiales", "2026-12-09-short.json"))
    esp = json.load(open(ruta, encoding="utf-8"))
    g = S.guion(esp["tema"], esp["items"], "2026-12-09")
    assert sum(S.duracion_estimada(e["voz"]) for e in g["escenas"]) <= cfg["duracion_max_s"] + 5
    assert all(it["url"].startswith("https://www.") for it in esp["items"])
    monkeypatch.setattr(sys, "argv", ["shorts.py", str(tmp_path), "--fecha", "2026-12-08", "--especial", ruta, "--sin-video"])
    S.main()
    assert json.load(open(tmp_path / "guion.json", encoding="utf-8"))["titulo"].startswith("🛒 Sube el salario mínimo")
    # Un miércoles sin especial: reel de precios con los datos de PRECIOS_MX.
    datos = tmp_path / "precios_mx.json"
    datos.write_text(json.dumps(PRECIOS_PRUEBA), encoding="utf-8")
    monkeypatch.setenv("PRECIOS_MX", str(datos))
    monkeypatch.setattr(S, "leer_noticiero", lambda *a: [])
    monkeypatch.setattr(S, "leer_salud", lambda *a: {})
    monkeypatch.setattr(sys, "argv", ["shorts.py", str(tmp_path / "b"), "--fecha", "2026-12-16", "--sin-video"])
    S.main()
    assert json.load(open(tmp_path / "b" / "guion.json", encoding="utf-8"))["titulo"].startswith("🛒 Lo que está subiendo de precio")


def test_varios_reels_al_dia_y_brotes_solo_como_extra(tmp_path, monkeypatch):
    """Turno 0 y 1: dos temas de noticias distintos; turno 2: brotes solo con alerta nueva (ya no desplaza a las noticias)."""
    from datetime import date, timedelta
    cfg = S.config()
    temas = cfg["temas"]
    assert cfg["reels_por_dia"] == 3
    for k in range(len(temas)):
        d = date(2026, 12, 1) + timedelta(days=k)
        assert S.tema_del_turno(temas, d, 0)["seccion"] != S.tema_del_turno(temas, d, 1)["seccion"]
    assert {S.tema_del_turno(temas, date(2026, 12, 1) + timedelta(days=k), 1)["seccion"] for k in range(len(temas))} == {t["seccion"] for t in temas}
    ahora = datetime.now(timezone.utc)
    alerta = {"oficial": {"features": [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [0, 0]},
        "properties": {"enfermedad": "Nipah", "enf_id": "nipah", "grupo": "grave", "lugar": "Kerala", "pais_iso3": "IND", "nivel": 3,
                       "fuente": "OMS", "date": ahora.isoformat(), "url": "https://www.who.int/x"}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [30, 0]},
         "properties": {"enfermedad": "Ébola", "enf_id": "ebola", "grupo": "grave", "lugar": "Kasese", "pais_iso3": "UGA", "nivel": 3,
                        "fuente": "OMS", "date": (ahora - timedelta(hours=40)).isoformat(), "url": "https://www.who.int/y"}}]}}
    solo_uno = {"oficial": {"features": alerta["oficial"]["features"][:1]}}
    falsos = lambda n, seccion, *a, **k: [{"titulo": f"Nota {i} de {seccion} con datos", "medio": f"Medio {i}", "url": f"https://www.a.mx/{i}",  # noqa: E731
                                           "seccion": seccion} for i in range(3)]
    monkeypatch.setattr(S, "elegir_titulares", falsos)
    monkeypatch.setattr(S, "leer_noticiero", lambda *a: {})
    monkeypatch.setattr(S, "items_precios_de_hoy", lambda *a, **k: [])
    fecha = "2026-12-10"  # jueves sin especial
    def turno(n, salud):
        monkeypatch.setattr(S, "leer_salud", lambda *a: salud)
        out = tmp_path / f"t{n}-{len(list(tmp_path.iterdir()))}"
        monkeypatch.setattr(sys, "argv", ["shorts.py", str(out), "--fecha", fecha, "--turno", str(n), "--sin-video"])
        S.main()
        g = out / "guion.json"
        return json.load(open(g, encoding="utf-8"))["titulo"] if g.exists() else None
    t0, t1, t2 = turno(0, alerta), turno(1, alerta), turno(2, alerta)
    assert "Brotes" not in t0 and "Brotes" not in t1 and t0 != t1
    assert t2 and "Brotes" in t2
    assert turno(2, {}) is None  # sin alerta nueva no hay tercer reel
    assert turno(2, solo_uno) is None  # con un solo brote tampoco: no se rellena con otro tema de noticias
    wf = open(os.path.join(RAIZ, ".github", "workflows", "youtube-shorts.yml"), encoding="utf-8").read()
    assert "turno: [0, 1, 2]" in wf and '--turno "$TURNO"' in wf and "steps.hay.outputs.si == '1'" in wf


def test_contexto_de_la_nota_y_titular_en_tercera_persona(monkeypatch):
    """«Probé el Google Pixel Watch 5» no puede sonar como si lo hubiera probado el canal; cada nota lleva contexto."""
    it = {"titulo": "Probé el Google Pixel Watch 5: ¿vale la pena?", "medio": "Xataka México", "url": "https://www.xataka.com.mx/r"}
    # Sin IA: se cita como reseña del medio y no se inventa contexto.
    sin_ia = S.contextualizador(None)([it])[0]
    assert sin_ia["titulo"] == "Reseña de Xataka México: «Probé el Google Pixel Watch 5: ¿vale la pena?»" and "detalle" not in sin_ia
    assert S.titular_en_tercera("Apple lanza un nuevo iPhone", "X") == "Apple lanza un nuevo iPhone"
    # Resumen del medio: solo si robots.txt lo permite.
    pag = '<meta property="og:description" content="Análisis del reloj &amp; su batería en México">'
    assert S.resumen_del_medio("https://a.mx/n", leer=lambda u: "" if u.endswith("robots.txt") else pag) == "Análisis del reloj & su batería en México"
    assert S.resumen_del_medio("https://a.mx/n", leer=lambda u: "User-agent: *\nDisallow: /" if u.endswith("robots.txt") else pag) == ""
    # Con IA: titular neutral y una frase de contexto; si la IA responde en primera persona, se descarta.
    respuestas = iter([
        {"titular": "Una reseña de Xataka pone a prueba el Google Pixel Watch 5", "contexto": "El análisis revisa batería, pantalla y funciones de salud del reloj, y si conviene comprarlo en México"},
        {"titular": "Probé el reloj y me encantó", "contexto": "Yo lo usé una semana"}])

    class R:
        def __init__(self, d):
            self.d = d
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps(self.d, ensure_ascii=False)}}]}).encode()
    monkeypatch.setattr(S.urllib.request, "urlopen", lambda *a, **k: R(next(respuestas)))
    ctx = S.contextualizador("http://ia", resumen=lambda u: "Análisis del reloj en México")
    bien, mal = ctx([it]), ctx([it])
    assert bien[0]["titulo"].startswith("Una reseña de Xataka") and bien[0]["detalle"].startswith("El análisis revisa")
    assert mal[0]["titulo"].startswith("Reseña de Xataka México: «") and "detalle" not in mal[0]
    g = S.guion(S.tema_del_dia(S.config()["temas"], "2026-12-08", "tecnologia"), bien * 3, "2026-12-08")
    assert "El análisis revisa batería" in g["escenas"][1]["voz"] and "Probé" not in g["escenas"][1]["voz"]


def test_portugues_no_pasa_como_espanol():
    """8-dic-2026: «Litígio bancário deve distinguir golpe de fraude, diz diretor da Caixa» se leyó como español."""
    assert S.idioma("Litígio bancário deve distinguir golpe de fraude, diz diretor da Caixa") == "pt"
    assert S.idioma("Ciência e memória: a distância entre os dois") == "pt"
    for t in ("El golpe de calor afecta a la CDMX", "Le da un golpe al crimen la policía de Jalisco", "Diario de Yucatán: la ciencia y la memoria"):
        assert S.es_espanol(t), t


def test_misma_historia_con_un_nombre_propio_y_otra_palabra():
    """Reel de ciberseguridad del 8-dic: «WhatsApp» y «alerta» salieron dos veces con titulares distintos."""
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["ciberseguridad"]}  # noqa: E731
    items = S.elegir_titulares({"notas": [nota("WhatsApp introduce alerta de estafas para mensajes sospechosos", "a"),
                                          nota("Estados Unidos acusa a 31 extranjeros de fraude en seguros", "b"),
                                          nota("WhatsApp lanza función de alerta contra fraudes", "c"),
                                          nota("Bloquean páginas falsas que suplantan al SAT", "d")]}, "ciberseguridad", ahora=AHORA)
    assert [i["url"] for i in items] == ["https://a", "https://b", "https://d"]
    # Dos historias distintas que solo comparten un verbo común sí entran.
    items = S.elegir_titulares({"notas": [nota("Detienen en Puebla a red de fraude telefónico", "a"),
                                          nota("Detienen en Jalisco a falsos agentes del SAT", "b")]}, "ciberseguridad", ahora=AHORA)
    assert len(items) == 2


def test_reels_a_mano_no_saltan_los_reels_del_dia():
    """9-dic-2026: rehacer dos reels a mano en la madrugada hizo que el horario de las 09:11 creyera que ya había reels."""
    wf = open(os.path.join(RAIZ, ".github", "workflows", "youtube-shorts.yml"), encoding="utf-8").read()
    bloque = wf[wf.index("¿Ya hay short de hoy?"):wf.index("actions/checkout", wf.index("¿Ya hay short de hoy?"))]
    assert '"short (1)"' in bloque and '"Armar el short"' in bloque
    assert 'select(.name == "Armar el short" and .conclusion == "success")' in bloque


def test_portada_con_dato_grande():
    import sys
    sys.path.insert(0, "tools/shorts")
    from shorts import dato_portada
    d = dato_portada([{"titulo": "Sin cifras hoy", "medio": "A"}, {"titulo": "El jitomate subió 86 % en un mes", "medio": "SNIIM"}])
    assert d == {"dato": "86 %", "flecha": "sube", "contexto": "El jitomate subió 86 % en un mes", "fuente": "SNIIM"}
    assert dato_portada([{"titulo": "Cae 12.5% la venta de autos", "medio": "B"}])["flecha"] == "baja"
    assert dato_portada([{"titulo": "Pemex pierde $4,500 millones", "medio": "C"}])["dato"] == "$4,500 millones"
    # Ni años sueltos, ni nombres con número, ni cifras de víctimas en grande.
    assert dato_portada([{"titulo": "Inflación de 2026 en México", "medio": "D"}, {"titulo": "COVID-19 repunta", "medio": "E"},
                         {"titulo": "Sismo deja 300 muertos", "medio": "F"}]) is None


def _conspiracion(*titulos):
    return {"notas": [{"t": t, "m": f"medio{i}", "u": f"https://ejemplo{i}.com/n", "f": f"2026-12-11T10:0{i}:00Z", "s": ["conspiracion"]}
                      for i, t in enumerate(titulos)]}


AHORA_CONSP = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
TEMA_CONSP = next(t for t in json.load(open(os.path.join(RAIZ, "config", "shorts.json")))["temas"] if t["seccion"] == "conspiracion")


def test_teorias_descarta_titulares_que_no_hablan_del_tema():
    """11-dic-2026: «Las alertas tempranas salvan vidas…» salió en el reel de ovnis porque la sección se arma con el texto completo."""
    n = _conspiracion("Las alertas tempranas salvan vidas, pero la preparación es clave",
                      "Es falso que el cañón de Cotahuasi sea el más profundo del mundo",
                      "No, este video no muestra un muro fronterizo en Ceuta")
    titulos = [i["titulo"] for i in S.elegir_de(TEMA_CONSP, n, 3, ahora=AHORA_CONSP)]
    assert "Las alertas tempranas salvan vidas, pero la preparación es clave" not in titulos and len(titulos) == 2


def test_gancho_de_ovnis_solo_con_notas_de_ovnis():
    sin = _conspiracion("Es falso que el cañón de Cotahuasi sea el más profundo del mundo", "No, este video no muestra un muro en Ceuta",
                        "Minnesota busca frenar la desinformación sobre las vacunas")
    items = S.elegir_de(TEMA_CONSP, sin, 3, ahora=AHORA_CONSP)
    assert "Ovnis" not in S.tema_para(TEMA_CONSP, items)["gancho"]
    con = _conspiracion("Es falso que el cañón de Cotahuasi sea el más profundo del mundo", "El Pentágono publica nuevos videos de ovnis",
                        "Avistamiento de luces en Jalisco: qué se sabe", "Minnesota busca frenar la desinformación sobre las vacunas")
    items = S.elegir_de(TEMA_CONSP, con, 3, ahora=AHORA_CONSP)
    assert [i["titulo"] for i in items][:2] == ["Avistamiento de luces en Jalisco: qué se sabe", "El Pentágono publica nuevos videos de ovnis"]
    t = S.tema_para(TEMA_CONSP, items)
    assert t["gancho"].startswith("Ovnis") and t["icono"] == "🛸" and "patron" not in t


def test_clima_descarta_al_club_huracan_y_el_clima_de_negocios():
    # 12-dic-2026: el reel de clima leyó «Matías Biscay asume como director técnico de Huracán».
    tema = [t for t in S.config()["temas"] if t["seccion"] == "clima"][0]
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["clima"]}  # noqa: E731
    noticiero = {"notas": [nota("Matías Biscay asume como director técnico de Huracán", "a"),
                           nota("Mejora el clima de negocios en México según la Coparmex", "b"),
                           {**nota("Nuevo rumbo: Matías Biscay al mando de Galíndez y Caicedo en Huracán", "futbolizados.com"),
                            "u": "https://futbolizados.com/108532/nuevo-rumbo-matias-biscay-al-mando-de-galindez-y-caicedo-en-huracan/"},
                           {**nota("Biscay asumió su primer desafío en Huracán", "eldia.com"),
                            "u": "https://www.eldia.com/deportes/biscay-asumio-su-primer-desafio-en-huracan-deportes_1797057477"},
                           nota("Frente frío 11 se desplaza de México y temperaturas suben ligeramente", "c"),
                           nota("Las inundaciones provocadas por El Niño afectan a miles de ecuatorianos", "d"),
                           nota("Pronóstico: lluvias fuertes en Chiapas y Oaxaca este fin de semana", "e")]}
    items = S.elegir_de(tema, noticiero, 3, ahora=AHORA)
    assert [i["url"] for i in items] == ["https://c", "https://d", "https://e"]


def test_temas_ligeros_y_ciber_descartan_notas_de_otro_tema():
    # 13-dic-2026: «Gastronomía y viajes» leyó el escándalo de jugadores del Chelsea y un robo a un restaurante; «Clima» el
    # título de River Plate («sequía de títulos»); tecnología, cultura y ciberseguridad tenían notas de otros temas.
    temas = {t["seccion"]: t for t in S.config()["temas"]}
    pasa = lambda sec, t: bool(re.search(temas[sec]["requiere"], S.normal(t))) and not re.search(temas[sec].get("excluye") or "$^", S.normal(t))  # noqa: E731
    casos = [("gastronomia_viajes", "'Bad boys': jugadores del Chelsea que metieron mujeres a un hotel simulan que son esposados al festejar un gol", False),
             ("gastronomia_viajes", "Cae banda tras robar 120 mil pesos a restaurante de Cumbres en Monterrey", False),
             ("gastronomia_viajes", "Lenia Batres solicita que se haga pública la información sobre sus viajes y viáticos", False),
             ("gastronomia_viajes", "Presenta Sheinbaum plan de turismo comunitario sin intermediarios", True),
             # 27-dic-2026: «Gastronomía y viajes» leyó una nota política sobre un viaje de un senador.
             ("gastronomia_viajes", "Ciudadanos críticos con Fernández Noroña durante su viaje en Argentina", False),
             ("gastronomia_viajes", "Los mejores tacos de canasta para probar en tu viaje a la CDMX", True),
             ("clima", "River Plate se proclama campeón en Argentina y pone fin a su sequía de títulos", False),
             ("clima", "Hasta cuándo seguirán las lluvias en Buenos Aires, según el Servicio Meteorológico Nacional", True),
             ("tecnologia", "El Niños can trigger disease outbreaks. Can surveillance get ahead of it?", False),
             ("tecnologia", "Banxico advierte de un nuevo riesgo para los bancos: que miles de IA retiren el dinero", True),
             ("cultura", "Norma de la Cruz evita explicar doble nacionalidad y fotografía en festejo de López Obrador", False),
             ("cultura", "Lleva Lotería Nacional Museo de la Suerte a Tehuacán, Puebla", True),
             ("cultura", "Trump posa con Xi Jinping y Erdogan en la fotografía oficial del G20", False),  # reel del 16-dic-2026
             ("cultura", "México será invitado de honor en la Feria del Libro de Guatemala 2027", True),
             ("ciberseguridad", "Detenidos 5 miembros de organización especializada en robos con fuerza, hurtos y estafa, uno en Toledo", False),
             ("ciberseguridad", "Casos de robos y estafas a través de la banca digital suben en 129%", True),
             # 29-dic-2026: «Que no te estafen» leyó una nota de un delito violento (suplantó la identidad de su hermano).
             ("ciberseguridad", "Muere dominicano que violó menor y hermano al que suplantó", False),
             ("ciberseguridad", "La DGT alerta de fraude por correo y SMS sobre multas", True),
             # 14-dic-2026: «Espectáculos» leyó un premio de turismo del vino y una contratación en una empresa.
             ("espectaculos", "Baja California gana premio de turismo del vino en FIBEGA Awards 2026", False),
             ("espectaculos", "Breakaway contrata a Piper Heitzler como jefa de ingresos", False),
             ("espectaculos", "Zero A.D.: el nacimiento de Cristo abre taquilla con 14 millones", True),
             ("espectaculos", "Cierra Caifanes su gira con dos noches sold out en Monterrey", True)]
    for sec, titulo, esperado in casos:
        assert pasa(sec, titulo) == esperado, (sec, titulo)


def test_politica_sin_agenda_de_la_presidenta_y_corrupcion_primero():
    # 17-dic-2026 (pedido de la persona): el reel de política leyó dos notas de la mañanera sobre trenes.
    tema = [t for t in S.config()["temas"] if t["seccion"] == "politica_mx"][0]
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["politica_mx"]}  # noqa: E731
    noticiero = {"notas": [nota("Claudia Sheinbaum da avances en ferrovías en su programa mañanera", "a"),
                           nota("Sheinbaum destaca avance en trenes, prevé dejar 2,500 km de vías en su sexenio", "b"),
                           nota("El PRI elige candidato a la gubernatura de Sinaloa", "c"),
                           nota("Gobernadores de Nuevo León señalados por desvío de recursos", "d")]}
    items = S.elegir_de(tema, noticiero, 3, ahora=AHORA)
    assert [i["url"] for i in items] == ["https://d", "https://c"]


def test_vivienda_descarta_notas_policiacas_de_colonias_infonavit():
    # 19-dic-2026: el reel de bienes raíces leyó «Fiscalía busca a mujer desaparecida en Infonavit Nacional» (una colonia).
    tema = [t for t in S.config()["temas"] if t["seccion"] == "inmobiliario"][0]
    nota = lambda t, u: {"t": t, "m": u, "u": f"https://{u}", "f": AHORA.isoformat(), "s": ["inmobiliario"]}  # noqa: E731
    noticiero = {"notas": [nota("Fiscalía busca a mujer desaparecida en Infonavit Nacional", "a"),
                           {**nota("Vecinos de la Infonavit piden más patrullas", "puentelibre.mx"),
                            "u": "https://puentelibre.mx/local/buscan-a-joven-en-la-infonavit/"},
                           nota("La firma de hipotecas cae un 20% en octubre", "c"),
                           nota("Infonavit amplía créditos para vivienda nueva en 2027", "d"),
                           nota("Suben las rentas en Monterrey y Guadalajara", "e")]}
    items = S.elegir_de(tema, noticiero, 3, ahora=AHORA)
    assert [i["url"] for i in items] == ["https://c", "https://d", "https://e"]


def test_infantil_solo_promete_planes_si_las_notas_son_planes():
    # 19-dic-2026: el reel decía «Planes geniales para la familia» con notas de ciencia (NASA, matemáticas, BBC Newsround).
    tema = [t for t in S.config()["temas"] if t["seccion"] == "infantil"][0]
    ciencia = [{"titulo": "Roman de la NASA revela confeti cósmico en un cúmulo de galaxias"},
               {"titulo": "El mayor misterio de las matemáticas parece resuelto con ayuda de la IA"},
               {"titulo": "BBC Newsround ofrece versión en lengua de señas"}]
    assert "Planes" not in S.tema_para(tema, ciencia)["gancho"]
    planes = [{"titulo": "Talleres gratis de vacaciones en el Museo de Historia Natural"},
              {"titulo": "Festival navideño en el parque para niñas y niños"}, ciencia[0]]
    assert S.tema_para(tema, planes)["gancho"] == "Planes geniales para la familia"


def test_tecnologia_solo_promete_probar_si_las_notas_son_productos():
    # 22-dic-2026: el reel decía «Tecnología que vas a querer probar» con notas de controles de chips y ciberataques.
    tema = [t for t in S.config()["temas"] if t["seccion"] == "tecnologia"][0]
    politica = [{"titulo": "China acusa a Estados Unidos de coaccionar a países con controles de chips"},
                {"titulo": "Australia alerta de una segunda ola de ciberataques con herramientas de IA"},
                {"titulo": "Un experimento con agentes de OpenAI organiza una boda virtual"}]
    assert "probar" not in S.tema_para(tema, politica)["gancho"]
    productos = [{"titulo": "Samsung lanza su nuevo celular plegable en México"},
                 {"titulo": "WhatsApp estrena una función para editar fotos con IA"}, politica[0]]
    assert S.tema_para(tema, productos)["gancho"] == "Tecnología que vas a querer probar"


def test_corrupcion_y_tips_de_salud_solo_si_las_notas_lo_son():
    # 24-dic-2026: «Corrupción y señalamientos» salió con «Morena acusa al PAN de faltar a su palabra» e «INE mantiene
    # abiertas 348 investigaciones»; «Tips de salud que sí sirven» con el fin del brote de ébola en Kenia.
    temas = {t["seccion"]: t for t in S.config()["temas"]}
    pol = temas["politica_mx"]
    generales = [{"titulo": "Morena acusa al PAN de faltar a su palabra de no aliarse con el PRI"},
                 {"titulo": "INE mantiene abiertas 348 investigaciones"},
                 {"titulo": "La presidenta Sheinbaum aumenta sus viajes"}]
    assert "Corrupción" not in S.tema_para(pol, generales)["gancho"]
    corrupcion = [{"titulo": "Detienen a regidor de Morena por presunto fraude"},
                  {"titulo": "ASF detecta desvío de 300 millones en Segalmex"}, generales[0]]
    assert S.tema_para(pol, corrupcion)["gancho"].startswith("Corrupción")
    sal = temas["salud"]
    noticias = [{"titulo": "Kenia declara fin del brote de ébola tras 42 días sin casos"},
                {"titulo": "3 obstáculos para reformas en salud en el nuevo Congreso"}]
    assert "Tips" not in S.tema_para(sal, noticias)["gancho"]
    tips = [{"titulo": "Cinco consejos para dormir mejor en vacaciones"},
            {"titulo": "Cómo prevenir enfermedades respiratorias en invierno"}]
    assert S.tema_para(sal, tips)["gancho"] == "Tips de salud que sí sirven"


def test_cultura_solo_promete_planes_si_las_notas_son_planes():
    # 30-dic-2026: «Planes culturales que no te puedes perder» salió con teatro social, turismo en Japón y una nota sobre novelas.
    tema = [t for t in S.config()["temas"] if t["seccion"] == "cultura"][0]
    notas = [{"titulo": "El teatro nacional explora la realidad social a través de clásicos y obras contemporáneas"},
             {"titulo": "Japón atrae turistas por su cultura, comida, paisajes y clubes de anfitriones"},
             {"titulo": "¿Escribir novelas puede ser considerado un delito?"}]
    assert "Planes" not in S.tema_para(tema, notas)["gancho"]
    planes = [{"titulo": "Inaugura el Museo Tamayo exposición de arte contemporáneo con entrada libre"},
              {"titulo": "Festival de jazz en Coyoacán este fin de semana"}, notas[0]]
    assert S.tema_para(tema, planes)["gancho"] == "Planes culturales que no te puedes perder"
