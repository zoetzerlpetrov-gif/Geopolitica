"""Constructor de capas estáticas: conversión de los cables submarinos de TeleGeography."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "capas"))
import construir as c  # noqa: E402


def test_cables_y_aterrizajes():
    cables = {"features": [
        {"type": "Feature", "properties": {"id": "marea", "name": "MAREA"},
         "geometry": {"type": "MultiLineString", "coordinates": [[[-2.123456, 43.3], [-75.1, 36.9]]]}},
        {"type": "Feature", "properties": {"id": "sin-geo"}, "geometry": None},
    ]}
    aterrizajes = {"features": [
        {"type": "Feature", "properties": {"id": "bilbao-spain", "name": "Bilbao, Spain"}, "geometry": {"type": "Point", "coordinates": [-2.9, 43.3]}},
    ]}
    out = c.cables_de_geojson(cables, aterrizajes)
    assert [f["properties"]["st"] for f in out] == ["cables_submarinos", "aterrizajes_cable"]
    assert out[0]["properties"]["id"] == "tgc:marea" and out[0]["properties"]["z"] == 0
    assert out[0]["geometry"]["coordinates"][0][0] == [-2.1235, 43.3]
    assert out[1]["properties"]["id"] == "tgl:bilbao-spain" and out[1]["properties"]["z"] == 4


def test_cables_tiene_constructor_y_esta_habilitada():
    import json
    cfg = json.load(open(os.path.join(ROOT, "config", "capas.json"), encoding="utf-8"))
    fam = next(f for f in cfg["familias"] if f["id"] == "cables")
    assert fam["habilitada"] and "cables" in c.FAMILIAS


def test_camaras_solo_enlace_y_con_revision():
    out = c.camaras(revisar=lambda url: "ok", externas=False)
    assert out and all(f["properties"]["x"].startswith("https://") for f in out)
    assert all(f["properties"]["t"] in ("organismo_publico", "operador_turistico") for f in out)
    assert all(f["properties"]["v"].startswith("ok (") for f in out)
    import json
    cat = json.load(open(os.path.join(ROOT, "config", "entities.json"), encoding="utf-8"))
    subtipos = {s["id"] for k in cat["categorias"] if k["id"] == "camaras" for s in k["subtipos"]}
    assert {f["properties"]["st"] for f in out} <= subtipos


def test_enlace_responde_respeta_robots():
    assert c.enlace_responde("https://x.org/cam", robots=lambda u: "User-agent: *\nDisallow: /cam", abrir=lambda u: b"") == "robots.txt no permite revisarlo"
    assert c.enlace_responde("https://x.org/cam", robots=lambda u: "", abrir=lambda u: b"") == "ok"


DT = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "id": "C01502", "geometry": {"type": "Point", "coordinates": [24.7, 60.2, 0]},
     "properties": {"id": "C01502", "name": "vt1_Espoo_Hirvisuo", "collectionStatus": "GATHERING",
                    "presets": [{"id": "C0150200", "inCollection": True}, {"id": "C0150201", "inCollection": False}]}},
    {"type": "Feature", "id": "C09999", "geometry": {"type": "Point", "coordinates": [25, 61]},
     "properties": {"id": "C09999", "name": "x", "collectionStatus": "REMOVED_TEMPORARILY", "presets": [{"id": "C0999900"}]}},
]}
CT = {"data": [
    {"cctv": {"index": "1", "inService": "true", "location": {"district": "7", "locationName": "I-5 at Main St", "route": "I-5", "longitude": "-118.2", "latitude": "34.05"},
              "imageData": {"static": {"currentImageURL": "https://cwwp2.dot.ca.gov/data/d7/cctv/image/a/a.jpg"}}}},
    {"cctv": {"index": "2", "inService": "false", "location": {"longitude": "-118", "latitude": "34"}, "imageData": {"static": {"currentImageURL": "https://x/y.jpg"}}}},
    {"cctv": {"index": "3", "inService": "true", "location": {"longitude": "", "latitude": "34"}}},
]}


def test_camaras_digitraffic_solo_activas_con_imagen_del_operador():
    out = c.camaras_digitraffic(DT)
    assert len(out) == 1
    p = out[0]["properties"]
    assert p["imgs"] == ["https://weathercam.digitraffic.fi/C0150200.jpg"] and p["lic"] == "CC BY 4.0" and p["st"] == "trafico"
    assert p["n"] == "vt1 Espoo Hirvisuo"


def test_camaras_caltrans_en_servicio():
    out = c.camaras_caltrans(CT)
    assert [f["properties"]["n"] for f in out] == ["I-5 · I-5 at Main St"]
    assert out[0]["geometry"]["coordinates"] == [-118.2, 34.05]


def test_camaras_nyc_solo_en_linea_con_imagen():
    lista = [{"id": "a1", "name": "Central Park West @ 86 St", "area": "Manhattan", "latitude": 40.7853, "longitude": -73.96935, "isOnline": "true",
              "imageUrl": "https://webcams.nyctmc.org/api/cameras/a1/image"},
             {"id": "b2", "name": "Apagada", "latitude": 40.7, "longitude": -74, "isOnline": "false", "imageUrl": "https://webcams.nyctmc.org/api/cameras/b2/image"},
             {"id": "c3", "name": "Sin posición", "latitude": None, "longitude": -74, "isOnline": "true", "imageUrl": "https://x/i"}]
    out = c.camaras_nyc(lista)
    assert len(out) == 1 and c.camaras_nyc({"error": 1}) == []
    p = out[0]["properties"]
    assert p["id"] == "ny:a1" and p["imgs"] == ["https://webcams.nyctmc.org/api/cameras/a1/image"] and p["lugar"] == "Manhattan"
    assert out[0]["geometry"]["coordinates"] == [-73.96935, 40.7853]


def test_fuente_de_camaras_tolera_fallas(monkeypatch):
    monkeypatch.setattr(c, "robots_permite", lambda u, robots=None: True)
    def leer(u):
        if "D02" in u:
            raise OSError("caída")
        return CT
    out = c._fuente_camaras("caltrans", [c.CALTRANS.format(d=1), c.CALTRANS.format(d=2)], c.camaras_caltrans, leer=leer)
    assert len(out) == 1 and c.CAM_FUENTES["caltrans"].startswith("ok (1); fallaron 1 de 2")


def test_presas_y_ductos_desde_osm(monkeypatch):
    def falso(selectores, familia="", salida="center"):
        if familia == "presas":
            return [{"type": "way", "id": 1, "center": {"lat": 17.0, "lon": -93.4}, "tags": {"name": "Presa Chicoasén", "power": "plant", "height": "261"}},
                    {"type": "node", "id": 2, "lat": 25.0, "lon": -100.0, "tags": {"name": "Presa El Cuchillo"}}]
        assert salida == "geom"
        return [{"type": "way", "id": 3, "tags": {"name": "Gasoducto Sur de Texas-Tuxpan", "substance": "gas", "operator": "IEnova"},
                 "geometry": [{"lat": 25.9, "lon": -97.1}, {"lat": 21.0, "lon": -97.3}]},
                {"type": "way", "id": 4, "tags": {"name": "x", "substance": "oil"}, "geometry": [{"lat": 1, "lon": 1}]}]
    monkeypatch.setattr(c, "overpass", falso)
    monkeypatch.setattr(c, "Paises", lambda: type("P", (), {"de": lambda self, lon, lat: "MEX"})())
    p = c.presas()
    assert [f["properties"]["st"] for f in p] == ["presa_hidro", "presa_otros"] and p[0]["properties"]["x"] == "261 m de altura"
    d = c.ductos()
    assert len(d) == 1 and d[0]["geometry"]["type"] == "LineString" and d[0]["properties"]["st"] == "ductos_gas"
    assert d[0]["properties"]["id"] == "osm:w3" and d[0]["properties"]["p"] == "MEX"
    import json
    cat = json.load(open(os.path.join(ROOT, "config", "entities.json"), encoding="utf-8"))
    ids = {s["id"] for k in cat["categorias"] for s in k["subtipos"]}
    assert {"presa_hidro", "presa_otros", "ductos_gas", "ductos_petroleo"} <= ids


def test_rellenar_zonas_sin_respuesta_con_la_corrida_anterior(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "SALIDA", str(tmp_path))
    punto = lambda i, lon, lat: c.feat(c.punto(lon, lat), {"id": f"osm:n{i}", "n": "", "st": "presa_otros", "p": "", "x": ""}, 6)  # noqa: E731
    linea = c.feat({"type": "LineString", "coordinates": [[-95, 20], [-94, 21]]}, {"id": "osm:w9", "n": "", "st": "ductos_gas", "p": "", "x": ""}, 3)
    c.guardar_crudo("presas", [punto(1, -99, 19), punto(2, 10, 50), linea])
    assert len(c.leer_crudo("presas")) == 3
    nuevos = [punto(2, 10, 50)]
    todos, n = c.rellenar_faltantes(nuevos, c.leer_crudo("presas"), [[15, -100, 22.5, -90]])
    assert n == 2 and {f["properties"]["id"] for f in todos} == {"osm:n1", "osm:n2", "osm:w9"}
    assert c.rellenar_faltantes(nuevos, [], [[15, -100, 22.5, -90]])[1] == 0


# ---------------- Dominio de grupos armados (UCDP) y religiones (Pew/OWID) ----------------
import json  # noqa: E402

import dominio as D  # noqa: E402


def test_enlaces_ucdp():
    html = '<a href="/downloads/ged/ged241-csv.zip">x</a><a href="ged/ged251-csv.zip">y</a><a href="candidateged/GEDEvent_v26_0_3.csv">c</a><a href="/x.pdf">p</a>'
    ged, cand = D.enlaces_ucdp(html)
    assert ged == "https://ucdp.uu.se/downloads/ged/ged251-csv.zip"
    assert cand == ["https://ucdp.uu.se/downloads/candidateged/GEDEvent_v26_0_3.csv"]


def test_actores_no_estatales():
    assert D.actores_no_estatales({"type_of_violence": "1", "side_a": "Government of Mali", "side_b": "JNIM"}) == ["JNIM"]
    assert D.actores_no_estatales({"type_of_violence": "2", "side_a": "CJNG", "side_b": "Sinaloa Cartel"}) == ["CJNG", "Sinaloa Cartel"]
    assert D.actores_no_estatales({"type_of_violence": "3", "side_a": "Government of X", "side_b": "Civilians"}) == []


def test_dominio_y_disputa_por_celda():
    import datetime as dt
    filas = ["id,date_start,latitude,longitude,type_of_violence,side_a,side_b,best,country"]
    # Celda A (Sinaloa): 4 eventos, todos del mismo grupo → dominio
    filas += [f"a{i},2026-01-0{i + 1},24.8,-107.4,3,Sinaloa Cartel - Chapitos,Civilians,1,Mexico" for i in range(4)]
    # Celda B (Michoacán): dos grupos que pelean → disputa
    filas += [f"b{i},2026-02-0{i + 1},19.4,-102.1,2,CJNG,Carteles Unidos,2,Mexico" for i in range(3)]
    # Fuera de ventana
    filas += ["c1,2020-01-01,19.4,-102.1,2,X,Y,50,Mexico"]
    ev = list(D.leer_eventos(["\n".join(filas)], dt.date(2025, 1, 1)))
    assert len(ev) == 7
    feats = D.cobertura_dominio(D.agregar_celdas(ev))
    por_estado = {f["properties"]["st"]: f["properties"] for f in feats}
    assert por_estado["conflicto_dominio"]["n"] == "Sinaloa Cartel - Chapitos"
    assert por_estado["conflicto_disputa"]["n"].startswith("Disputa: ")
    assert json.loads(por_estado["conflicto_disputa"]["actores"])[0][1] == 50
    assert all(f["geometry"]["type"] == "Polygon" for f in feats)


def test_religiones_desde_csv_owid():
    html = '<a href="/grapher/share-of-population-christian">a</a><a href="/grapher/share-folk-religions?x=1">b</a><a href="/grapher/gdp">c</a>'
    assert D.slugs_religion(html) == ["share-folk-religions", "share-of-population-christian"]
    csv_ = "Entity,Code,Year,Christians share\nMexico,MEX,2010,0.9\nMexico,MEX,2020,0.88\nWorld,OWID_WRL,2020,0.29\n"
    datos = D.leer_csv_owid(csv_, "share-of-population-christian")
    assert datos == {"MEX": {"cristianismo": 0.88}}
    paises = {"features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}, "properties": {"iso3": "MEX", "nombre": "México"}}]}
    f = D.features_religion(paises, {"MEX": {"cristianismo": 0.88, "sin_religion": 0.1, "populares": 0.01}})[0]["properties"]
    assert f["st"] == "religion_cristianismo" and json.loads(f["porcentajes"])["cristianismo"] == 88.0
    assert D.categoria_de("Share of population with folk religions") == "populares"
    assert D.categoria_de("Religiously unaffiliated") == "sin_religion"


def test_religiones_conteos_a_porcentaje():
    import dominio as D
    assert D.normalizar_porcentajes({"cristianismo": 270000.0, "sin_religion": 70000.0, "otras": 84.0, "islam": 0.0}) == {"cristianismo": 79.4, "sin_religion": 20.6, "islam": 0.0}
    assert D.normalizar_porcentajes({"cristianismo": 0.6, "islam": 0.4}) == {"cristianismo": 60.0, "islam": 40.0}


def test_petroleo_y_farmaceuticas_combinan_wikidata_y_osm(monkeypatch):
    def osm(selectores, familia="", salida="center"):
        if familia == "petroleo_gas":
            return [{"type": "node", "id": 1, "lat": 19.4, "lon": -92.0, "tags": {"name": "Akal-C", "operator": "Pemex"}},
                    {"type": "node", "id": 2, "lat": 54.0, "lon": 7.0, "tags": {"name": "Subestación", "power": "substation"}},
                    {"type": "node", "id": 3, "lat": 54.1, "lon": 7.1, "tags": {"name": "Wind farm platform"}}]
        return [{"type": "way", "id": 9, "center": {"lat": 19.3, "lon": -99.1}, "tags": {"name": "Planta Birmex", "product": "vaccines"}}]

    def sparql(q):
        fila = {"x": {"value": "http://www.wikidata.org/entity/Q5"}, "xEs": {"value": "Cantarell"}, "coord": {"value": "Point(-92.2 19.6)"},
                "n": {"value": "15"}, "sedeEs": {"value": "Ciudad de México"}}
        return {"results": {"bindings": [fila]}}
    monkeypatch.setattr(c, "overpass", osm)
    monkeypatch.setattr(c, "_sparql", sparql)
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "Paises", lambda: type("P", (), {"de": lambda self, lon, lat: "MEX"})())
    p = c.petroleo_gas()
    assert [f["properties"]["st"] for f in p] == ["campo_petrolero", "plataforma_marina"]  # sin las plataformas eólicas
    # El operador va en su propia propiedad, con el país de su sede y si es nacional.
    assert {k: p[1]["properties"][k] for k in ("op", "o", "nac", "est")} == {"op": "Pemex", "o": "MX", "nac": "n", "est": "1"}
    f = c.farmaceuticas()
    assert [x["properties"]["st"] for x in f] == ["farma_sede", "farma_planta"] and f[1]["properties"]["x"] == "vaccines"
    import json
    cat = json.load(open(os.path.join(ROOT, "config", "entities.json"), encoding="utf-8"))
    ids = {s["id"]: s.get("familia") for k in cat["categorias"] for s in k.get("subtipos", [])}
    capas = json.load(open(os.path.join(ROOT, "config", "capas.json"), encoding="utf-8"))["familias"]
    for fam in ["ferrocarriles", "autopistas", "nuclear", "investigacion", "farmaceuticas", "petroleo_gas", "espacio", "fronteras", "desaladoras"]:
        assert fam in c.FAMILIAS and any(x["id"] == fam and x["habilitada"] for x in capas)
        assert fam in ids.values(), fam


def test_relieve_wikidata_agrega_valle_de_mexico_y_usa_copia_si_falla(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "RELIEVE_CACHE", str(tmp_path / "relieve.json.gz"))
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "CLASES_RELIEVE", [("Q39816", "valles", 3, 5), ("Q34038", "cascadas", 2, 6)])
    fila = lambda q, es, en, lon, lat, n, alt=None: {"x": {"value": f"http://www.wikidata.org/entity/{q}"}, **({"xEs": {"value": es}} if es else {}),
                                                     **({"xEn": {"value": en}} if en else {}), "coord": {"value": f"Point({lon} {lat})"},
                                                     "n": {"value": str(n)}, "iso": {"value": "MEX"}, **({"alt": {"value": str(alt)}} if alt else {})}
    respuestas = {"Q39816": [fila("Q50647", "Valle de México", "Valley of Mexico", -98.867, 19.667, 40), fila("Q1", "", "", 0, 0, 5),
                             fila("Q2", "Death Valley", "Death Valley", -116.8, 36.5, 60)],
                  "Q34038": [fila("Q3", "", "Basaseachi Falls", -108.21, 28.17, 8)]}
    consultar = lambda q: {"results": {"bindings": respuestas[[k for k in respuestas if f"wd:{k} " in q][0]]}}
    out = c.relieve_wikidata({("valles", "death valley")}, consultar)
    nombres = {f["properties"]["n"]: f["properties"]["st"] for f in out}
    assert nombres == {"Valle de México": "valles", "Basaseachi Falls": "cascadas"}  # sin nombre: fuera; Death Valley ya está en Natural Earth
    assert out[0]["tippecanoe"]["minzoom"] == 3  # 40 Wikipedias: aparece antes
    # Wikidata no responde: se usan los registros de la corrida anterior.
    def falla(q):
        raise RuntimeError("429")
    out2 = c.relieve_wikidata(set(), falla)
    assert {f["properties"]["n"] for f in out2} == {"Valle de México", "Death Valley", "Basaseachi Falls"}


def test_rutas_maritimas_un_tramo_por_linea_y_nivel():
    fc = {"features": [
        {"geometry": {"type": "MultiLineString", "coordinates": [[[-79.9, 9.1], [-79.5, 8.9]], [[32.3, 31.2], [32.5, 29.9]], [[1, 1]]]}, "properties": {"Type": "Major"}},
        {"geometry": {"type": "LineString", "coordinates": [[100.123456, 1.2], [104, 1.3]]}, "properties": {"Type": "Minor"}},
        {"geometry": {"type": "Point", "coordinates": [0, 0]}, "properties": {"Type": "Middle"}}]}
    out = c.rutas_de_geojson(fc)
    assert [f["properties"]["st"] for f in out] == ["rutas_principales", "rutas_principales", "rutas_menores"]  # el tramo de 1 punto y el punto: fuera
    assert [f["tippecanoe"]["minzoom"] for f in out] == [0, 0, 3]
    assert out[2]["geometry"]["coordinates"][0] == [100.1235, 1.2]


def test_investigacion_por_area_segun_el_nombre():
    import sitios as S
    st = lambda n, base="centro_investigacion": S.subtipo_investigacion({"st": base, "nombre": n})  # noqa: E731
    assert st("Instituto Nacional de Cancerología") == "investigacion_salud"
    assert st("Instituto Nacional de Medicina Genómica") == "investigacion_salud"
    assert st("Centro de Investigación Científica y de Educación Superior de Ensenada") == "centro_investigacion"
    assert st("Woods Hole Oceanographic Institution") == "investigacion_ambiente"
    assert st("Instituto Mexicano de Tecnología del Agua") == "investigacion_ambiente"   # el primero que coincide gana
    assert st("Instituto Nacional de Investigaciones Nucleares") == "investigacion_tecnologia"
    assert st("Observatorio Astronómico Nacional", "observatorio") == "observatorio"        # los demás subtipos no cambian


def test_embajadas_wikidata_sin_duplicar_las_de_osm():
    import sitios as S
    filas = [
        {"x": {"value": "http://www.wikidata.org/entity/Q1"}, "xEs": {"value": "Embajada de Francia en México"}, "coord": {"value": "Point(-99.13 19.43)"},
         "exacta": {"value": "false"}, "iso": {"value": "MEX"}, "envia": {"value": "fr"}},
        {"x": {"value": "http://www.wikidata.org/entity/Q1"}, "xEs": {"value": "Embajada de Francia en México"}, "coord": {"value": "Point(-99.19 19.42)"},
         "exacta": {"value": "true"}, "iso": {"value": "MEX"}, "envia": {"value": "fr"}},
        {"x": {"value": "http://www.wikidata.org/entity/Q2"}, "xEs": {"value": "Embajada de Japón en México"}, "coord": {"value": "Point(-99.13 19.43)"},
         "exacta": {"value": "false"}, "iso": {"value": "MEX"}, "envia": {"value": "jp"}},
        {"x": {"value": "http://www.wikidata.org/entity/Q3"}, "xEs": {"value": "Q3"}, "coord": {"value": "Point(1 1)"}},   # sin nombre
    ]
    reg = S.leer_diplomaticos(filas, "embassy", {})
    assert set(reg) == {"Q1", "Q2"} and reg["Q1"]["exacta"] and reg["Q1"]["lon"] == -99.19 and reg["Q1"]["envia"] == "FR"
    osm = [c.feat(c.punto(-99.2, 19.43), {"id": "osm:n1", "n": "Ambassade de France", "st": "embajadas_consulados", "p": "MEX", "x": "embassy|FR"}, 7)]
    out = S.fusionar_diplomaticos(osm, reg, c.feat, c.punto)
    assert [f["properties"]["id"] for f in out] == ["osm:n1", "wd:Q2"]               # Francia ya estaba en OSM
    assert out[1]["properties"]["x"] == "embassy|JP|aprox"                          # solo ciudad sede: aproximada


def test_plantillas_de_consulta_por_industria_y_por_pais():
    import sitios as S
    assert "?x wdt:P452 wd:Q507443 ;" in S.Q_INDUSTRIA % ("Q507443", 0)
    q = S.Q_EMPRESAS_PAIS % ("Q96", 1)
    assert "wdt:P17 wd:Q96" in q and "FILTER(?n >= 1)" in q and "wd:Q891723" in q
    assert all(len(c) == 5 for c in S.FAMILIAS["investigacion"])
    cat = json.load(open(os.path.join(ROOT, "config", "entities.json"), encoding="utf-8"))
    subtipos = {s["id"] for k in cat["categorias"] for s in k["subtipos"]}
    assert {c[1] for c in S.FAMILIAS["investigacion"]} | {a for a, _ in S.AREAS_INVESTIGACION} <= subtipos


def test_overpass_consulta_primero_las_zonas_que_fallaron_y_respeta_su_plazo(monkeypatch):
    pedidas = []

    def caja(q, intentos=3):
        pedidas.append(q)
        return [{"type": "node", "id": len(pedidas), "lat": 0, "lon": 0}]
    monkeypatch.setattr(c, "_overpass_caja", caja)
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "PREVIAS", {"militar": [(30, 0, 50, 180)]})
    out = c.overpass(['nwr["military"]'], "militar", cajas=[(-60, -180, 0, 0), (35, 10, 40, 20), (0, 0, 30, 180)])
    assert "(35,10,40,20)" in pedidas[0] and len(out) == 3
    assert c.HASTA[0] == c.PLAZO  # al terminar, el plazo vuelve al de la corrida


def test_cajas_previas_del_manifiesto():
    assert c.cajas_previas({"faltantes": [[0, 0, 30, 180]]}) == [(0, 0, 30, 180)]
    viejo = {"error": "sin respuesta en 2 zona(s); se reusaron 5 objetos de la corrida anterior en esas zonas: [[0, 0, 30, 180], [30.0, -180, 50, 0]]"}
    assert c.cajas_previas(viejo) == [(0, 0, 30, 180), (30.0, -180, 50, 0)]
    assert c.cajas_previas({"error": None}) == []


def test_overpass_sin_respuesta_anota_las_zonas_antes_de_fallar(monkeypatch):
    def caja(q, intentos=3):
        raise TimeoutError("plazo interno agotado")
    monkeypatch.setattr(c, "_overpass_caja", caja)
    monkeypatch.setattr(c, "FALTANTES", {})
    monkeypatch.setattr(c, "PREVIAS", {})
    try:
        c.overpass(['nwr["water_works"="desalination"]'], "desaladoras", cajas=[(0, 0, 30, 180)])
        assert False, "debía fallar"
    except RuntimeError:
        pass
    # Con las zonas anotadas, main() rellena con los objetos de OSM de la corrida anterior.
    assert c.FALTANTES["desaladoras"] == [[0, 0, 30, 180]]


def test_militar_usa_wikidata_aunque_overpass_no_responda(monkeypatch):
    fila = lambda q, en, lon, lat, op="": {"x": {"value": f"http://www.wikidata.org/entity/{q}"}, "xEn": {"value": en},
                                          "coord": {"value": f"Point({lon} {lat})"}, "n": {"value": "20"}, "iso": {"value": "USA"},
                                          **({"opEn": {"value": op}} if op else {})}
    respuestas = {"Q1324633": [fila("Q1", "Naval Station Norfolk", -76.3, 36.94, "United States Navy")],
                  "Q245016": [fila("Q2", "Ramstein Air Base", 7.6, 49.44, "United States Air Force"), fila("Q1", "Naval Station Norfolk", -76.3, 36.94)],
                  "Q131263": [fila("Q3", "Q3", 0, 0), fila("Q4", "Gendarmerie - Brigade de Sedan", 4.9, 49.7)]}
    monkeypatch.setattr(c, "_sparql", lambda q: {"results": {"bindings": next((v for k, v in respuestas.items() if f"wd:{k} ;" in q), [])}})
    monkeypatch.setattr(c, "overpass", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Overpass no respondió")))
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    out = c.militar()
    por_id = {f["properties"]["id"]: f["properties"] for f in out}
    assert set(por_id) == {"wd:Q1", "wd:Q2"}  # sin repetidos y sin el que solo tiene QID por nombre
    assert por_id["wd:Q1"]["st"] == "bases_navales" and por_id["wd:Q2"]["st"] == "bases_aereas"


def test_subtipo_militar():
    assert c.subtipo_militar("Base Aérea Militar No. 1", "", "bases_terrestres") == "bases_aereas"
    assert c.subtipo_militar("Fort Bragg", "United States Army", "bases_terrestres") == "bases_terrestres"
    assert c.subtipo_militar("Pentagon", "", "bases_terrestres") == "cuarteles_mando"


def test_wikidata_no_consulta_sin_plazo(monkeypatch):
    # Con el plazo agotado no se abre conexión: así los reintentos no pasan del límite de 90 min del job.
    def no_llamar(*a, **k):
        raise AssertionError("no debe consultar")
    monkeypatch.setattr(c.urllib.request, "urlopen", no_llamar)
    monkeypatch.setattr(c, "HASTA", [0])
    try:
        c._sparql("SELECT ?x WHERE {}")
    except TimeoutError:
        pass
    else:
        raise AssertionError("debió fallar por plazo")
