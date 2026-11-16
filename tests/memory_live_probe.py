"""Allowlisted operations for the isolated Milestone 2 live qualification."""
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from agent_runtime.turns import lock, pi_command, terminate
from pi_os_admin.config import project_name
from pi_os_admin.store import Store


def rpc(route, payload):
    config=json.loads(Path('/data/config.json').read_text())
    req=Request('http://127.0.0.1:7431/v1/'+route,data=json.dumps(payload).encode(),
                headers={'Authorization':'Bearer '+config['memory']['token'],'Content-Type':'application/json'})
    with urlopen(req,timeout=75) as response:return json.load(response)


def compact(session):
    project_name(session)
    if not session.startswith('eval-m2-'):raise ValueError('Only qualification sessions may be compacted')
    root=Path('/data')
    files=list((root/'sessions').glob('*'+session+'*.jsonl'))
    if len(files)!=1:raise ValueError('Expected one qualification session file')
    def entries():return [json.loads(x) for x in files[0].read_text().splitlines() if x]
    before=sum(x.get('type')=='compaction' for x in entries())
    with lock(root/'turn.lock'), tempfile.TemporaryDirectory(prefix='memory-compact-') as temporary:
        scratch=Path(temporary)
        for name in ('models.json','SYSTEM.md'):(scratch/name).write_bytes((root/'pi'/name).read_bytes())
        settings=json.loads((root/'pi/settings.json').read_text())
        settings['compaction']={**settings['compaction'],'keepRecentTokens':128}
        (scratch/'settings.json').write_text(json.dumps(settings))
        (scratch/'mcp.json').write_text('{"mcpServers":{}}')
        cfg=json.loads((root/'config.json').read_text())
        env=dict(os.environ,PI_CODING_AGENT_DIR=temporary,PI_OS_MODEL_KEY=cfg['model']['api_key'])
        # pi_command uses the ordinary saved system prompt; only this child uses
        # the temporary compaction settings. Persistent settings are not edited.
        args=pi_command()+['--mode','rpc','--session-dir',str(root/'sessions'),'--session-id',session]
        with (scratch/'stderr.log').open('w') as stderr:
            child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,
                                   env=env,cwd='/workspace',bufsize=0,start_new_session=True)
            try:
                child.stdin.write((json.dumps({'id':'qualification-compaction','type':'compact'})+'\n').encode());child.stdin.flush()
                deadline=time.monotonic()+120;result=None;pending=b''
                while time.monotonic()<deadline:
                    if not select.select([child.stdout],[],[],1)[0]:continue
                    chunk=os.read(child.stdout.fileno(),65536)
                    if not chunk:break
                    pending+=chunk
                    if len(pending)>2000000:raise ValueError('Compaction response exceeds limit')
                    while b'\n' in pending:
                        line,pending=pending.split(b'\n',1)
                        if not line:continue
                        item=json.loads(line)
                        if item.get('type')=='response' and item.get('id')=='qualification-compaction':
                            result=item;break
                    if result:break
                if not result or result.get('success') is not True:
                    raise RuntimeError('Compaction did not return a successful receipt')
            finally:
                terminate(child);child.stdin.close();child.stdout.close()
    after=entries();summaries=[x for x in after if x.get('type')=='compaction']
    if len(summaries)<=before:raise RuntimeError('No compaction entry was persisted')
    summary=summaries[-1]['summary']
    return {'compactions_before':before,'compactions_after':len(summaries),
            'summary_sha256':hashlib.sha256(summary.encode()).hexdigest(),'summary_chars':len(summary),
            'scope_metadata_retained':any(x.get('type')=='custom' and x.get('customType')=='memory-scope' for x in after)}


def perform(data):
    if data['action']=='compact':return compact(data['session'])
    project=project_name(data['project'])
    if not project.startswith('eval-m2-'):raise ValueError('Only qualification namespaces may be used')
    store=Store('/data/memory.sqlite3')
    if data['action']=='scope_rejection':
        other=project+'-other';before=store.revision(other)
        try:
            rpc('record',{'project':other,'scope_project':project,'goal':'synthetic scope rejection',
                          'result':'This must never be saved'})
            status=200
        except HTTPError as error:status=error.code;error.close()
        return {'http_status':status,'other_project_unchanged':store.revision(other)==before,
                'other_project_empty':not store.recall(other,'')}
    if data['action']=='seed_projected':
        return rpc('record',{'project':project,'goal':data['tag'],'result':data['result'],
                            'environment':'operator qualification fixture','status':'observed'})
    if data['action']=='projection_status':return {'indexing':store.projection_status(project)}
    if data['action']=='auxiliary':
        result=rpc('recall',{'project':project,'query':data['tag'],'include_graph':True,'include_letta':True})
        return result
    raise ValueError('Unsupported operation')


if __name__=='__main__':
    import sys
    try:print(json.dumps(perform(json.load(sys.stdin))))
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}));sys.exit(1)
