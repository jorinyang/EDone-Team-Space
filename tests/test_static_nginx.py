"""Only a loopback-only, scratch nginx instance. Never touches a live web root."""
import shutil,socket,sys,subprocess,time,urllib.request,urllib.error
from pathlib import Path
import pytest
from deployment import static_site

@pytest.mark.skipif(sys.platform!='linux' or not Path('/usr/sbin/nginx').exists(),reason="ECS nginx check")
def test_active_nginx_rules_with_no_live_publish(tmp_path):
    import os
    if os.geteuid()==0:pytest.skip("run this as the unprivileged build user")
    cfg=Path(__file__).resolve().parents[1]/'deployment/edone.nginx'
    s=cfg.read_text(encoding='utf8')
    maps=s[:s.index('log_format')]
    rules=s[s.index('    location ~ /[.]'):].split("    location ^~ /__")[0].replace('/srv/edone/public',str(tmp_path/'public'))
    (tmp_path/'public/sites').mkdir(parents=True)
    raw=tmp_path/'page.html'
    raw.write_text("plain")
    static_site.deploy(tmp_path,'ordinary',raw)
    raw.write_text("app")
    original=static_site.deploy(tmp_path,'preview',raw,True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    conf=tmp_path/'test.conf'
    conf.write_text('''
worker_processes 1;
error_log stderr error;
pid test.pid;
events {}
http {
    include /etc/nginx/mime.types;
    access_log off;
    client_body_temp_path body;
    fastcgi_temp_path fastcgi;
    proxy_temp_path proxy;
    scgi_temp_path scgi;
    uwsgi_temp_path uwsgi;
''' + maps + 'server {listen 127.0.0.1:'+str(port)+';\n'+rules+'\n}\n}\n')
    proc=subprocess.Popen(['/usr/sbin/nginx','-p',str(tmp_path)+'/', '-c',str(conf),'-e','stderr','-g','daemon off;'],cwd=tmp_path,stderr=subprocess.PIPE)
    try:
        client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def get(path):
            try:
                with client.open(f'http://127.0.0.1:{port}'+path,timeout=4) as f:
                    return f.status,f.read().decode(),f.headers.get_content_type()
            except urllib.error.HTTPError as e:return e.code,'',''
        for _ in range(50):
            if proc.poll() is not None:pytest.fail(proc.stderr.read().decode()[:500])
            try:
                result=get('/sites/ordinary/')
                break
            except urllib.error.URLError:time.sleep(.05)
        assert result==(200,"plain","text/html")
        assert get('/sites/ordinary/path')[0]==404
        assert get('/sites/preview/a/b')==(200,"app","text/html")
        assert get('/sites/preview/main-unknown.js')[0]==404
        assert get('/sites/unpublished/view')[0]==404
        assert get('/sites/preview/.env')[0]==404
        raw.write_text('new')
        static_site.deploy(tmp_path,'preview',raw,True)
        assert get('/sites/preview/path')[1]=='new'
        static_site.deploy(tmp_path,'preview',rollback=original['release'])
        assert get('/sites/preview/path')[1]=='app'
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:proc.wait(6)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait()
        proc.stderr.close()
