"""Run inside the agent container after tests/compose.smoke.yaml is healthy."""
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def call(url, body, token):
    request=Request(url,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
    with urlopen(request,timeout=180) as response: return json.load(response)


agent=lambda body:call('http://agent:8787/v1/chat',body,os.environ['AGENT_API_TOKEN'])
memory=lambda operation,body:call('http://memory:7431/v1/'+operation,body,os.environ['MEMORY_TOKEN'])
dream=lambda body:call('http://dreamer:7432/v1/control',body,os.environ['MEMORY_TOKEN'])
try:
    call('http://agent:8787/v1/chat',{'message':'test'},'wrong')
    raise AssertionError('Missing API authentication')
except HTTPError as error: assert error.code==401
answer=agent({'message':'I prefer concise answers. SMOKE_RECORD','session_id':'integration'})
assert answer['answer'],answer
memories=memory('recall',{'project':'default','query':'Synthetic'})
assert memories['journal'],memories
print('PASS: authenticated Pi turn, real memory tool, durable journal')
deadline=time.time()+45
while time.time()<deadline:
    status=memory('recall',{'project':'default','query':'Synthetic'})['indexing']
    if 'verified' in json.dumps(status).lower() or 'done' in json.dumps(status).lower(): break
    time.sleep(1)
else: raise AssertionError('Letta native projection did not finish: '+json.dumps(status))
print('PASS: native Letta projection and receipt')
dream({'action':'configure','settings':{'schedule':'15 2 * * 1-5','timezone':'America/Los_Angeles','prune_enabled':False}})
run=dream({'action':'run'})
deadline=time.time()+90
while time.time()<deadline:
    state=dream({'action':'status'})
    receipt=next(r for r in state['runs'] if r['id']==run['run_id'])
    if receipt['status']!='running': break
    time.sleep(1)
assert receipt['status']=='completed',receipt
profile=dream({'action':'profile'})
assert any(p['text']=='I prefer concise answers.' for p in profile['items']),profile
assert receipt['memories'],receipt
answer=agent({'message':'PREFERENCE_CHECK','session_id':'integration'})
assert answer['answer']=='PREFERENCE_APPLIED',answer
print('PASS: separate Pi dreaming run, evidence-linked experience, profile applied to next turn')
tasks=lambda body:call('http://dreamer:7432/v1/tasks',body,os.environ['MEMORY_TOKEN'])
agent({'message':'SMOKE_SCHEDULE','session_id':'scheduler-integration'})
job=next(j for j in tasks({'action':'list'})['jobs'] if j['name']=='Synthetic scheduled task')
run=tasks({'action':'run','id':job['id']})
deadline=time.time()+90
while time.time()<deadline:
    receipt=tasks({'action':'result','run_id':run['run_id']})
    if receipt['status'] not in ('queued','running'): break
    time.sleep(1)
assert receipt['status']=='completed',receipt
assert receipt['answer']=='PREFERENCE_APPLIED',receipt
assert receipt['session_id'].startswith('scheduled-'),receipt
tasks({'action':'update','id':job['id'],'task':{'name':'Updated synthetic task'}})
assert tasks({'action':'resume','id':job['id']})['task']['enabled']
assert not tasks({'action':'pause','id':job['id']})['task']['enabled']
assert tasks({'action':'history','id':job['id']})['runs'][0]['status']=='completed'
tasks({'action':'delete','id':job['id']})
assert tasks({'action':'list'})['jobs']==[]
print('PASS: Pi schedule_control tool, persistent task controls, queued ordinary Pi session and saved result')
print('All Compose protocol smoke checks passed. No external model quality is assessed.')
