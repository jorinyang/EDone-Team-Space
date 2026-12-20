from conftest import *
from fastapi.testclient import TestClient
from server import app,auth

def test_private_manual_and_video_ranges(users):
    owner,person,_=users
    root=C.ROOT/'guide'
    (root/'media').mkdir(parents=True)
    (root/'index.html').write_text('<html>guide</html>')
    (root/'flows.html').write_text('<script type="module">1+1</script>')
    (root/'media'/'01-work.mp4').write_bytes(b'0123456789')
    token=auth.open_login(owner.db,person.uid,'work.team.example.test','unit',C.now()+360)
    with TestClient(app.app,base_url="https://work.team.example.test",follow_redirects=False) as client:
        assert client.get('/guide/').headers['location'].startswith('/sso/login?')
        movie='/guide/media/01-work.mp4'
        assert client.get(movie).status_code==401
        client.cookies.set(auth.COOKIE,token)
        assert client.get('/guide').headers['location']=='/guide/'
        assert client.get('/api/me').json()['guide']
        assert client.get('/guide/').status_code==200
        assert 'sha256-' in client.get('/guide/flows.html').headers['content-security-policy']
        part=client.get(movie,headers={'Range':'bytes=2-5'})
        assert part.status_code==206 and part.content==b'2345' and part.headers['content-type']=='video/mp4'
        assert 'private' in part.headers['cache-control']
        assert client.get('/guide/other.js').status_code==404
        assert client.get('/guide/%2e%2e%2findex.html').status_code==404
        assert client.get('https://kb.team.example.test/guide/').status_code==404


def test_compute_diagram_is_current_and_requires_work_session(users):
    from handbook import build
    from test_access import browser
    import base64
    import hashlib
    import re

    member=users[1]
    path="/compute/flows"
    with TestClient(app.app,base_url="https://work.team.example.test",follow_redirects=False) as anonymous:
        assert anonymous.get(path).status_code==303
    assert browser(member,"kb").get(path).status_code==404
    with browser(member,"work") as client:
        response=client.get(path)
        assert response.status_code==200 and response.text==build.build()
        assert response.headers["cache-control"]=="private, no-store"
        assert '"id":"compute","group":"算力中心"' in response.text
        assert "Sub2API 私有网关" in response.text and "人民币费用" in response.text
        script,=re.findall(r'<script>(.*?)</script>',response.text,re.S)
        fingerprint=base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        assert "'sha256-"+fingerprint+"'" in response.headers["content-security-policy"]
        for tab in ("mine","keys","team","models"):
            target="/compute?tab="+tab
            result=client.get("/sso/login",params={"next":target})
            assert result.status_code==303
            assert result.headers["location"]=="https://work.team.example.test"+target
