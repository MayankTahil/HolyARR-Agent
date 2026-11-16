"""Qualify current auxiliary memory with source-grounded synthetic relationships."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import interact
from agent_eval.target import DockerTarget
from agent_eval.runner import save,provenance


def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True);p.add_argument('--project',required=True)
    p.add_argument('--graph-model',help='compare an existing endpoint model without changing deployment')
    p.add_argument('--deployed',action='store_true',help='use installed HTTP API and normal projection worker')
    args=p.parse_args();target=DockerTarget(args.root,args.project,interact)
    out=ROOT/'private/auxiliary-qualification'/uuid.uuid4().hex;out.mkdir(parents=True,mode=0o700)
    print('Private qualification: '+str(out),flush=True)
    if args.deployed and args.graph_model:p.error('deployed mode uses the configured graph model')
    report={'source':provenance(ROOT),'steps':[], 'graph_model_override':args.graph_model,'deployed':args.deployed,
            'candidate_sha256':hashlib.sha256((ROOT/'src/pi_os_admin/synthesis.py').read_bytes()).hexdigest()};prefix='eval-aux-'+uuid.uuid4().hex[:12]
    def probe(label,project,action,**data):
        if args.deployed and action=='graph_project':
            projected(label+'-projection',project)
            return {'normal_worker':True}
        if args.deployed:data['deployed']=True
        if args.graph_model and action in ('graph_project','recall'):data['model']=args.graph_model
        save(out/(label+'-request.json'),{'action':action,'project':project,'status':'uncertain'})
        completed=subprocess.run(['docker','exec','-i',target.inventory['memory']['id'],'python3','-c',
            (ROOT/'tests/auxiliary_probe.py').read_text()],input=json.dumps({'project':project,'action':action,**data}),
            text=True,capture_output=True,timeout=240)
        result=json.loads(completed.stdout);save(out/(label+'.json'),result)
        if completed.returncode:raise RuntimeError(label+': '+result.get('error','probe failed'))
        return result
    def check(name,passed):
        report['steps'].append({'name':name,'passed':bool(passed)});save(out/'report.json',report)
        print(json.dumps(report['steps'][-1]),flush=True)
        if not passed:raise RuntimeError(name)
    def projected(label,project):
        deadline=time.monotonic()+120
        while True:
            result=probe(label,project,'status')
            if result['indexing'] and all(x['status']=='done' for x in result['indexing']):return
            if time.monotonic()>deadline:raise RuntimeError('Letta projection deadline exceeded')
            time.sleep(5)
    with target.lock():
        report['before']=target.preflight();save(out/'report.json',report)
        try:
            project=prefix+'-one';other=prefix+'-two'
            facts='Mira maintains the Atlas service. The Atlas service depends on the Beacon database. The Atlas service does not send data to the Harbor service.'
            first=probe('seed',project,'seed',result=facts)['id'];projected('projection',project)
            synth=probe('synthesis-nemotron',project,'synthesize',query='Who maintains Atlas and what are its relationships?',candidate_source=(ROOT/'src/pi_os_admin/synthesis.py').read_text())
            check('bounded-synthesis-nemotron',synth['model_calls']==1 and synth['tool_calls']==0 and 'Mira' in synth['answer'] and synth['seconds']<30)
            if not args.deployed:
                synth=probe('synthesis-qwen',project,'synthesize',model='nvidia/qwen/qwen3.5-122b-a10b',query='Who maintains Atlas and what are its relationships?',candidate_source=(ROOT/'src/pi_os_admin/synthesis.py').read_text())
                check('bounded-synthesis-qwen',synth['model_calls']==1 and 'Mira' in synth['answer'] and synth['seconds']<30)
            probe('graph-ingest',project,'graph_project',id=first)
            recalled=probe('graph-recall',project,'recall',query='Mira Atlas Beacon Harbor dependencies maintenance data sharing')
            texts=[f['fact'].lower() for f in recalled['facts']]
            check('graph-maintainer',any('mira' in s and 'atlas' in s and 'maintain' in s for s in texts))
            check('graph-dependency',any('atlas' in s and 'beacon' in s and 'depend' in s for s in texts))
            check('graph-negation',any('atlas' in s and 'harbor' in s and any(n in s for n in ('not','never','no data')) for s in texts))
            second=probe('other-seed',other,'seed',result='Tomas maintains the Atlas service.')['id']
            probe('other-graph',other,'graph_project',id=second)
            recalled=probe('scope-recall',project,'recall',query='Who maintains Atlas?')
            check('graph-project-isolation',bool(recalled['facts']) and all(second not in f['experience_ids'] and 'tomas' not in f['fact'].lower() for f in recalled['facts']))
            replacement=probe('correction',project,'seed',result=facts.replace('Mira','Nila'),supersedes=first)['id']
            # Check stale exclusion even before eventual graph removal/reindexing.
            recalled=probe('stale-recall',project,'recall',query='Who maintains Atlas?')
            check('superseded-graph-hidden',all(first not in f['experience_ids'] for f in recalled['facts']))
            probe('remove-old-graph',project,'graph_project',id=first,operation='remove')
            probe('replacement-graph',project,'graph_project',id=replacement);projected('corrected-projection',project)
            synth=probe('corrected-synthesis',project,'synthesize',query='Who maintains Atlas now?',candidate_source=(ROOT/'src/pi_os_admin/synthesis.py').read_text())
            check('corrected-synthesis','Nila' in synth['answer'] and 'Mira' not in synth['answer'])
            recalled=probe('corrected-graph-recall',project,'recall',query='Who maintains Atlas?')
            check('corrected-graph',any('nila' in f['fact'].lower() and replacement in f['experience_ids'] for f in recalled['facts']))
            probe('forget',project,'forget',id=replacement)
            recalled=probe('forgotten-recall',project,'recall',query='Who maintains Atlas?')
            check('forgotten-graph-hidden',not recalled['facts'])
            report['after']=target.preflight();check('services-preserved',report['before']==report['after'])
            report['complete']=True
        except Exception as error:
            report['complete']=False;report['error']=type(error).__name__+': '+str(error)
            raise
        finally:save(out/'report.json',report)


if __name__=='__main__':main()
