"""Mismos índices públicos en el mapa, Noticiero y candidatos de video; sin red."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'noticiero'))
sys.path.insert(0, str(ROOT / 'tools' / 'noticiero_video'))
import noticiero as N
import guion as G


def indice(host):
    return f'''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:n="http://www.google.com/schemas/sitemap-news/0.9">
      <url><loc>https://{host}/reforma.html</loc><n:news>
        <n:title>Senado aprueba reforma electoral en México</n:title>
        <n:publication_date>2026-11-16T05:00:00-06:00</n:publication_date>
      </n:news></url>
      <url><loc>https://{host}/sin-fecha.html</loc><n:news><n:title>Sin fecha</n:title></n:news></url>
      <url><loc>https://otro.example/falso</loc><n:news><n:title>Otro sitio</n:title>
        <n:publication_date>2026-11-16T05:00:00-06:00</n:publication_date></n:news></url>
    </urlset>'''.encode()


def test_ambos_medios_llegan_del_indice_al_mapa_y_video(monkeypatch):
    cfg = json.loads((ROOT / 'config/noticiero.json').read_text())
    general = json.loads((ROOT / 'config/fuentes.json').read_text())
    nombres = {'MVS Noticias', 'Latinus'}
    cfg['secciones'] = [{**s, 'feeds': [f for f in s['feeds'] if f['nombre'] in nombres]}
                        for s in cfg['secciones']]
    feeds = [f for f in general['rss'] if f['nombre'] in nombres]
    assert len(feeds) == 2
    llamadas = []
    def get(url, **kwargs):
        llamadas.append(url)
        host = url.split('/')[2]
        return indice(host)
    monkeypatch.setattr(N.F, 'get', get)
    monkeypatch.setattr(N.F, 'permitido_por_robots', lambda url: True)
    for f in feeds:
        candidatos = N.F.rss(f)
        assert len(candidatos) == 1
        c = candidatos[0]
        assert c['fuente'] == f['nombre'] and c['fecha_utc'] == '2026-11-16T11:00:00Z'
        assert c['tipo_fuente'] == 'noticia' and c['pais_defecto'] == 'MEX'
        assert c['texto_clasificar'] == c['titulo'] and c['lat'] is None
    llamadas.clear()
    notas, errores, ok = N.de_rss(cfg, N.reglas_de(cfg))
    assert not errores and ok == 2 and len(llamadas) == 2  # una descarga por medio
    assert {n['m'] for n in notas} == nombres
    assert all('politica_mx' in n['s'] and 'oficial_mx' in n['s'] for n in notas)
    # Cada fuente puede aportar una nota; la unión del proyecto deduplica titulares iguales.
    for n in notas:
        candidatos = G.candidatos_seccion({'notas': [n]}, ahora_iso='2026-11-16T12:00:00Z')
        assert candidatos['politica_mx'][0]['medio'] == n['m']


def test_indices_no_se_descargan_si_robots_los_prohibe(monkeypatch):
    import pytest
    monkeypatch.setattr(N.F, 'permitido_por_robots', lambda url: False)
    monkeypatch.setattr(N.F, 'get', lambda *a, **k: pytest.fail('Descarga prohibida'))
    with pytest.raises(PermissionError):
        N.F.rss({'url': 'https://mvsnoticias.com/sitemaps/news.xml', 'formato': 'sitemap_noticias'})


def test_video_prioriza_corrupcion_latinus_mvs_y_financiero_solo_en_economia():
    """17-dic-2026 (pedido de la persona): menos portadas de la agenda de la presidenta, más corrupción y nepotismo,
    Latinus y MVS en Geopolítica y El Financiero solo en finanzas y economía."""
    import miniatura as Mi
    f = '2026-12-17T10:00:00Z'
    notas = [
        {'t': 'Sheinbaum inaugura hospital en Tlaxcala y anuncia nuevas becas', 'u': 'https://a.mx/1', 'm': 'a.mx', 'f': f, 's': ['politica_mx']},
        {'t': 'Denuncian nepotismo: hija del gobernador obtiene contrato millonario en la Secretaría de Salud', 'u': 'https://b.mx/2',
         'm': 'b.mx', 'f': f, 's': ['politica_mx']},
        {'t': 'El PRI elige a su candidato para la gubernatura de Sinaloa', 'u': 'https://c.mx/3', 'm': 'c.mx', 'f': f, 's': ['politica_mx']},
        {'t': 'Ataque con drones contra Kiev deja víctimas, informa el gobierno de Ucrania', 'u': 'https://latinus.us/mundo/2026/12/17/ataque',
         'm': 'Latinus', 'f': f, 's': ['tecnologia']},
        {'t': 'Trump agrega a Amazon y Microsoft al acuerdo de la Casa Blanca sobre Inteligencia Artificial', 'u': 'https://latinus.us/eu/2026/12/17/ia',
         'm': 'Latinus', 'f': f, 's': ['tecnologia']},
        {'t': 'Rusia y China firman un acuerdo militar en la frontera', 'u': 'https://www.elfinanciero.com.mx/mundo/1', 'm': 'El Financiero',
         'f': f, 's': ['geopolitica']},
        {'t': 'El peso cierra con ganancia frente al dólar por la inflación en EU', 'u': 'https://www.elfinanciero.com.mx/mercados/2',
         'm': 'El Financiero', 'f': f, 's': ['economia']},
    ]
    c = G.candidatos_seccion({'notas': notas}, ahora_iso=f)
    assert [x['titulo'][:16] for x in c['politica_mx_critica']] == ['Denuncian nepoti']
    assert c['politica_mx'][-1]['titulo'].startswith('Sheinbaum inaugura')  # agenda de la presidenta: al final
    geo = [x['medio'] for x in c['geopolitica']]
    assert geo == ['Latinus'] and c['geopolitica'][0]['titulo'].startswith('Ataque con drones')  # IA de Amazon: no es geopolítica
    assert [x['medio'] for x in c['economia']] == ['El Financiero']  # sí en economía, no en Geopolítica
    elegidas = G.elegir_sin_ia(c)
    assert elegidas[0]['seccion'] == 'politica_mx_critica'
    # Miniatura: la primera nota que no sea agenda de la presidenta sin señalamiento.
    g = {'fecha': '2026-12-17', 'escenas': [{'tipo': 'nota', 'encabezado': 'Política en México', 'seccion': 'politica_mx',
                                            'titulo_original': 'Sheinbaum inaugura hospital en Tlaxcala', 'medio': 'a.mx'},
                                           {'tipo': 'nota', 'encabezado': 'Geopolítica', 'seccion': 'geopolitica',
                                            'titulo_original': 'Ataque con drones contra Kiev deja víctimas', 'medio': 'Latinus'}]}
    assert Mi.datos(g)['titular'].startswith('Ataque con drones')
    assert G.en_espanol('Investigaciones sobre gobernador de NL tienen sustento legal y técnico: ASF')
    assert not G.en_espanol('Trump says new tariffs on China')
