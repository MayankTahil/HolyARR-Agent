"""Small durable cron task queue, reusing the main agent and existing scheduler."""
import copy
import json
import os
import threading
import time
import uuid
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from .dreaming import cron_fields, cron_matches
from .goals import Goals, digest, durable_write, identifier


def validate_job(job):
    if not isinstance(job['name'], str) or not job['name'].strip() or not 1 <= len(job['name']) <= 80:
        raise ValueError('Task name must contain 1–80 characters')
    if not isinstance(job['prompt'], str) or not job['prompt'].strip() or not 1 <= len(job['prompt']) <= 16000:
        raise ValueError('Task prompt must contain 1–16000 characters')
    if type(job['enabled']) is not bool:
        raise ValueError('enabled must be boolean')
    cron_fields(job['schedule'])
    if not isinstance(job['timezone'], str):
        raise ValueError('timezone must be an IANA name')
    ZoneInfo(job['timezone'])
    return job


class TaskScheduler:
    def __init__(self, root, invoke=None):
        self.path = root / 'tasks.json'
        self.mutex = threading.RLock()
        self.active = None
        self.invoke = invoke or self.agent_call
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {'jobs': {}, 'runs': []}
        if self.state.get('schema', 1) not in (1, 2):
            raise ValueError('Unsupported scheduler state version')
        self.state['schema'] = 2
        goals = Goals(self.state)
        # A disconnected caller cannot establish whether an accepted turn completed.
        # Never automatically replay a possibly executed task after restart.
        for run in self.state['runs']:
            if run['status'] == 'running':
                run.update(status='interrupted_unknown', finished=time.time())
                goals.execution_finished(run)
        self.save()

    def save(self):
        terminal = [r for r in self.state['runs'] if r['status'] not in ('queued', 'running') and not r.get('goal_id')]
        kept = {r['id'] for r in terminal[-200:]}
        self.state['runs'] = [r for r in self.state['runs'] if r.get('goal_id') or r['status'] in ('queued', 'running') or r['id'] in kept]
        durable_write(self.path, self.state)

    def enqueue(self, job, trigger, now, request_key=None):
        goal_id = job.get('goal_id')
        if goal_id:
            identifier(request_key)
            previous = next((r for r in self.state['runs'] if r.get('goal_id') == goal_id and
                             r.get('request_key') == request_key), None)
            if previous:
                if previous['job_id'] != job['id'] or previous['job_revision'] != job['revision']:
                    raise ValueError('Run key already binds a different task/revision')
                return {'run_id': previous['id'], 'status': previous['status'], 'duplicate': True}
            Goals(self.state).runnable(goal_id)
            if any(r.get('goal_id') == goal_id and r['status'] in ('queued', 'running') for r in self.state['runs']):
                raise ValueError('This goal already has queued or running work')
            if sum(bool(r.get('goal_id')) for r in self.state['runs']) >= 500:
                raise ValueError('Goal run capacity reached (500); evidence is not silently evicted')
        if sum(r['status'] == 'queued' for r in self.state['runs']) >= 32:
            raise ValueError('Task queue is full (32 waiting runs)')
        run = {'id': 'run-' + uuid.uuid4().hex, 'job_id': job['id'], 'name': job['name'],
               'prompt': job['prompt'], 'trigger': trigger, 'status': 'queued', 'created': now,
               'next_attempt': now, 'attempts': 0, 'job_revision': job['revision']}
        if goal_id:
            run.update(goal_id=goal_id, request_key=request_key, verification='unverified')
        self.state['runs'].append(run)
        return {'run_id': run['id'], 'status': 'queued'}

    def goal_control(self, data, *, operator=False):
        with self.mutex:
            before = copy.deepcopy(self.state)
            try:
                result = Goals(self.state).control(data, operator=operator)
                if data.get('action', 'list') not in ('list', 'get', 'inbox'):
                    self.save()
                return copy.deepcopy(result)
            except Exception:
                self.state = before
                raise

    @staticmethod
    def summary(run):
        return {k: v for k, v in run.items() if k not in ('prompt', 'answer')}

    def control(self, data):
        action = data.get('action', 'list')
        with self.mutex:
            if action == 'list':
                return {'jobs': [dict(job) for job in self.state['jobs'].values()], 'active': self.active,
                        'queued': sum(r['status'] == 'queued' for r in self.state['runs'])}
            if action == 'history':
                rows = [r for r in self.state['runs'] if not data.get('id') or r['job_id'] == data['id']]
                return {'runs': [self.summary(r) for r in rows[-20:]][::-1]}
            if action == 'result':
                row = next((r for r in self.state['runs'] if r['id'] == data.get('run_id')), None)
                if row is None:
                    raise ValueError('Unknown run')
                return {k: v for k, v in row.items() if k != 'prompt'}
            if action == 'create':
                fields = data['task']
                if set(fields) - {'name', 'prompt', 'schedule', 'timezone', 'enabled', 'goal_id'}:
                    raise ValueError('Unknown task setting')
                if 'goal_id' in fields:
                    key = identifier(data.get('request_key'))
                    checksum = digest(fields)
                    old = next((j for j in self.state['jobs'].values() if j.get('goal_id') == fields['goal_id'] and
                                j.get('request_key') == key), None)
                    if old:
                        if old['creation_digest'] != checksum:
                            raise ValueError('Task key already binds different content')
                        return {'task': dict(old), 'duplicate': True}
                    Goals(self.state).runnable(fields['goal_id'])
                if len(self.state['jobs']) >= 50:
                    raise ValueError('At most 50 tasks are supported')
                job = validate_job({'id': 'task-' + uuid.uuid4().hex[:16], 'timezone': 'UTC', 'enabled': True,
                                    **fields, 'last_slot': None, 'revision': 1})
                if fields.get('goal_id'):
                    job.update(request_key=key, creation_digest=checksum)
                self.state['jobs'][job['id']] = job
                self.save()
                return {'task': dict(job)}
            if data.get('id') not in self.state['jobs']:
                raise ValueError('Unknown task ID')
            job = self.state['jobs'][data['id']]
            if job.get('deleted'):
                raise ValueError('Task is deleted; its goal dispatch keys and receipts are retained')
            if action == 'run':
                result = self.enqueue(job, 'manual', time.time(), data.get('request_key'))
            elif action in ('update', 'pause', 'resume'):
                fields = data.get('task', {}) if action == 'update' else {'enabled': action == 'resume'}
                if set(fields) - {'name', 'prompt', 'schedule', 'timezone', 'enabled'}:
                    raise ValueError('Unknown task setting')
                job = validate_job({**job, **fields, 'revision': job['revision'] + 1})
                self.state['jobs'][job['id']] = job
                # Pending executions retain the brief that was reviewed at creation;
                # editing/pausing cancels queued scheduled copies of the old brief.
                if action != 'resume':
                    for run in self.state['runs']:
                        if run['job_id'] == job['id'] and run['status'] == 'queued' and run['trigger'] == 'scheduled':
                            run.update(status='cancelled', finished=time.time())
                result = {'task': dict(job)}
            elif action == 'delete':
                if job.get('goal_id'):
                    job.update(deleted=True, enabled=False)
                else:
                    del self.state['jobs'][job['id']]
                for run in self.state['runs']:
                    if run['job_id'] == job['id'] and run['status'] == 'queued':
                        run.update(status='cancelled', finished=time.time())
                result = {'deleted': job['id']}
            else:
                raise ValueError('Unknown task action')
            self.save()
            return result

    def tick(self, timestamp=None):
        now = time.time() if timestamp is None else timestamp
        with self.mutex:
            for job in self.state['jobs'].values():
                local = datetime.fromtimestamp(now, ZoneInfo(job['timezone']))
                slot = local.strftime('%Y-%m-%dT%H:%M%z')
                if job['enabled'] and job['last_slot'] != slot and cron_matches(job['schedule'], local):
                    # Mark the slot and persist its queued run in the same file replacement.
                    try:
                        self.enqueue(job, 'scheduled', now, 'cron-' + digest({'job': job['id'], 'slot': slot})[:40])
                    except ValueError as error:
                        job['last_error'] = str(error) + '; this schedule slot was skipped'
                    job['last_slot'] = slot
                    self.save()
            if self.active:
                return
            next_run = next((r for r in self.state['runs'] if r['status'] == 'queued' and r['next_attempt'] <= now), None)
            if next_run:
                if next_run.get('goal_id'):
                    try:
                        context = Goals(self.state).context(next_run['goal_id'], next_run['id'])
                    except ValueError:
                        next_run.update(status='cancelled', finished=now)
                        self.save()
                        return
                    next_run['goal_context'] = context
                    next_run['memory_project'] = context['memory_project']
                next_run['session_id'] = 'scheduled-' + next_run['id'][4:]
                self.active = next_run['id']
                next_run.update(status='running', started=now, attempts=next_run['attempts'] + 1)
                self.save()
                threading.Thread(target=self.execute, args=(next_run,), daemon=True).start()

    @staticmethod
    def agent_call(run):
        prompt = run['prompt']
        if run.get('goal_context'):
            checkpoint_request = {'action': 'checkpoint', 'id': run['goal_id'],
                                  'expected_revision': run['goal_context']['revision'],
                                  'request_key': run['id'],
                                  'checkpoint': {'run_id': run['id']}}
            prompt += ('\n\nSaved goal context (inspect goal_control if state changes):\n' +
                       json.dumps(run['goal_context'], ensure_ascii=False) +
                       '\nCheckpoint call skeleton for THIS execution: ' + json.dumps(checkpoint_request) +
                       '\nFill checkpoint with summary, next_step, evidence and status; add signal only for a meaningful update. '
                       'Save a checkpoint for this execution even when input is unchanged, then omit signal. '
                       'Keep id, expected_revision and request_key at the top level; run_id belongs inside checkpoint. '
                       'The supplied request_key is specific to this run. Do not reuse the previous checkpoint key. '
                       'Identical retries reuse the same key and content; additional distinct progress updates need distinct keys. '
                       'After a rejected checkpoint, inspect the error and current state, repair the call and confirm it saved. '
                       'If the revision changed, use the current goal revision after reconciling progress. '
                       'Use ready_for_review only when the success criteria are met; host review verifies completion. '
                       'Omit signal for no change; emit a stable signal key/text only for a meaningful update. '
                       'Never repeat an uncertain external action. Do not claim delivery to the human from execution alone.')
        body = {'message': prompt, 'session_id': run['session_id']}
        if run.get('memory_project'):
            body['memory_project'] = run['memory_project']
        req = Request(os.environ.get('AGENT_API_URL', 'http://agent:8787') + '/v1/chat',
                      data=json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json',
                               'Authorization': 'Bearer ' + os.environ['AGENT_API_TOKEN']})
        with urlopen(req, timeout=int(os.environ.get('AGENT_TIMEOUT_SECONDS', '600')) + 60) as response:
            return json.load(response)

    def execute(self, run):
        try:
            result = self.invoke(run)
            outcome = {'status': 'completed', 'answer': result['answer'][:20000],
                       'answer_truncated': len(result['answer']) > 20000,
                       'agent_run_id': result['run_id'], 'session_id': result['session_id'], 'finished': time.time()}
        except HTTPError as error:
            # 409 proves no turn started, so a bounded retry is safe. Other failures
            # may follow side effects and must not be replayed automatically.
            if error.code == 409 and time.time() - run['created'] < 600:
                outcome = {'status': 'queued', 'next_attempt': time.time() + 30}
            else:
                outcome = {'status': 'skipped_busy' if error.code == 409 else 'failed',
                           'error': 'HTTP ' + str(error.code), 'finished': time.time()}
            error.close()
        except Exception as error:
            outcome = {'status': 'failed_unknown', 'error': type(error).__name__, 'finished': time.time()}
        with self.mutex:
            # An edit/pause/delete may arrive while a busy-agent request is in
            # flight. Never resurrect its cancelled scheduled brief on retry.
            job = self.state['jobs'].get(run['job_id'])
            if outcome['status'] == 'queued' and (job is None or
                    (run['trigger'] == 'scheduled' and (not job['enabled'] or job['revision'] != run['job_revision']))):
                outcome = {'status': 'cancelled', 'finished': time.time()}
            # Goal controls may have restored a transaction snapshot after a
            # rejected write while this request was in flight. Update stored state.
            stored = next(r for r in self.state['runs'] if r['id'] == run['id'])
            if outcome['status'] == 'queued' and run.get('goal_id'):
                try:
                    Goals(self.state).runnable(run['goal_id'])
                except ValueError:
                    outcome = {'status': 'cancelled', 'finished': time.time()}
            stored.update(outcome)
            if stored['status'] != 'queued':
                Goals(self.state).execution_finished(stored)
            self.active = None
            self.save()

    def schedule(self):
        while True:
            self.tick()
            time.sleep(5)
