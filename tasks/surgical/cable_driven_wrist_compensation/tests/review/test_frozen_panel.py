"""Guard the private ND-8W panel, admission record and registered generator."""
import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[2]
TESTS = TASK / 'tests'
PIN = "c3d12183b54bf8336be08dcea4e1db5e231f1c9b37c408766bfa82373f26f773"


def sha(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def test_frozen_panel():
    root = TESTS / 'hidden'
    path = root / 'panel.json'
    assert sha(path) == PIN
    panel = json.loads(path.read_text())
    assert panel['schema'] == 1 and panel['source']['phase'] == 'official'
    assert panel['source'] == panel['pool']['source'] and panel['source']['rehearsal']
    assert panel['source']['rule'] == sha(TESTS/'review/panel_rule.md')
    for name, digest in panel['source']['files'].items():
        assert sha(TESTS/name) == digest, name
    assert len(set(panel['pool']['seeds'])) == 8
    assert set(panel['pool']['seeds']).isdisjoint({4101,4102,4103,*range(8001,8201)})
    rows = panel['build']['records']
    assert [r['index'] for r in rows] == list(range(8))
    for key in ('sha256','geometry','motors'):
        assert len({r[key] for r in rows}) == 8
    assert set().union(*(r['kinds'] for r in rows)) == {'reach','hold','tremor','grasp','arc'}
    assert {p.name for p in (root/'bundles').iterdir()} == {f'{i}.zip' for i in range(8)}
    for i, row in enumerate(rows):
        assert sha(root/'bundles'/f'{i}.zip') == row['sha256']
    assert len(panel['results']['rows']) == 8
    assert all(len(x['episode_mse']) == 6 for x in panel['results']['rows'])
    assert panel['review']['all_checks_passed'] is True
    source = (TESTS/'verify.py').read_text()
    assert f'PANEL_SHA256 = "{PIN}"' in source
    assert 'seed_rng' not in source and 'make_case(' not in source

    for path in [TASK/'environment/Dockerfile', TESTS/'verify.py']:
        numeric = path.read_text().replace('"', '').replace(': ', '=')
        assert 'OPENBLAS_L2_SIZE=256' in numeric
        assert 'OPENBLAS_CORETYPE=Haswell' in numeric
