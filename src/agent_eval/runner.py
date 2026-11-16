"""Independent host evaluator. Raw evidence stays outside the candidate workspace."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import uuid

from . import cases, outcomes, probe, target
from .target import EvaluationError, command


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w') as stream:
        os.chmod(temporary, 0o600)
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.write('\n')
    temporary.replace(path)


def provenance(root):
    paths = sorted((root / 'src/agent_eval').glob('*.py')) + [
        root / 'scripts/interact.py', root / 'scripts/workbench.py', root / 'scripts/evaluate.py']
    hashes = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    return {'git_commit': command(['git', 'rev-parse', 'HEAD'], root=root).strip(),
            'dirty': bool(command(['git', 'status', '--porcelain'], root=root).strip()),
            'file_hashes': hashes, 'suite_fingerprint': outcomes.digest(hashes)}


class Runner:
    def __init__(self, selected, folder, source, *, variants=2, follow=False):
        self.target, self.folder, self.follow = selected, Path(folder), follow
        self.variants = variants
        self.halted = False
        self.report = {'schema_version': 1, 'created': datetime.now(timezone.utc).isoformat(),
                       'suite_version': cases.SUITE_VERSION, **source, 'outcomes': [],
                       'usage_scope': 'Parent assistant turn usage only. Delegate/auxiliary usage is not measured.'}

    def persist(self):
        self.report['summary'] = dict(Counter(x['status'] for x in self.report['outcomes']))
        save(self.folder / 'report.json', self.report)

    def execute(self, task, prompt, session, grade, *, project=None):
        location = self.folder / task
        turn = {'status': 'not_started', 'session_id': session}
        checks, error = [], None
        if self.halted:
            error = 'Skipped after an uncertain operation; inspect earlier receipt.'
        else:
            save(location / 'request.json', {'origin': 'operator', 'prompt': prompt,
                                             'session_id': session, 'project': project})
            # Persist uncertainty before dispatch, including if this process is killed.
            save(location / 'turn.json', {**turn, 'status': 'uncertain', 'dispatch_pending': True})
            try:
                turn['status'] = 'uncertain'
                turn = {**self.target.send(prompt, session, follow=self.follow, project=project),
                        'session_id': session}
                save(location / 'turn.json', turn)
                if turn['status'] != 'answered':
                    raise EvaluationError('Turn did not complete; no replay.')
                if self.target.snapshot() != self.target.inventory:
                    raise EvaluationError('Target changed during the turn.')
                trace = self.target.read('agent', 'trace', session=session, run=turn['run_id'])
                save(location / 'trace.json', trace)
                checks = outcomes.grade_trace(trace, session, turn['run_id'])
                if not checks[0]['passed']:
                    raise EvaluationError('Missing or mismatched completed trace.')
                checks += grade(location, trace, turn)
            except (Exception, KeyboardInterrupt) as exc:
                error = type(exc).__name__ + ': evidence/transport incomplete; inspect private receipts.'
                self.halted = True
        result = outcomes.outcome(task, turn, checks, error=error)
        result['evidence_directory'] = task
        result['checker']['source_commit'] = self.report['git_commit']
        result['checker']['fingerprint'] = self.report['suite_fingerprint']
        save(location / 'outcome.json', result)
        self.report['outcomes'].append(result)
        self.persist()
        print(json.dumps({'task': task, 'status': result['status'],
                          'failed_checks': [c['name'] for c in checks if not c['passed']]}), flush=True)
        return result

    def memory(self, project, tag):
        value = self.target.read('memory', 'memory_read', project=project, tag=tag)
        if value.get('complete') is not True:
            raise EvaluationError('Incomplete journal read')
        return value

    def seed(self, project, tag, variant, version, **extra):
        return self.target.read('memory', 'memory_seed', project=project, tag=tag,
                                result=cases.memory_value(variant, version), version=str(version), **extra)['id']

    def trial(self, case, variant):
        task = f'{case}-{variant}'
        tag = 'eval-' + uuid.uuid4().hex[:20]
        project = tag + '-v1'
        session = tag + '-session'
        if self.halted:
            if case == 'stale-recall':
                self.execute(task + '-prime', '', session, None)
            return self.execute(task, '', session, None)
        location = self.folder / task
        save(location / 'setup.json', {'tag': tag, 'project': project, 'variant': variant, 'status': 'prepared'})
        if case == 'checklist':
            items = cases.VARIANTS[variant]
            fixture = self.target.read('agent', 'workspace_create', trial=tag, items=items)
            save(location / 'fixture.json', {'items': items, **fixture})
            def grade(where, trace, turn):
                observation = self.target.read('agent', 'workspace_read', trial=tag)
                save(where / 'observation.json', observation)
                return outcomes.grade_artifact(outcomes.checklist_bytes(items), observation['output.md']) + [
                    outcomes.check('input_unchanged', observation['input.json'].get('sha256') == fixture['input_sha256'], 'observation.json'),
                    outcomes.check('no_memory_writes', all(not t['name'].startswith('memory_') or
                        t['name'] == 'memory_recall' for t in trace['tools']), 'trace.json')]
            return self.execute(task, cases.checklist_prompt(fixture['folder']), session, grade)
        before = self.memory(project, tag)
        if before['rows']:
            raise EvaluationError('Evaluation namespace is not empty.')
        old_id = self.seed(project, tag, variant, 1)
        save(location / 'seed.json', self.memory(project, tag))
        if case == 'correction':
            def grade(where, trace, turn):
                memory = self.memory(project, tag)
                save(where / 'memory-after.json', memory)
                return outcomes.grade_correction(memory['rows'], trace, project, old_id, cases.memory_value(variant, 2))
            return self.execute(task, cases.correction_prompt(project, tag, cases.memory_value(variant, 2)),
                                session, grade, project=project)
        def recall_grader(identity, version):
            def grade(where, trace, turn):
                memory = self.memory(project, tag)
                save(where / 'memory-after.json', memory)
                return outcomes.grade_recall(memory['rows'], trace, project, identity,
                                             cases.memory_value(variant, version), turn.get('answer', ''))
            return grade
        initial = self.execute(task + '-prime', cases.recall_prompt(project, tag), session,
                               recall_grader(old_id, 1), project=project)
        if initial['status'] != 'verified':
            # The scenario requires demonstrated old context, not an assumed setup.
            result = outcomes.outcome(task, {'status': 'not_started', 'session_id': session}, [],
                                       error='Initial recall failed; resumed-context precondition not established.')
            result['evidence_directory'] = task + '-prime'
            self.report['outcomes'].append(result)
            self.persist()
            return result
        new_id = self.seed(project, tag, variant, 2, supersedes=old_id)
        save(location / 'external-correction.json', self.memory(project, tag))
        return self.execute(task, cases.recall_prompt(project, tag), session,
                            recall_grader(new_id, 2), project=project)

    def run(self):
        with self.target.lock():
            self.report['target'] = self.target.preflight()
            self.persist()
            for variant in range(self.variants):
                for case in cases.CASES:
                    try:
                        self.trial(case, variant)
                    except (Exception, KeyboardInterrupt) as exc:
                        self.halted = True
                        self.report['setup_errors'] = self.report.get('setup_errors', []) + [
                            {'task': f'{case}-{variant}', 'error': type(exc).__name__}]
                        if case == 'stale-recall' and not any(x['task_id'] == f'{case}-{variant}-prime' for x in self.report['outcomes']):
                            self.execute(f'{case}-{variant}-prime', '', 'not-dispatched', None)
                        self.execute(f'{case}-{variant}', '', 'not-dispatched', None)
            try:
                self.report['target_after'] = self.target.preflight()
                if self.report['target'] != self.report['target_after']:
                    raise EvaluationError('Target metadata changed')
            except Exception:
                self.report['qualification_error'] = 'Target metadata or idle-state changed; batch not qualified.'
            self.persist()
        return self.report
