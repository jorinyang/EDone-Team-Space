"""Exercise MCP discovery and handoff end to end without contacting a remote service."""
from .workspace import workspace,PROCESS

def main():
    with workspace() as (C,author,reader):
        from server import access
        from server.app import app
        from fastapi.testclient import TestClient
        from bridge.edone_bridge import Client,sync,literal_file

        class Loopback(Client):
            def __init__(self,actor):
                super().__init__()
                self.http=TestClient(app,base_url='https://mcp.team.example.test',follow_redirects=False)
                self.http.headers.update({'Authorization':'Bearer '+access.issue(actor,'offline-demo',None,1)['token']})
            def post(self,msg):
                response=self.http.post('/mcp',json=msg)
                if response.status_code==202:return None
                response.raise_for_status()
                return response.json()

        source=Loopback(author);target=Loopback(reader)
        print('01 · Discover',len(target.catalog(group='context')),'context tools without loading their schemas.')
        print('02 · Describe',target.describe('context.inbox')['name'])
        handoff=source.call('session.register',title='交付偏差',agent='writer',device='one',process=PROCESS)
        assert not target.call('session.list',scope='team')['items']
        source.call('session.publish',id=handoff['id'],version=1,confirm_team=True)
        own=target.call('session.register',title='项目核验',agent='reviewer',device='two',mode='handoff',body='验收交付物')
        link=target.call('context.attach',source=handoff['id'],target=own['id'],version=1)
        assert target.call('context.pull',id=link['id'])['state']=='needs_window'
        print('03 · Published v1. No text returned until the host supplies window telemetry.')
        meter=dict(window_tokens=32768,used_tokens=12000)
        got=sync(target,own['id'],window=meter)
        assert PROCESS['events'][1]['text'] in literal_file(got['file'])
        print('04 · Verified correction and digest,',got['window']['bytes_after'],'bytes delivered.')
        source.call('session.unpublish',id=handoff['id'])
        updated=sync(target,own['id'],window=meter)
        assert updated['detached']==[link['id']] and PROCESS['events'][1]['text'] not in literal_file(got['file'])
        print('05 · Withdrawn. The next projection contains no stale source text.')
        source.http.close();target.http.close()
        print('OK · Two accounts, one temporary workspace, no external services.')
if __name__=='__main__':main()
