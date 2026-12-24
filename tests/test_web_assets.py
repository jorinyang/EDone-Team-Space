"""Route hints and static compression must not change document/API privacy."""
import gzip
import json
from pathlib import Path

import pytest
from starlette.requests import Request

from server import web_assets
from test_access import client


def test_hints_select_one_route_and_never_a_user_supplied_url(tmp_path):
    routes = {'index.html': {'isEntry': True, 'file': 'assets/index-A2345678.js', 'imports': ['icons']},
              'icons': {'file': 'assets/icons-A2345678.js'},
              'support': {'file': 'assets/support-A2345678.js', 'imports': ['icons', 'index.html']},
              'bad': {'file': 'https://example.invalid/test.js', 'imports': ['support', 'bad']}}
    for i, name in enumerate(('Home', 'Consent', 'Admin', 'Loops', 'Gallery', 'Map', 'Compute', 'Ability',
                              'FileMemory', 'Collaboration')):
        routes[str(i)] = {'name': name, 'file': 'assets/' + name + '-ABCdef12.js', 'isDynamicEntry': True,
                          'css': ['assets/' + name + '-abcde_F-.css'], 'imports': ['support', 'bad', 'icons']}
    assert web_assets.hints(tmp_path, 'work', '', {}) == ''
    (tmp_path / 'routes.json').write_text(json.dumps(routes))
    for host, path, tab, module in [
        ('case', '', 'x"><script>', 'Gallery'), ('context', '', '', 'Map'),
        ('work', 'compute/', '', 'Compute'), ('work', '', '', 'Home'),
        ('work', '', 'memory', 'FileMemory'), ('work', '', 'collab', 'Collaboration'),
        ('work', 'compute/', 'memory', 'Compute'), ('work', '', 'other', 'Home'),
        ('mcp', 'oauth/consent', '', 'Consent'), ('mcp', '', '', 'Admin'),
        ('mcp', '', 'loops', 'Loops'), ('ability', '', '', 'Ability'),
    ]:
        html = web_assets.hints(tmp_path, host, path, dict(tab=tab))
        assert html.count('/api/me') == html.count('support-') == 1
        assert html.count('modulepreload') == 2 and 'as="style"' in html
        assert module + '-ABCdef12.js' in html
        assert not any(token in html for token in ('icons-', 'index-', 'https:', '<script>'))
    for host, path in [('api', ''), ('auth', ''), ('static', 'cases/a')]:
        assert not web_assets.hints(tmp_path, host, path, {})


@pytest.mark.parametrize('values,chosen', [
    ('gzip, br', 'br'), ('br;q=0, gzip', 'gzip'), ('br; q=0.5, GZip;q=1.0', 'gzip'),
    ('br; q=0, gzip;q=0', ''), ('', ''), ('zstd', ''), ('br;q=bad, gzip', 'gzip'),
])
def test_precompressed_chunks_respect_client_support_and_ranges(tmp_path, values, chosen):
    p = tmp_path / 'index-abcdef_0.js'
    p.write_bytes(b'export default 1\n')
    for ext in ('.br', '.gz'):
        Path(str(p) + ext).write_bytes(b'fixture')
    headers = [(b'accept-encoding', values.encode())]

    def serve(extra):
        req = Request(dict(type='http', headers=headers + extra))
        return web_assets.serve(p, req, 'assets/' + p.name)

    r = serve([])
    assert r.headers.get('Content-Encoding', '') == chosen
    assert r.headers['vary'] == 'Accept-Encoding'
    assert r.path == Path(str(p) + {'br': '.br', 'gzip': '.gz', '': ''}[chosen])
    assert 'immutable' in r.headers['cache-control']
    assert 'javascript' in r.media_type
    partial = serve([(b'range', b'bytes=0-4')])
    assert partial.path == p and 'Content-Encoding' not in partial.headers


def test_app_only_caches_and_compresses_fingerprinted_assets(users, tmp_path, monkeypatch):
    from server import app as module
    monkeypatch.setattr(module, 'FRONTEND', tmp_path)
    (tmp_path / 'assets').mkdir()
    content = b'body { margin: 0 }'
    p = tmp_path / 'assets' / 'index-abcde-F0.css'
    p.write_bytes(content)
    Path(str(p) + '.gz').write_bytes(gzip.compress(content))
    (p.parent / 'poster.webp').write_bytes(b'example')
    (tmp_path / 'index.html').write_text('<head></head><body></body>')
    web = client('case')
    path = '/assets/' + p.name
    result = web.get(path, headers={'Accept-Encoding': 'gzip, br'})
    assert result.status_code == 200 and result.content == content
    assert result.headers['content-encoding'] == 'gzip'
    assert result.headers['content-type'].startswith('text/css')
    assert 'immutable' in result.headers['cache-control']
    assert web.get(path + '.gz').status_code == 404
    assert 'immutable' not in web.get('/assets/poster.webp').headers['cache-control']
    for url in ('/', '/api/me'):
        assert 'no-store' in web.get(url).headers['cache-control']
