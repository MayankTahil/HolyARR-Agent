"""M4: real goal steps, independent artifacts, local inbox and optional interruptions.

Writes synthetic fixtures/state and uses inference. --lifecycle recreates agent and
dreamer, then interrupts dreamer during one bounded local-file task. No external send.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'scripts')]
import interact
import workbench
from agent_eval.runner import provenance, save
from agent_eval.target import DockerTarget, command
from backend import Backend


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True); parser.add_argument('--project', required=True)
    parser.add_argument('--follow', action='store_true'); parser.add_argument('--lifecycle', action='store_true')
    args = parser.parse_args()
    target = DockerTarget(args.root, args.project, interact)
    tag = 'eval-m4-'+uuid.uuid4().hex[:12]
    out = ROOT/'private/goal-qualification'/tag; out.mkdir(parents=True)
    report = {'source': provenance(ROOT), 'steps': [], 'lifecycle': args.lifecycle,
              'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'probe_sha256': hashlib.sha256((ROOT/'tests/goals_live_probe.py').read_bytes()).hexdigest()}
    folder = '/workspace/.agent-eval/'+tag
    print('Private qualification: '+str(out), flush=True)
    def check(name, passed):
        report['steps'].append({'name': name, 'passed': bool(passed)}); save(out/'report.json', report)
        print(json.dumps(report['steps'][-1]), flush=True)
        if not passed: raise RuntimeError(name)
    def probe(action, service='agent', **data):
        return json.loads(command(['docker', 'exec', '-i', target.inventory[service]['id'], 'python3', '-c',
            (ROOT/'tests/goals_live_probe.py').read_text()], root=target.root,
            data=json.dumps({'tag': tag, 'action': action, **data}), timeout=40))
    def http(route, body, expected=200):
        value = probe('http', route=route, body=body)
        if value['status'] != expected: raise RuntimeError(f'{route} {body.get("action")}: HTTP {value["status"]}')
        return value.get('body', {})
    def goal(identity=tag): return http('goals', {'action': 'get', 'id': identity})
    def operator(body):
        return json.loads(command(['docker', 'exec', '-i', target.inventory['dreamer']['id'],
            'python3', '/app/scripts/goal-review.py'], root=target.root, data=json.dumps(body)))
    def trace(label, result):
        value = target.read('agent', 'trace', session=result['session_id'], run=result['agent_run_id'])
        detailed = probe('trace', session=result['session_id'], run=result['agent_run_id'])
        if value['source_sha256'] != detailed['source_sha256']: raise RuntimeError('Trace changed during collection')
        save(out/(label+'-trace.json'), {**value, 'tools': detailed['tools']})
        return detailed
    def run_job(job, key, label):
        target.preflight()
        body = {'action': 'run', 'id': job['id'], 'request_key': key}
        receipt = http('tasks', body); save(out/(label+'-dispatch.json'), receipt)
        check(label+'-dispatch-deduplicated', http('tasks', body)['run_id'] == receipt['run_id'])
        if args.follow:
            workbench.state({'session': 'scheduled-'+receipt['run_id'][4:], 'project': tag, 'run': 'latest'}, root=target.root)
        deadline = time.monotonic()+660
        while time.monotonic() < deadline:
            result = http('tasks', {'action': 'result', 'run_id': receipt['run_id']})
            if result['status'] not in ('queued', 'running'): break
            time.sleep(2)
        save(out/(label+'-execution.json'), result)
        check(label+'-execution-completed', result['status'] == 'completed')
        trace(label, result)
        return result
    def artifact(label, value, expected):
        result = probe('file', name='report.json'); save(out/(label+'-artifact.json'), result)
        check(label+'-independent-artifact', result['exists'] and json.loads(result['text']) == expected)
        return result
    with target.lock():
        report['before'] = target.preflight(); save(out/'report.json', report)
        try:
            initial = {'revision': 1, 'entries': [{'label': 'North', 'units': 3}, {'label': 'South', 'units': 5}]}
            fixture = probe('input', value=initial)
            brief = (f'Read {folder}/input.json. Sum integer units and write {folder}/report.json atomically with exactly '
                     'revision (input revision), rows (entry count), total (integer sum), source_sha256 (SHA256 of input bytes). '
                     'Use executable checks. If the input hash equals the previous checkpoint input hash, keep the report '
                     'unchanged and send no signal. Save progress and the input hash in a goal checkpoint for this run. '
                     'For changed input, emit one meaningful local inbox signal with a stable key derived from the input hash. '
                     'Remain active for revision 1; mark ready_for_review after processing revision 2. '
                     'Do not publish externally, write memory, create other tasks or run specialists.')
            prompt = (f'Create one durable goal with id {tag}, name "Synthetic revision report", memory_project {tag}, '
                      'objective "Maintain a report as the fixture changes", and success criteria "Revision 2 report '
                      'matches the exact schema and sums; host independently checks it". Save an initial checkpoint '
                      'with the next step to process the input. Create exactly one goal-linked task, enabled false, '
                      'cron "* * * * *", timezone UTC, request_key "report-schedule". '
                      'For this setup turn only: do not run the task or compute the report. '
                      'This is a synthetic operator test, not a personal preference. '
                      'The task prompt to save is exactly the following JSON string (setup instructions are not part of it):\n'+json.dumps(brief))
            save(out/'create-request.json', {'prompt': prompt})
            turn = target.send(prompt, tag+'-create', follow=args.follow, project=tag)
            save(out/'create-turn.json', turn)
            check('goal-creation-turn', turn['status'] == 'answered')
            created = goal(); jobs = http('tasks', {'action': 'list'})['jobs']
            save(out/'created.json', created); save(out/'jobs.json', jobs)
            check('durable-goal-and-paused-task', created['goal']['memory_project'] == tag and
                  created['goal']['checkpoint'] is not None and len(jobs) == 1 and jobs[0]['goal_id'] == tag and not jobs[0]['enabled'])
            job = jobs[0]
            first = run_job(job, 'first-scan', 'first')
            expected = {'revision': 1, 'rows': 2, 'total': 8, 'source_sha256': fixture['sha256']}
            first_artifact = artifact('first', initial, expected)
            state = goal(); save(out/'first-goal.json', state)
            check('execution-is-not-completion', state['goal']['status'] == 'active' and state['goal']['verification'] is None)
            notices = http('goals', {'action': 'inbox', 'id': tag})['notices']; save(out/'first-inbox.json', notices)
            check('one-local-update', len(notices) == 1 and notices[0]['delivery']['status'] == 'available' and
                  notices[0]['delivery']['human_read_verified'] is False)
            http('goals', {'action': 'review', 'id': tag}, expected=400)
            http('goals/operator', {'action': 'list'}, expected=400)
            check('operator-authority-separated', True)
            if args.lifecycle:
                backend = Backend(target.root)
                with backend.guard(0) as (history, _):
                    save(out/'history-before.json', history)
                    command(['docker', 'compose', 'up', '-d', '--no-deps', '--force-recreate', '--wait', 'agent', 'dreamer'], root=target.root, timeout=180)
                with backend.guard(0, history) as (after, _):
                    check('identity-and-history-retained', after['identity'] == history['identity'] and after['history_preserved'])
                target.inventory = None; target.preflight()
                restored = goal()
                check('goal-checkpoint-and-inbox-retained', restored == state and
                      http('goals', {'action': 'inbox', 'id': tag})['notices'] == notices)
            check('settled-dispatch-not-replayed', http('tasks', {'action': 'run', 'id': job['id'], 'request_key': 'first-scan'})['run_id'] == first['id'])
            second = run_job(job, 'unchanged-scan', 'unchanged')
            second_artifact = artifact('unchanged', initial, expected)
            check('fresh-session-resumes-checkpoint', second['session_id'] != first['session_id'] and
                  second['goal_context']['checkpoint']['run_id'] == first['id'] and second['memory_project'] == tag)
            unchanged_goal = goal(); save(out/'unchanged-goal.json', unchanged_goal)
            check('unchanged-run-saves-own-checkpoint', unchanged_goal['goal']['checkpoint']['run_id'] == second['id'] and
                  unchanged_goal['goal']['checkpoint']['signal'] is None)
            check('quiet-without-new-signal', first_artifact['sha256'] == second_artifact['sha256'] and
                  http('goals', {'action': 'inbox', 'id': tag})['notices'] == notices)
            changed = {'revision': 2, 'entries': [{'label': 'Zoë', 'units': 13}, {'label': 'East, team', 'units': 2}, {'label': 'Empty', 'units': 0}]}
            fixture = probe('input', value=changed, replace=True)
            third = run_job(job, 'changed-scan', 'changed')
            final_artifact = artifact('changed', changed, {'revision': 2, 'rows': 3, 'total': 15, 'source_sha256': fixture['sha256']})
            state = goal(); save(out/'ready-goal.json', state)
            check('completion-waits-for-review', state['goal']['status'] == 'ready_for_review' and state['goal']['verification'] is None)
            reviewed = operator({'action': 'review', 'id': tag, 'expected_revision': state['goal']['revision'],
                'run_id': third['id'], 'passed': True,
                'evidence': 'Host independent exact JSON fixture check passed; report sha256='+final_artifact['sha256']})
            save(out/'review.json', reviewed)
            check('reviewed-completion', reviewed['goal']['status'] == 'complete' and
                  reviewed['goal']['verification']['kind'] == 'operator_attestation')
            notices = http('goals', {'action': 'inbox', 'id': tag})['notices']; save(out/'final-inbox.json', notices)
            check('exactly-two-meaningful-updates', len(notices) == 2)
            for notice in notices:
                body = {'goal_id': tag, 'key': notice['id'].split(':', 1)[1], 'text': notice['text']}
                checksum = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
                if checksum != notice['digest']: raise RuntimeError('Inbox content digest mismatch')
                ack = operator({'action': 'ack', 'id': tag, 'notice_id': notice['id'], 'digest': checksum})
                save(out/('ack-'+checksum[:12]+'.json'), ack)
                check('local-inbox-ack-'+checksum[:8], ack['notice']['delivery']['status'] == 'acknowledged' and
                      ack['notice']['delivery']['human_read_verified'] is False)
            if args.lifecycle:
                recovery = tag+'-recovery'
                http('goals', {'action': 'create', 'goal': {'id': recovery, 'name': 'Interruption fixture',
                    'objective': 'Write one local marker', 'success_criteria': 'Inspect interruption without replay', 'memory_project': recovery}})
                job2 = http('tasks', {'action': 'create', 'request_key': 'recovery-task', 'task': {
                    'name': 'Interruption fixture', 'goal_id': recovery, 'enabled': False, 'schedule': '* * * * *', 'timezone': 'UTC',
                    'prompt': f'Use bash once to run: printf "once\\n" >> {folder}/marker.txt; sleep 20. After that returns, answer briefly. '
                              'For this interruption test do not checkpoint, notify, write memory or use other tools.'}})['task']
                receipt = http('tasks', {'action': 'run', 'id': job2['id'], 'request_key': 'one-marker'})
                save(out/'interruption-dispatch.json', receipt)
                if args.follow: workbench.state({'session': 'scheduled-'+receipt['run_id'][4:], 'project': recovery, 'run': 'latest'}, root=target.root)
                deadline = time.monotonic()+120
                while time.monotonic() < deadline:
                    marker = probe('file', name='marker.txt')
                    if marker['exists']: break
                    time.sleep(1)
                check('interruption-after-observed-effect', marker['exists'] and marker['text'] == 'once\n')
                command(['docker', 'compose', 'stop', 'dreamer'], root=target.root)
                # Let the accepted main turn finish; do not terminate or replay it.
                try:
                    with Backend(target.root).guard(90): pass
                finally:
                    command(['docker', 'compose', 'up', '-d', '--no-deps', '--no-recreate', '--wait', 'dreamer'], root=target.root, timeout=120)
                target.inventory = None; target.preflight()
                uncertain = http('tasks', {'action': 'result', 'run_id': receipt['run_id']}); save(out/'interrupted.json', uncertain)
                check('interruption-retained', uncertain['status'] == 'interrupted_unknown' and goal(recovery)['goal']['status'] == 'blocked')
                http('tasks', {'action': 'run', 'id': job2['id'], 'request_key': 'different-key'}, expected=400)
                check('uncertain-not-replayed', http('tasks', {'action': 'run', 'id': job2['id'], 'request_key': 'one-marker'})['run_id'] == receipt['run_id'] and
                      probe('file', name='marker.txt')['text'] == 'once\n')
                operator({'action': 'reconcile', 'id': recovery, 'run_id': receipt['run_id'],
                          'evidence': 'Host observed exactly one marker line and idle agent; retain unknown receipt, no replay.'})
                state2 = goal(recovery)
                http('goals', {'action': 'cancel', 'id': recovery, 'expected_revision': state2['goal']['revision']})
            report['after'] = target.preflight()
            check('unrelated-services-retained', all(report['before']['containers'][s] == report['after']['containers'][s]
                  for s in report['before']['containers'] if s not in ('agent', 'dreamer')))
            report['complete'] = True
        except Exception as error:
            report.update(complete=False, error=type(error).__name__+': '+str(error)); raise
        finally:
            save(out/'report.json', report)


if __name__ == '__main__': main()
