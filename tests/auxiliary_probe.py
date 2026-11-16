"""Synthetic auxiliary qualification executed in the selected memory container."""
import asyncio
import json
import sys
import types
import time
from pathlib import Path
from urllib.request import Request, urlopen
from pi_os_admin.config import load
from pi_os_admin.store import Store
from pi_os_admin import graph


def run(data):
    project=data['project']
    if not project.startswith('eval-aux-'):raise ValueError('Qualification namespace required')
    cfg=load();store=Store('/data/memory.sqlite3')
    def request(operation,body):
        req=Request('http://127.0.0.1:7431/v1/'+operation,data=json.dumps(body).encode(),
                    headers={'Authorization':'Bearer '+cfg['memory']['token'],'Content-Type':'application/json'})
        with urlopen(req,timeout=70) as response:return json.load(response)
    if data.get('model'):cfg['model']['id']=data['model']
    action=data['action']
    if action=='seed':
        body={'project':project,'goal':'auxiliary qualification', 'result':data['result'],
                             'status':'observed','environment':'operator synthetic fixture',
                             **({'supersedes':data['supersedes']} if data.get('supersedes') else {})}
        return request('record',body) if data.get('deployed') else store.record(body,['letta'])
    if action=='status':return {'indexing':store.projection_status(project)}
    if action=='graph_project':
        record=store.get(data['id'])
        if record['project']!=project:raise ValueError('Wrong project')
        started=time.monotonic()
        result=asyncio.run(graph.project(cfg,record,data.get('operation','add')))
        return {'receipt':result,'seconds':round(time.monotonic()-started,3)}
    if action=='recall':
        if data.get('deployed'):
            return {'facts':request('recall',{'project':project,'query':data['query'],'limit':10})['graph']}
        started=time.monotonic();facts=asyncio.run(graph.recall(cfg,project,data['query'],10))
        facts=[f for f in facts if f['experience_ids'] and all(store.get(i)['active'] and store.get(i)['project']==project for i in f['experience_ids'])]
        return {'facts':facts,'seconds':round(time.monotonic()-started,3)}
    if action=='synthesize':
        if data.get('deployed'):
            result=request('recall',{'project':project,'query':'','include_graph':False,'include_letta':True})
            if result['warnings']:raise ValueError('Deployed synthesis degraded')
            return result['letta_evidence']
        module=types.ModuleType('pi_os_admin.synthesis');module.__package__='pi_os_admin'
        exec(compile(data['candidate_source'],'candidate-synthesis.py','exec'),module.__dict__)
        return module.synthesize(cfg,project,data['query'],store.recall(project,''),timeout=30)
    if action=='forget':
        return request('forget',{'project':project,'id':data['id']}) if data.get('deployed') else store.forget(project,data['id'],['letta'])
    raise ValueError('Unknown probe')


if __name__=='__main__':
    try:print(json.dumps(run(json.load(sys.stdin))))
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}));sys.exit(1)
