"""Noticiero DOMINUS (tools/noticiero/noticiero.py), sin red."""
import json
from urllib.parse import urlparse
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "noticiero"))
import noticiero as N  # noqa: E402

CFG = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "noticiero.json"), encoding="utf-8"))
REGLAS = N.reglas_de(CFG)
AHORA = datetime(2026, 10, 21, 12, tzinfo=timezone.utc)


def nota(u, t, f="2026-10-21T10:00:00Z", s=("geopolitica",), via="gdelt"):
    return {"t": t, "u": u, "m": "medio.com", "tipo": "", "f": f, "img": "", "s": list(s), "via": via}


def test_config_tiene_34_secciones_con_regex_valida_y_feeds_https():
    assert len(CFG["secciones"]) == 34
    assert len({s["id"] for s in CFG["secciones"]}) == 34
    for s in CFG["secciones"]:
        assert s["titulo"] and s["palabras"]
        re.compile(s["palabras"]), re.compile(s.get("gkg", ""))
        for f in s.get("feeds", []):
            assert f["url"].startswith("https://") and f["nombre"] and f["tipo"]


def test_gdelt_solo_en_secciones_con_gkg_y_con_limite_de_palabra():
    assert N.secciones_de("Gold prices hit record as central banks keep buying", "x.com", REGLAS) == ["oro"]
    # Antes entraban medallas de oro y «Together» (por «ether»).
    assert N.secciones_de("India wins gold medal at Asian Para Games", "x.com", REGLAS) == []
    assert N.secciones_de("Babies in Bloom brings Roanoke together", "x.com", REGLAS) == []
    assert "bonos" in N.secciones_de("Tasa de Cetes a 28 días baja a 6.2%", "x.com", REGLAS)
    # Geopolítica no usa GDELT (sus feeds bastan).
    assert "geopolitica" not in N.secciones_de("Putin agrees to resume talks on Ukraine war", "x.com", REGLAS)
    # Política de México: solo medios .mx; boletines de prensa fuera.
    assert "politica_mx" in N.secciones_de("Morena aprueba reforma judicial en el Senado", "eluniversal.com.mx", REGLAS)
    assert "politica_mx" not in N.secciones_de("Morena aprueba reforma judicial en el Senado", "infobae.com", REGLAS)
    excluir = re.compile(CFG["gkg_excluir_dominio"])
    assert N.secciones_de("Gold prices hit record high", "prnewswire.com", REGLAS, excluir) == []


def test_nota_gkg_toma_titulo_fecha_y_descarta_cortos():
    fila = [""] * 27
    fila[1], fila[3], fila[4] = "20261021103000", "reuters.com", "https://reuters.com/a"
    fila[26] = "<PAGE_TITLE>Copper prices climb as Chile mine output falls this week</PAGE_TITLE>"
    n = N.nota_gkg(fila, REGLAS)
    assert n["f"] == "2026-10-21T10:30:00Z" and n["s"] == ["metales"] and n["via"] == "gdelt" and n["m"] == "reuters.com"
    fila[26] = "<PAGE_TITLE>Copper prices</PAGE_TITLE>"
    assert N.nota_gkg(fila, REGLAS) is None


def test_feed_compartido_reparte_por_palabras_y_feed_unico_aporta_todo():
    items = [{"titulo": "Gold hits record as central banks buy", "url": "https://m/1", "fuente": "Mining", "tipo_fuente": "t", "fecha_utc": "2026-10-21T09:00:00Z"},
             {"titulo": "Una nota cualquiera de la revista", "url": "https://m/2", "fuente": "Mining", "tipo_fuente": "t", "fecha_utc": "2026-10-21T09:00:00Z"}]
    compartido = N.notas_de_feed(items, ["oro", "infantil"], REGLAS)
    assert len(compartido) == 1 and compartido[0]["s"] == ["oro"]
    assert len(N.notas_de_feed(items, ["oro"], REGLAS)) == 2


def test_unir_deduplica_conserva_72h_y_limita_por_seccion():
    nuevos = [nota("https://a/1", "Misiles sobre la frontera norte de Israel"),
              nota("https://b/1", "Misiles sobre la frontera norte de Israel", s=("organismos",), via="rss"),
              nota("https://a/2", "Nota vieja de hace cuatro días", f="2026-10-17T10:00:00Z")]
    out = N.unir([], nuevos, AHORA)
    assert len(out) == 1 and out[0]["via"] == "rss" and set(out[0]["s"]) == {"geopolitica", "organismos"}
    muchas = [nota(f"https://c/{i}", f"Titular número {i} de la guerra", f=f"2026-10-21T{i % 10:02d}:{i:02d}:00Z") for i in range(50)]
    out = N.unir([], muchas, AHORA, maximo=5)
    assert len(out) == 5 and out[0]["f"] >= out[-1]["f"]


def test_feed_general_de_una_sola_seccion_se_filtra_por_palabras():
    items = [{"titulo": "Trufas de chocolate, mezcal y naranja: receta fácil para preparar en casa", "url": "https://i/1", "fuente": "Infobae México",
              "tipo_fuente": "t", "fecha_utc": "2026-11-12T09:00:00Z"},
             {"titulo": "ASF detecta desvío de recursos y empresas fantasma en contratos de Segalmex", "url": "https://i/2", "fuente": "Infobae México",
              "tipo_fuente": "t", "fecha_utc": "2026-11-12T09:00:00Z"}]
    assert [n["u"] for n in N.notas_de_feed(items, ["politica_mx"], REGLAS, filtrar=True)] == ["https://i/2"]
    pol = next(s for s in CFG["secciones"] if s["id"] == "politica_mx")
    assert any(urlparse(f["url"]).hostname == "contralacorrupcion.mx" for f in pol["feeds"])
    assert next(f for f in pol["feeds"] if f["nombre"] == "Infobae México").get("filtrar") is True


def test_notas_guardadas_de_feeds_generales_tambien_se_filtran():
    previos = [{"t": "Trufas de chocolate: receta fácil", "u": "u1", "m": "Infobae México", "f": "2026-11-12T09:00:00Z", "s": ["politica_mx"], "via": "rss"},
               {"t": "Sheinbaum presenta reforma electoral", "u": "u2", "m": "Infobae México", "f": "2026-11-12T09:00:00Z", "s": ["politica_mx"], "via": "rss"},
               {"t": "Receta de pozole", "u": "u3", "m": "Otro medio", "f": "2026-11-12T09:00:00Z", "s": ["gastronomia_viajes"], "via": "rss"}]
    assert [n["u"] for n in N.refiltrar(previos, CFG, REGLAS)] == ["u2", "u3"]


def test_politica_incluye_medios_de_investigacion_por_gdelt():
    pol = next(s for s in CFG["secciones"] if s["id"] == "politica_mx")
    import re
    dom = re.compile(pol["gkg_dominio"], re.I)
    assert all(dom.search(d) for d in ("latinus.us", "animalpolitico.com", "aristeguinoticias.com", "proceso.com.mx"))
    assert not dom.search("notlatinus.us.example.com")
    assert any(urlparse(f["url"]).hostname == "quintoelab.org" for f in pol["feeds"])


LATINUS_FEED = next(fd for fd, _ in N.feeds_por_url(CFG).values() if fd['nombre'] == 'Latinus')


def sitemap_latinus(*entradas):
    return ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:n="http://www.google.com/schemas/sitemap-news/0.9">' + ''.join(
                f'<url><loc>{url}</loc><n:news><n:title>{titulo}</n:title>'
                f'<n:publication_date>{fecha}</n:publication_date></n:news></url>'
                for url, titulo, fecha in entradas) + '</urlset>').encode()


def test_latinus_fecha_real_orden_y_descarta_metadatos_invalidos():
    xml = sitemap_latinus(
        ('https://latinus.us/uno.html', 'Sheinbaum presenta reforma electoral', '2026-10-21T04:00:00-06:00'),
        ('https://latinus.us/dos.html', 'Morena debate nueva reforma electoral', '2026-10-21T05:00:00-06:00'),
        ('https://otro.mx/nota', 'No es del medio', '2026-10-21T10:00:00Z'),
        ('https://latinus.us/error', 'Sin fecha válida', 'error'),
        ('https://latinus.us/sin-zona', 'Sin zona horaria', '2026-10-21T10:00:00'))
    items = N.parsear_sitemap_noticias(xml, LATINUS_FEED)
    assert [n['url'] for n in items] == ['https://latinus.us/dos.html', 'https://latinus.us/uno.html']
    assert items[0]['fecha_utc'] == '2026-10-21T11:00:00Z'
    assert items[0]['fuente'] == 'Latinus'
    assert len(N.parsear_sitemap_noticias(xml, {**LATINUS_FEED, 'max_items': 1})) == 1


def test_latinus_se_lee_una_vez_y_llega_a_candidatos_del_video():
    sys.path.insert(0, os.path.join(N.ROOT, 'tools', 'noticiero_video'))
    import guion
    cfg = {'secciones': [{**s, 'feeds': [f for f in s.get('feeds', []) if f['nombre'] == 'Latinus']}
                         for s in CFG['secciones']]}
    llamadas = []
    def leer(fd):
        llamadas.append(fd['url'])
        return N.parsear_sitemap_noticias(sitemap_latinus(
            ('https://latinus.us/reforma.html', 'Morena aprueba reforma electoral en el Senado', '2026-10-21T05:00:00-06:00')),
            fd)
    notas, errores, ok = N.de_rss(cfg, REGLAS, leer=leer)
    assert llamadas == [LATINUS_FEED['url']] and ok == 1 and not errores
    candidatas = guion.candidatos_seccion({'notas': N.unir([], notas, AHORA)}, ahora_iso='2026-10-21T12:00:00Z')
    assert candidatas['politica_mx'][0]['medio'] == 'Latinus'
    assert candidatas['politica_mx'][0]['url'] == 'https://latinus.us/reforma.html'
    assert next(s for s in cfg['secciones'] if s['id'] == 'oficial_mx')['feeds']


def test_indice_noticias_respeta_robots_y_rss_conserva_su_lector(monkeypatch):
    import pytest
    monkeypatch.setattr(N.F, 'permitido_por_robots', lambda url: False)
    monkeypatch.setattr(N.F, 'get', lambda *a, **k: pytest.fail('No debe descargar si robots lo impide'))
    with pytest.raises(PermissionError):
        N.leer_feed(LATINUS_FEED)
    monkeypatch.setattr(N.F, 'rss', lambda fd: ['rss original'])
    assert N.leer_feed({'url': 'https://example.org/rss'}) == ['rss original']


def test_infobae_aporta_planes_en_familia_a_infantil_19_dic():
    # 19-dic-2026: la sección infantil solo traía ciencia y noticias para niños; los planes vienen de feeds generales filtrados.
    cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "noticiero.json"), encoding="utf-8"))
    reglas = N.reglas_de(cfg)
    it = lambda t, i: {"titulo": t, "url": f"https://www.infobae.com/mexico/{i}", "fuente": "Infobae México", "tipo_fuente": "t",  # noqa: E731
                       "fecha_utc": "2026-12-19T09:00:00Z"}
    items = [it("Qué hacer este fin de semana en CDMX: posadas navideñas y pista de hielo", 1),
             it("Clima CDMX hoy: se prevén lluvias", 2), it("El museo presenta una exposición de pintura en la ciudad", 3)]
    notas = N.notas_de_feed(items, ["infantil"], reglas, filtrar=True)
    assert [n["u"] for n in notas] == ["https://www.infobae.com/mexico/1"]
