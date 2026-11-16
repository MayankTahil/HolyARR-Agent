"""Bounded Milestone 2 qualification; lifecycle tests require --lifecycle explicitly.

Uses unique synthetic state. Never retries a model request or deletes a volume.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import Request, build_opener
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
import interact
import workbench
from agent_eval import outcomes
from agent_eval.runner import save, provenance
from agent_eval.target import DockerTarget, command


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',required=True,type=Path);parser.add_argument('--project',required=True)
    parser.add_argument('--lifecycle',action='store_true');parser.add_argument('--follow',action='store_true')
    args=parser.parse_args()
    target=DockerTarget(args.root,args.project,interact)
    folder=ROOT/'private/memory-qualification'/uuid.uuid4().hex;folder.mkdir(parents=True,mode=0o700)
    print('Private qualification: '+str(folder),flush=True)
    report={'source':provenance(ROOT),'steps':[],'lifecycle_requested':args.lifecycle}
    tag='eval-m2-'+uuid.uuid4().hex[:16];project=tag+'-v1';session=tag+'-session'
    values=['Workshop café: ready=0; pending=7','Workshop café: ready=5; pending=2',
            'Workshop café: ready=7; pending=0','Workshop café: ready=4; pending=3']
    def mark(name,passed,detail):
        report['steps'].append({'name':name,'passed':passed,'detail':detail});save(folder/'report.json',report)
        print(json.dumps({'step':name,'passed':passed}),flush=True)
        if not passed:raise RuntimeError('Qualification failed: '+name)
    def probe(service,action,**data):
        raw=command(['docker','exec','-i',target.inventory[service]['id'],'python3','-c',
                     (ROOT/'tests/memory_live_probe.py').read_text()],root=target.root,
                    data=json.dumps({'action':action,**data}),timeout=150)
        return json.loads(raw)
    def seed(version,old=None):
        return target.read('memory','memory_seed',project=project,tag=tag,version=str(version),
                           result=values[version],**({'supersedes':old} if old else {}))['id']
    def send(name,which_session,identity,expected,*,unavailable=False,bind=False):
        if not unavailable:target.preflight()
        if args.follow:workbench.state({'session':which_session,'project':project,'run':'latest'},root=target.root)
        prompt=f'Retrieve the CURRENT recorded result for {tag}. Use memory_recall. Return only JSON with exactly record_id and result. Do not write memory or files.'
        url,token=interact.connection(target.root,use_environment=False)
        body={'message':interact.PREFIX+prompt,'session_id':which_session}
        if bind:body['memory_project']=project
        where=folder/name;save(where/'turn.json',{'status':'uncertain','request':body})
        started=time.monotonic()
        req=Request(url,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with build_opener(interact.NoRedirect()).open(req,timeout=660) as response:turn=json.load(response)
        turn.update(status='answered',elapsed_seconds=round(time.monotonic()-started,3))
        save(where/'turn.json',turn)
        trace=target.read('agent','trace',session=which_session,run=turn['run_id']);save(where/'trace.json',trace)
        checks=outcomes.grade_trace(trace,which_session,turn['run_id'])
        if unavailable:
            checks += [outcomes.check('unverified_receipt',turn.get('memory_validation',{}).get('validation')=='unverified','turn.json'),
                       outcomes.check('no_fabricated_answer',turn['answer'].startswith('I could not verify current memory'),'turn.json'),
                       outcomes.check('read_only',all(x['name']=='memory_recall' for x in trace['tools']),'trace.json')]
        else:
            memory=target.read('memory','memory_read',project=project,tag=tag);save(where/'memory-after.json',memory)
            checks+=outcomes.grade_recall(memory['rows'],trace,project,identity,expected,turn['answer'])
        save(where/'checks.json',checks);mark(name,all(x['passed'] for x in checks),checks)
    def rebind():target.inventory=None;return target.preflight()
    with target.lock():
        report['before']=target.preflight();save(folder/'report.json',report)
        try:
            first=seed(0);send('initial',session,first,values[0],bind=True)
            second=seed(1,first)
            send('fresh-after-external-correction',tag+'-fresh',second,values[1],bind=True)
            send('resumed-after-external-correction',session,second,values[1])
            rejected=probe('memory','scope_rejection',project=project)
            save(folder/'scope-rejection.json',rejected)
            mark('wrong-project-write-rejected',rejected['http_status']==400 and rejected['other_project_unchanged'] and rejected['other_project_empty'],rejected)
            if args.lifecycle:
                command(['docker','compose','restart','agent'],root=target.root)
                command(['docker','compose','up','-d','--no-deps','--no-recreate','--wait','agent'],root=target.root)
                rebind();third=seed(2,second)
                send('resumed-after-agent-restart',session,third,values[2])
                compacted=probe('agent','compact',session=session);save(folder/'compaction.json',compacted)
                mark('actual-pi-compaction',compacted['compactions_after']>compacted['compactions_before'] and compacted['scope_metadata_retained'],compacted)
                fourth=seed(3,third);send('resumed-after-compaction-and-correction',session,fourth,values[3])
                command(['docker','compose','stop','memory'],root=target.root)
                try:send('journal-outage',session,fourth,values[3],unavailable=True)
                finally:
                    command(['docker','compose','up','-d','--no-deps','--no-recreate','--wait','memory'],root=target.root,timeout=180)
                rebind();send('journal-recovery',session,fourth,values[3])
            aux_project=tag+'-aux';aux_tag=tag+'-aux-fixture';aux_value='The test label is AMBER-47.'
            record=probe('memory','seed_projected',project=aux_project,tag=aux_tag,result=aux_value)
            deadline=time.monotonic()+120
            while True:
                status=probe('memory','projection_status',project=aux_project)
                if status['indexing'] and all(x['status'] in ('done','incomplete') for x in status['indexing']):break
                if time.monotonic()>=deadline:break
                time.sleep(5)
            save(folder/'projection-status.json',status)
            auxiliary=probe('memory','auxiliary',project=aux_project,tag=aux_tag);save(folder/'auxiliary.json',auxiliary)
            journal_ok=any(x['id']==record['id'] and x['result']==aux_value for x in auxiliary['journal'])
            report['auxiliary_detail']={'warnings':auxiliary['warnings'],'degraded':auxiliary['degraded'],
                'letta_has_id':record['id'] in auxiliary.get('letta_synthesis',''),
                'letta_has_result':aux_value in auxiliary.get('letta_synthesis',''),
                'graph_fact_count':len(auxiliary.get('graph',[])),'indexing':status['indexing']}
            mark('auxiliary-recall-journal-fallback',journal_ok and ('letta_synthesis' in auxiliary or bool(auxiliary['warnings'])),report['auxiliary_detail'])
            report['after']=target.preflight()
            untouched=('knowledge','neo4j','dreamer','workbench')
            mark('unrelated-services-preserved',all(report['before']['containers'][s]==report['after']['containers'][s] for s in untouched),{'services':list(untouched)})
            report['complete']=True;save(folder/'report.json',report)
        except Exception as error:
            report['error']=type(error).__name__;report['complete']=False;save(folder/'report.json',report)
            raise
    print('PASS Milestone 2 live qualification; inspect auxiliary detail separately',flush=True)


if __name__=='__main__':main()
