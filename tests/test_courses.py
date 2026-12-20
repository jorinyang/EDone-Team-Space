"""Exercise the installed course server with a fresh temporary data dir and a random key."""
from conftest import *
from server import courses,auth,app
import httpx,subprocess,time,secrets,socket,json,re

@pytest.fixture
def yscot(tmp_path,monkeypatch):
    yield from launch_course(tmp_path,monkeypatch)

def launch_course(tmp_path,monkeypatch,compute_port=None):
    src=Path(os.environ.get('EDONE_COURSE_TEST_DIR','/opt/edone/vendor/yscot/templates'))
    node=shutil.which('node')
    if not node or not (src/'server.mjs').exists():pytest.skip('installed ECS course overlay is required')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    monkeypatch.setenv("EDONE_YSCOT_SECRET",secrets.token_hex(36))
    address='http://127.0.0.1:'+str(port)
    monkeypatch.setattr(courses,'UPSTREAM',address+'/mcp')
    env=dict(PATH=os.getenv('PATH',''),REQUIRE_AUTH='1',PORT=str(port),HOME=str(tmp_path),
             PUBLIC_URL='https://courses.team.example.test',EDONE_YSCOT_SECRET=os.environ['EDONE_YSCOT_SECRET'],EDONE_COURSE_DATA=str(tmp_path/'courses'))
    if compute_port:
        env.update(EDONE_COMPUTE_PORT=str(compute_port),EDONE_COMPUTE_COURSES='1')
    if os.name=='nt':env.update(SYSTEMROOT=os.environ['SYSTEMROOT'],TEMP=str(tmp_path),TMP=str(tmp_path))
    with subprocess.Popen([node,'server.mjs'],env=env,cwd=src,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE) as proc:
        try:
            with httpx.Client(base_url=address,timeout=3,trust_env=False,headers={'Host':'courses.team.example.test'}) as http:
                for _ in range(60):
                    if proc.poll() is not None:pytest.fail('node did not start: '+proc.stderr.read().decode()[:240])
                    try:
                        if http.get('/').status_code==401:break
                    except httpx.ConnectError:pass
                    time.sleep(.09)
                else:pytest.fail('course server not ready')
                yield http
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(4)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
def who(c):return {'X-EDone-Teacher':courses.identity(c),'Origin':'https://courses.team.example.test'}
def test_course_sso_and_mcp(yscot,users):
    admin,teacher,other=users
    assert yscot.get('/home').status_code==401
    assert yscot.get('/',headers=who(teacher)).headers['location']=='/home'
    home=yscot.get('/home',headers=who(teacher))
    assert home.status_code==200 and 'EDone Team Space' in home.text
    assert yscot.get('/api/me',headers=who(teacher)).json()['teacher']['id']==teacher.uid
    assert yscot.get('/api/me/mcp-token',headers=who(teacher)).status_code==403
    assert yscot.get('/api/rooms',headers=who(teacher)).json()['rooms']==[]
    assert yscot.post('/mcp',headers=who(teacher),json={}).status_code==401
    assert yscot.post('/api/rooms/create',headers={**who(teacher),'Origin':'https://unrelated.invalid'},json={'title':'测试'}).status_code==403
    assert yscot.post('/api/admin/model',headers=who(teacher),json={}).status_code==403
    published={t['name'] for t in courses.request(teacher,'tools/list',{})['tools']}
    assert published=={n[7:] for n in C.TOOLS if n.startswith('course.')} and len(published)==21
    rec=call(teacher,'course.room.create',title="临时演练",project='演练案例',date='2026-11-20')
    room=rec["code"]
    assert re.fullmatch('[A-Z0-9]{4}',room)
    assert room in [v['code'] for v in call(teacher,'course.room.list')['items']]
    assert call(other,'course.room.list')['items']==[]
    assert room in [v['code'] for v in call(admin,'course.room.list')['items']]
    assert yscot.get('/room?code='+room,headers=who(teacher)).status_code==200
    assert yscot.get('/room?code='+room,headers=who(other)).status_code==403
    with pytest.raises(C.Problem):call(other,'course.room.state',room=room)
    assert isinstance(call(teacher,'course.room.state',room=room),dict)
    assert isinstance(call(teacher,'course.poll.start',room=room,question="练习是否已完成",options=['是','否']),dict)
    assert isinstance(call(teacher,'course.poll.stop',room=room),dict)
    assert yscot.get('/api/admin/state?room='+room,headers=who(teacher)).status_code==200
    assert yscot.get('/api/admin/state?room='+room,headers=who(other)).status_code==403
    assert yscot.post('/api/rooms/update',headers=who(other),json={'code':room,'title':'无权'}).status_code==403
    assert yscot.get('/ops?room='+room,headers=who(teacher)).status_code==200
    assert yscot.get('/join?room='+room,headers=who(other)).status_code==200
    assert yscot.get('/screen?room='+room,headers=who(teacher)).status_code==200
    assert yscot.post('/api/rooms/create',headers=who(teacher),json={'title':'教学测试'}).status_code==200
    assert len(call(teacher,'course.room.list')['items'])==2
    with pytest.raises(C.Problem):call(teacher,'course.room.state',room='bad-id')

def test_homework_download(yscot,users):
    from fastapi.testclient import TestClient
    from server import access
    import zipfile,io
    _,teacher,student=users
    room=call(teacher,'course.room.create',title="练习文件")["code"]
    assert yscot.post('/api/admin/hw',params={'room':room},headers=who(teacher),json={'open':True}).status_code==200
    res=yscot.post('/api/upload',params=dict(room=room,name='试课学员',tail='1234',task='T1',filename='notes.txt'),headers=who(student),content=b'sample document notes')
    assert res.status_code==200, res.text
    token=access.issue(teacher,'课堂文件',['course.homework.download'],1)
    alt=access.issue(student,'课堂文件',['course.homework.download'],1)
    def headers(t):return {'Authorization':'Bearer '+t['token']}
    with TestClient(app.app,base_url='https://api.team.example.test',follow_redirects=False) as http:
        data=http.post('/api/tools/course.homework.download',headers=headers(token),json={'room':room,'task':'T1'})
        assert data.status_code==200,data.text
        url=data.json()['url']
        assert url.startswith('https://api.team.example.test/files/homework/hw_') and '?' not in url
        assert http.get(url).status_code==401
        assert http.get(url,headers=headers(alt)).status_code==404
        r=http.get(url,headers=headers(token))
        assert r.status_code==200
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            assert b'sample document notes' in [z.read(n) for n in z.namelist()]
        access.revoke_token(teacher,token['id'])
        assert http.get(url,headers=headers(token)).status_code==401
        assert not C.scalar(teacher.db,"SELECT 1 FROM audit WHERE target LIKE '%试课学员%'")

def test_native_course_grants(yscot,users):
    _,teacher,_=users
    teacher.db.execute("INSERT INTO grants VALUES(?,?,0)",(teacher.uid,'course.room.create'))
    assert yscot.post('/api/rooms/create',headers=who(teacher),json={'title':'未授权课程'}).status_code==403
    with pytest.raises(C.Problem):call(teacher,'course.room.create',title="未授权课")
    assert not call(teacher,'course.room.list')['items']
    assert yscot.get('/edone.css',headers=who(teacher)).status_code==200
    assert yscot.get('/edone.svg',headers=who(teacher)).status_code==200
    assert yscot.get('/assets/china-cities.json',headers=who(teacher)).json()


def test_archive_when_stopped_and_export(yscot,users):
    import csv,io
    _,teacher,student=users
    room=call(teacher,'course.room.create',title="课堂报告演练")["code"]
    def get(path,ctx=teacher):
        return yscot.get(path,params={'room':room},headers=who(ctx))
    def post(path,ctx=teacher,**args):
        r=yscot.post(path,params={'room':room},headers=who(ctx),json=args)
        assert r.status_code==200,r.text
    assert "课堂报告" in get('/room').text
    assert get('/report',student).status_code==403
    assert get('/report').status_code==200
    post('/api/admin/poll',question='下次议程',options=['交流','演练'])
    post('/api/join',student,name='=A1,同学',tail='1234')
    post('/api/admin/poll',action='stop')
    post('/api/admin/poll',action='stop')
    def hist():
        return get('/api/admin/history').json()['polls']
    assert len(hist())==1 and hist()[0]['question']=='下次议程'
    call(teacher,'course.poll.start',room=room,question='演练完成了吗',options=['是','否'])
    call(teacher,'course.poll.stop',room=room)
    assert len(hist())==2
    assert get('/api/report.csv',student).status_code==403
    export=get('/api/report.csv')
    assert export.status_code==200 and 'attachment;' in export.headers['content-disposition']
    rows=list(csv.reader(io.StringIO(export.content.decode('utf-8-sig'))))
    assert len(rows[1])==len(rows[0])==6 and rows[1][0]=="'=A1,同学"


def test_course_materials_seats_and_grader(yscot,users):
    import base64
    admin,teacher,student=users
    room=call(teacher,'course.room.create',title='练习资料')["code"]
    other=call(teacher,'course.room.create',title='另一个场次')["code"]
    seat=dict(name='演练学生',tail='0007')
    def send(path,**data):
        r=yscot.post(path,params={'room':room},headers=who(teacher),json=data)
        assert r.status_code==200,r.text[:100]
        return r.json()
    def mystate():
        return yscot.get('/api/state',params={'room':room,**seat},headers=who(student)).json()
    def file(path,c=student):
        return yscot.get(path,headers=who(c))
    def hw(c=student):
        return yscot.post('/api/upload',params=dict(room=room,**seat,task='T1',filename='task.md',batch='exercise'),headers=who(c),content=b'student task')
    payload=b'<h1>Example</h1>'
    uploaded=send('/api/room/upload',filename='example.html',data=base64.b64encode(payload).decode(),material=True)
    contrast=send('/api/room/upload',filename='withheld.txt',data='eA==')
    preview=uploaded['url']
    download=preview+'&download=1'
    assert 'allow-same-origin' not in file(preview,teacher).headers['content-security-policy']
    assert 'sandbox' in file(preview,teacher).headers['content-security-policy']
    assert file(preview).status_code==403
    assert file(download).status_code==403
    assert hw().status_code==403
    send('/api/admin/material-release',stored=[uploaded['stored']],released=True)
    assert file(download).status_code==403
    assert yscot.post('/api/join',params={'room':room},headers=who(student),json=seat).status_code==200
    assert yscot.post('/api/join',params={'room':room},headers=who(teacher),json=seat).status_code==403
    assert yscot.post('/api/join',params={'room':room},headers=who(student),json={**seat,'tail':'0008'}).status_code==403
    materials=mystate()['materials']
    assert len(materials)==1 and materials[0]['name']=='example.html'
    dl=file(materials[0]['url'])
    assert dl.status_code==200 and dl.content==payload
    assert dl.headers['content-disposition'].startswith('attachment')
    assert file(preview).status_code==403
    assert file(contrast['url']+'&download=1').status_code==403
    assert file(download.replace(room,other)).status_code==403
    send('/api/admin/material',open=False)
    assert not mystate()['materials'] and file(download).status_code==403
    send('/api/admin/material',open=True)
    assert file(download).status_code==200
    send('/api/admin/material-release',stored=[uploaded['stored']],released=False)
    assert file(download).status_code==403
    send('/api/admin/hw',open=True)
    assert hw().status_code==200 and hw(teacher).status_code==403
    assert mystate()['submissions'][0]['files']==1
    assert not file('/api/admin/state?room='+other,teacher).json()['submissions']
    submission=file('/api/admin/state?room='+room,teacher).json()['submissions'][0]
    assert 'edoneLearners' not in str(submission)
    details='/api/file?room='+room+'&key='+submission['studentKey']+'&task=T1&i=0'
    assert file(details,teacher).content==b'student task'
    assert file(details,student).status_code==403
    send('/api/admin/score',key=submission['key'],score={'total':8})
    assert mystate()['submissions'][0]['total']==8
    assert "edRoomPath('/api/admin/homework/zip')" in file('/grader?room='+room,teacher).text
    assert '/__material_dl/' not in file('/join?room='+room,student).text
    send('/api/admin/hw',open=False)
    assert hw().status_code==403
