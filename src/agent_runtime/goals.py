"""Durable goal contracts, owned by the existing scheduler's single state transaction.

No model assertion can verify work or acknowledge delivery. Operator receipts are
explicit attestations, not automatic semantic graders or external delivery proofs.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import time


class GoalError(ValueError):
    """Controlled, credential-free validation detail safe to return to a caller."""


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def text(value, limit, field):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise GoalError(f'{field} must contain 1–{limit} characters')
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', value):
        raise GoalError('Expected a 1–64 character identifier')
    return value


def references(value):
    if not isinstance(value, list) or len(value) > 8:
        raise GoalError('At most eight evidence references are supported')
    return [text(item, 1000, 'evidence reference') for item in value]


def revision(goal, expected):
    if type(expected) is not int or expected != goal['revision']:
        raise GoalError('Supply expected_revision from goal_control get/create. Read current state and reconcile before retrying a checkpoint or status change.')


def durable_write(path, state):
    """Atomic replacement plus file/directory sync, including queued dispatch intent."""
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w') as stream:
        os.chmod(temp, 0o600)
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def operator_token(root):
    path = root / 'goal-operator-token'
    if not path.exists():
        # Called once at scheduler startup, never exposed in tool/catalog responses.
        with path.open('x') as stream:
            os.chmod(path, 0o600)
            stream.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


def operator_authorized(expected, supplied):
    return isinstance(supplied, str) and hmac.compare_digest(expected, supplied)


class Goals:
    def __init__(self, state):
        self.state = state
        state.setdefault('goals', {})
        state.setdefault('notices', {})

    def get(self, identity):
        try:
            return self.state['goals'][identifier(identity)]
        except KeyError:
            raise GoalError('Unknown goal') from None

    def runs(self, identity):
        return [r for r in self.state['runs'] if r.get('goal_id') == identity]

    def run(self, goal, identity):
        run = next((r for r in self.runs(goal['id']) if r['id'] == identity), None)
        if run is None:
            raise GoalError('Run does not belong to this goal')
        return run

    def unresolved(self, goal):
        return [r for r in self.runs(goal['id']) if r['status'] in
                ('failed', 'failed_unknown', 'interrupted_unknown') and not r.get('reconciliation')]

    def runnable(self, identity):
        goal = self.get(identity)
        if goal['status'] != 'active' or self.unresolved(goal):
            raise GoalError('Goal is not active or has uncertain work requiring operator inspection')
        return goal

    def cancel_queued(self, goal):
        for run in self.runs(goal['id']):
            if run['status'] == 'queued':
                run.update(status='cancelled', finished=time.time())

    def execution_finished(self, run):
        if not run.get('goal_id'):
            return
        goal = self.get(run['goal_id'])
        if run['status'] in ('failed', 'failed_unknown', 'interrupted_unknown'):
            if goal['status'] not in ('cancelled', 'complete', 'paused'):
                goal.update(status='blocked', revision=goal['revision'] + 1)
            self.cancel_queued(goal)
        for notice in self.state['notices'].values():
            if notice['run_id'] != run['id'] or notice['delivery']['status'] != 'pending_execution':
                continue
            notice['delivery'] = {'channel': 'local_inbox',
                'status': 'available' if run['status'] == 'completed' else 'withheld',
                'updated': time.time(), 'human_read_verified': False}

    def context(self, identity, run_id):
        goal = self.runnable(identity)
        return {'id': goal['id'], 'name': goal['name'], 'objective': goal['objective'],
                'success_criteria': goal['success_criteria'], 'memory_project': goal['memory_project'],
                'revision': goal['revision'], 'checkpoint': goal['checkpoint'], 'run_id': run_id}

    def control(self, data, *, operator=False):
        action = data.get('action', 'list')
        allowed = {'list', 'get', 'create', 'checkpoint', 'pause', 'resume', 'cancel', 'inbox'}
        if operator:
            allowed |= {'review', 'reconcile', 'ack'}
        if action not in allowed:
            raise GoalError('Unknown or operator-only goal action')
        required = {
            'create': ('goal',), 'get': ('id',),
            'checkpoint': ('id', 'expected_revision', 'request_key', 'checkpoint'),
            'pause': ('id', 'expected_revision'), 'resume': ('id', 'expected_revision'),
            'cancel': ('id', 'expected_revision'), 'ack': ('id', 'notice_id', 'digest'),
            'reconcile': ('id', 'run_id', 'evidence'),
            'review': ('id', 'expected_revision', 'run_id', 'passed', 'evidence'),
        }.get(action, ())
        missing = [key for key in required if data.get(key) is None]
        if missing:
            raise GoalError(action+' requires '+', '.join(required)+'; missing: '+', '.join(missing)+'. Read get/create for the goal ID and revision.')
        if action == 'list':
            return {'goals': [{k: v for k, v in g.items() if k not in ('checkpoints',)}
                              for g in self.state['goals'].values()]}
        if action == 'inbox':
            return {'notices': [n for n in self.state['notices'].values()
                    if n['delivery']['status'] in ('available', 'acknowledged') and
                    (not data.get('id') or n['goal_id'] == data['id'])]}
        if action == 'create':
            fields = data['goal']
            if set(fields) != {'id', 'name', 'objective', 'success_criteria', 'memory_project'}:
                raise GoalError('Supply id, name, objective, success_criteria and memory_project')
            fields = {'id': identifier(fields['id']), 'name': text(fields['name'], 80, 'name'),
                      'objective': text(fields['objective'], 8000, 'objective'),
                      'success_criteria': text(fields['success_criteria'], 4000, 'success criteria'),
                      'memory_project': identifier(fields['memory_project'])}
            existing = self.state['goals'].get(fields['id'])
            if existing:
                if existing['creation_digest'] != digest(fields):
                    raise GoalError('Goal ID already binds different content')
                return {'goal': existing, 'duplicate': True}
            if len(self.state['goals']) >= 50:
                raise GoalError('Goal capacity reached (50); retain/export evidence before a planned migration')
            goal = {**fields, 'creation_digest': digest(fields), 'status': 'active', 'revision': 1,
                    'created': time.time(), 'checkpoint': None, 'checkpoints': [], 'verification': None}
            self.state['goals'][goal['id']] = goal
            return {'goal': goal, 'duplicate': False}
        goal = self.get(data.get('id'))
        if action == 'get':
            return {'goal': goal, 'runs': [{k: v for k, v in r.items() if k not in ('prompt', 'answer')}
                                         for r in self.runs(goal['id'])],
                    'unresolved_runs': [r['id'] for r in self.unresolved(goal)]}
        if action == 'ack':
            notice = self.state['notices'].get(data.get('notice_id'))
            if not notice or notice['goal_id'] != goal['id'] or notice['digest'] != data.get('digest'):
                raise GoalError('Notice/digest does not match the selected goal')
            if notice['delivery']['status'] not in ('available', 'acknowledged'):
                raise GoalError('Notice is not available for delivery acknowledgement')
            if notice['delivery']['status'] == 'available':
                notice['delivery'].update(status='acknowledged', acknowledged=time.time(),
                    acknowledged_by='host_operator', human_read_verified=False)
            return {'notice': notice}
        if action == 'reconcile':
            run = self.run(goal, data.get('run_id'))
            if run not in self.unresolved(goal):
                raise GoalError('Only an unresolved run can be reconciled')
            evidence = text(data.get('evidence'), 2000, 'inspection evidence')
            run['reconciliation'] = {'evidence': evidence, 'at': time.time(), 'actor': 'host_operator',
                                     'note': 'Original outcome retained. No request was replayed.'}
            return {'run_id': run['id'], 'reconciliation': run['reconciliation']}
        if action == 'checkpoint':
            if not data.get('request_key'):
                raise GoalError('checkpoint requires a stable request_key and expected_revision from get/create')
            key = identifier(data.get('request_key'))
            cp = data['checkpoint']
            if set(cp) - {'summary', 'next_step', 'evidence', 'status', 'run_id', 'signal'}:
                raise GoalError('Unknown checkpoint setting')
            cp = {'summary': text(cp.get('summary'), 4000, 'summary'),
                  'next_step': text(cp.get('next_step'), 2000, 'next step'),
                  'evidence': references(cp.get('evidence', [])), 'status': cp.get('status', 'active'),
                  'run_id': cp.get('run_id'), 'signal': cp.get('signal')}
            if cp['status'] not in ('active', 'blocked', 'ready_for_review'):
                raise GoalError('Checkpoint status must be active, blocked or ready_for_review')
            checksum = digest(cp)
            old = next((c for c in goal['checkpoints'] if c['request_key'] == key), None)
            if old:
                if old['digest'] != checksum:
                    raise GoalError('Checkpoint key already binds different content')
                return {'checkpoint': old, 'goal_revision': goal['revision'], 'duplicate': True}
            revision(goal, data.get('expected_revision'))
            if goal['status'] in ('paused', 'cancelled', 'complete') or self.unresolved(goal):
                raise GoalError('Goal cannot accept progress in its current state')
            if len(goal['checkpoints']) >= 50:
                raise GoalError('Checkpoint capacity reached (50); evidence is not silently evicted')
            run = self.run(goal, cp['run_id']) if cp['run_id'] else None
            if run and run['status'] not in ('running', 'completed'):
                raise GoalError('Checkpoint needs an executing or completed goal run')
            signal = cp['signal']
            if signal is not None:
                if not run or not isinstance(signal, dict) or set(signal) != {'key', 'text'}:
                    raise GoalError('A signal requires a goal run, stable key and text')
                signal = {'key': identifier(signal['key']), 'text': text(signal['text'], 2000, 'signal')}
                notice_id = goal['id'] + ':' + signal['key']
                notice_digest = digest({'goal_id': goal['id'], **signal})
                prior = self.state['notices'].get(notice_id)
                if prior and prior['digest'] != notice_digest:
                    raise GoalError('Signal key already binds different content')
                if prior is None:
                    if len(self.state['notices']) >= 200:
                        raise GoalError('Inbox capacity reached (200); retain evidence before migration')
                    self.state['notices'][notice_id] = {'id': notice_id, 'goal_id': goal['id'],
                        'run_id': run['id'], 'text': signal['text'], 'digest': notice_digest,
                        'delivery': {'channel': 'local_inbox', 'status':
                            'available' if run['status'] == 'completed' else 'pending_execution',
                            'human_read_verified': False}, 'created': time.time()}
            entry = {**cp, 'request_key': key, 'digest': checksum, 'created': time.time()}
            goal['checkpoints'].append(entry)
            goal.update(checkpoint=entry, status=cp['status'], revision=goal['revision'] + 1, verification=None)
            if goal['status'] != 'active':
                self.cancel_queued(goal)
            return {'checkpoint': entry, 'goal_revision': goal['revision'], 'duplicate': False}
        revision(goal, data.get('expected_revision'))
        if action == 'review':
            run = self.run(goal, data.get('run_id'))
            if run['status'] != 'completed' or self.unresolved(goal) or any(r['status'] == 'running' for r in self.runs(goal['id'])):
                raise GoalError('Review requires settled, completed goal execution without uncertainty')
            if not goal['checkpoint'] or goal['checkpoint']['run_id'] != run['id']:
                raise GoalError('Review must refer to the current checkpoint execution')
            if type(data.get('passed')) is not bool:
                raise GoalError('passed must be boolean')
            receipt = {'run_id': run['id'], 'goal_revision': goal['revision'], 'passed': data['passed'],
                       'evidence': text(data.get('evidence'), 4000, 'checker evidence'),
                       'actor': 'host_operator', 'kind': 'operator_attestation', 'at': time.time()}
            if data['passed'] and goal['status'] != 'ready_for_review':
                raise GoalError('Goal must be ready_for_review before completion')
            goal.update(verification=receipt, status='complete' if data['passed'] else 'blocked',
                        revision=goal['revision'] + 1)
            self.cancel_queued(goal)
            run.setdefault('reviews', []).append(receipt)
            run['verification'] = 'operator_attested_pass' if data['passed'] else 'operator_attested_fail'
            return {'goal': goal}
        if goal['status'] in ('complete', 'cancelled'):
            raise GoalError('Terminal goals are retained; create a distinct follow-up goal')
        if action == 'resume' and self.unresolved(goal):
            raise GoalError('Inspect and reconcile uncertain runs before resuming')
        goal.update(status={'pause': 'paused', 'resume': 'active', 'cancel': 'cancelled'}[action],
                    revision=goal['revision'] + 1)
        if action != 'resume':
            self.cancel_queued(goal)
        return {'goal': goal}
