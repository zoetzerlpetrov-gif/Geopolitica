"""La nota solicitada debe llegar a voz, pantalla y fuentes, sin IA ni datos de prueba en producción."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/noticiero_video'))
from prioridades import con_prioridades, CONFIG
from video_historial import clave_titular
from guion import guion

NOTA = json.loads(CONFIG.read_text())['notas'][0]


def test_incendio_incluido_aunque_la_ia_no_elija_ninguna_nota():
    elegidas = con_prioridades([], '2026-11-23')
    g = guion('2026-11-23', elegidas)
    escena = next(e for e in g['escenas'] if e.get('url') == NOTA['url'])
    assert 'Guadalajara' in escena['texto'] and 'Guadalajara' in escena['voz']
    assert '22 de noviembre' in escena['voz'] and 'normalidad' in escena['voz']
    assert 'no hubo personas lesionadas' in escena['texto']
    assert NOTA['url'] in g['descripcion'] and NOTA['url'] in g['usadas']


def test_no_se_filtra_a_ediciones_pasadas_ni_caducadas():
    assert con_prioridades([], '2026-11-21') == []
    assert con_prioridades([], '2026-11-24') == []


def test_no_repite_enlace_ni_el_mismo_evento_narrado_por_otro_medio():
    assert con_prioridades([], '2026-11-23', usadas={NOTA['url']}) == []
    assert con_prioridades([], '2026-11-23', titulares_usados={clave_titular('Humo por incendio en el aeropuerto de Guadalajara')}) == []


def test_sustituye_duplicados_sin_borrar_las_demas_noticias():
    otra = {'titulo': 'México anuncia un programa de salud', 'url': 'https://example.org/salud', 'seccion': 'salud'}
    duplicada = {'titulo': 'Evacúan el aeropuerto de Guadalajara por incendio', 'url': 'https://example.org/gdl', 'seccion': 'clima'}
    r = con_prioridades([otra, duplicada], '2026-11-23')
    assert len(r) == 2 and otra in r and duplicada not in r
    assert len(con_prioridades(r, '2026-11-23')) == 2


def test_enjambre_y_malinalco_entran_juntas_el_9_de_diciembre():
    """Las tres notas del Edomex no se anulan entre sí ni las descarta el titular del 5-dic."""
    viejo = {clave_titular('Detienen a 28 servidores públicos por Operación Enjambre en Edomex')}
    ids = [n['id'] for n in con_prioridades([], '2026-12-09', titulares_usados=viejo)]
    # La de los alcaldes era de La Jornada, que el video solo acepta en Cultura: se omite (y así salió el 9-dic).
    assert ids[:2] == ['valle-de-bravo-2026-12-07', 'malinalco-2026-12-07']
    assert con_prioridades([], '2026-12-10') == []


def test_notas_prioritarias_con_medio_permitido_en_el_video():
    """Desde el 10-dic-2026, toda nota prioritaria usa un medio que el video acepta en su sección (La Jornada: solo Cultura)."""
    from guion import fuente_video_permitida
    notas = json.loads(CONFIG.read_text(encoding='utf-8'))['notas']
    malas = [n['id'] for n in notas if n['hasta'] >= '2026-12-10' and not fuente_video_permitida(n.get('medio'), n['url'], n['seccion'])]
    assert malas == []
    nota = {**notas[-1], 'id': 'x', 'desde': '2027-01-01', 'hasta': '2027-01-01', 'medio': 'La Jornada',
            'url': 'https://www.jornada.com.mx/noticia/x', 'titulo': 'Prueba de medio no permitido', 'grupos_evento': []}
    assert con_prioridades([], '2027-01-01', config={'notas': [nota]}) == []
