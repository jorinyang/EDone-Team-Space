"""Hints and representations for fingerprinted workspace assets only."""
from functools import lru_cache
import json
import re

from fastapi.responses import FileResponse

_CHUNK = re.compile(r'assets/[\w.-]+-[\w-]{8}\.(js|css|webp|woff2)', re.ASCII)
_MODULES = dict(work='Home', project='Projects', kb='Library', case='Gallery', context='Map',
                ability='Ability', mcp='Admin')


def encodings(header):
    # Use explicit opt-ins; intermediaries and older WebViews may omit br.
    weights = {}
    for part in header.lower().split(','):
        coding, _, q = part.strip().partition(';')
        coding = coding.strip()
        if coding not in ('br', 'gzip'):
            continue
        try:
            quality = 1 if not q else float(q.replace(' ', '').removeprefix('q='))
        except ValueError:
            continue
        if 0 < quality <= 1:
            weights[coding] = quality
    return sorted(weights, key=lambda k: (weights[k], k == 'br'), reverse=True)


def serve(file, request, path):
    chunk = _CHUNK.fullmatch(path)
    ttl = '31536000, immutable' if chunk else '86400' if path.startswith('assets/') else '300'
    headers = {'Cache-Control': 'public, max-age=' + ttl}
    if chunk and chunk[1] in ('js', 'css'):
        headers['Vary'] = 'Accept-Encoding'
        if 'range' not in request.headers:
            for coding in encodings(request.headers.get('accept-encoding', '')):
                packed = file.with_name(file.name + ('.br' if coding == 'br' else '.gz'))
                if packed.is_file() and not packed.is_symlink():
                    headers['Content-Encoding'] = coding
                    return FileResponse(packed, media_type='text/javascript' if chunk[1] == 'js' else 'text/css',
                                        headers=headers)
    return FileResponse(file, headers=headers)


@lru_cache(maxsize=2)
def _manifest(path, stamp):
    return json.loads(path.read_bytes())


def hints(front, name, path, query):
    """Parallelize the exact route the client will use, never speculative API calls."""
    module = _MODULES.get(name)
    if name == 'work' and path.rstrip('/') == 'compute':
        module = 'Compute'
    elif name == 'work':
        module = {'memory': 'FileMemory', 'collab': 'Collaboration'}.get(query.get('tab'), module)
    if name == 'mcp' and path == 'oauth/consent':
        module = 'Consent'
    elif name == 'mcp' and query.get('tab') == 'loops':
        module = 'Loops'
    if not module:
        return ''
    # The browser can reuse this one same-origin fetch for the session check.
    hints = ['<link rel="preload" href="/api/me" as="fetch" crossorigin>']
    manifest = front / 'routes.json'
    try:
        chunks = _manifest(manifest, manifest.stat().st_mtime_ns)
    except (OSError, ValueError):
        return ''
    seen = set(chunks.get('index.html', {}).get('imports', []))

    def add(key):
        if key in seen:
            return
        seen.add(key)
        part = chunks.get(key, {})
        if part.get('isEntry'):
            return  # the main HTML already references the entry and its imports
        for asset in [part.get('file', ''), *part.get('css', [])]:
            if not _CHUNK.fullmatch(asset):
                continue
            if asset.endswith('.js'):
                hints.append('<link rel="modulepreload" crossorigin href="/' + asset + '">')
            elif asset.endswith('.css'):
                hints.append('<link rel="preload" as="style" crossorigin href="/' + asset + '">')
        for child in part.get('imports', []):
            add(child)

    # Rollup sometimes promotes a shared route to a named chunk (e.g. Map).
    for key, part in chunks.items():
        if part.get('name') == module and part.get('isDynamicEntry'):
            add(key)
            break
    return ''.join(hints)
