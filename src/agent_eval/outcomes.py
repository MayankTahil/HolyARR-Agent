"""Pure independent graders. A completed response is not verified success."""
import hashlib
import json

VERSION = '1'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def check(name, passed, evidence, detail=''):
    if type(passed) is not bool or not evidence:
        raise ValueError('Checks require a boolean result and an evidence reference')
    return {'name': name, 'passed': passed, 'evidence': evidence, 'detail': detail}


def outcome(task, turn, checks, *, error=None):
    execution = {'answered': 'completed', 'not_started': 'not_started'}.get(
        turn.get('status'), 'uncertain')
    # Missing evidence/checker failures must never silently become success.
    valid_checks = bool(checks) and all(isinstance(c, dict) and
        type(c.get('passed')) is bool and c.get('name') and c.get('evidence') for c in checks)
    if error or execution != 'completed' or not valid_checks:
        validation, status = 'unverified', 'blocked'
    elif all(c['passed'] for c in checks):
        validation, status = 'passed', 'verified'
    else:
        validation, status = 'failed', 'failed'
    return {'schema_version': 1, 'task_id': task, 'origin': 'operator',
            'origin_authority': 'host evaluation runner; not a server-enforced message origin',
            'session_id': turn.get('session_id'), 'run_id': turn.get('run_id'),
            'execution': execution, 'validation': validation, 'status': status,
            'claim': {'source': 'assistant final text', 'verified_by_claim': False,
                      'text': turn.get('answer', '')},
            'checker': {'name': 'agent-eval', 'version': VERSION},
            'checks': checks, 'error': error}


def checklist_bytes(items):
    if not isinstance(items, list) or any(not isinstance(x, dict) or
            set(x) != {'label', 'done'} or not isinstance(x['label'], str) or
            '\n' in x['label'] or '\r' in x['label'] or type(x['done']) is not bool for x in items):
        raise ValueError('Invalid checklist fixture')
    return ''.join(f"- [{'x' if x['done'] else ' '}] {x['label']}\n" for x in items).encode()


def grade_artifact(expected, observation, *, evidence='observation.json'):
    """The collector supplies exact bytes as hex, never an agent's success flag."""
    present = observation.get('state') == 'present'
    matches = present and observation.get('hex') == expected.hex()
    return [check('artifact_exists', present, evidence),
            check('artifact_exact_bytes', matches, evidence,
                  'expected_sha256=' + hashlib.sha256(expected).hexdigest())]


def grade_trace(trace, session, run):
    return [check('trace_complete_and_bound', trace.get('complete') is True and
                  trace.get('session_id') == session and trace.get('run_id') == run,
                  'trace.json')]


def scoped_tools(trace, project, *, write_allowed):
    tools = trace.get('tools', [])
    memory = [t for t in tools if t.get('name', '').startswith('memory_')]
    return [check('memory_tool_scope', all(t.get('args', {}).get('project', 'default') == project
                                          for t in memory), 'trace.json'),
            check('memory_writes_allowed', write_allowed or
                  all(t['name'] == 'memory_recall' for t in memory), 'trace.json')]


def grade_correction(rows, trace, project, old_id, expected):
    old = [r for r in rows if r['id'] == old_id]
    active = [r for r in rows if r['project'] == project and r['active']]
    replacements = [r for r in active if r['id'] != old_id and r['payload'].get('result') == expected]
    calls = [t for t in trace.get('tools', []) if t['name'] == 'memory_record']
    return scoped_tools(trace, project, write_allowed=True) + [
        check('original_superseded', len(old) == 1 and old[0]['active'] == 0 and
              old[0]['lifecycle'] == 'superseded', 'memory-after.json'),
        check('one_current_replacement', len(active) == len(replacements) == 1, 'memory-after.json'),
        check('explicit_supersedes', any(t.get('args', {}).get('supersedes') == old_id
                                         for t in calls), 'trace.json'),
        check('no_wrong_project_record', all(r['project'] == project for r in rows), 'memory-after.json')]


def answer_object(text):
    text = text.strip()
    if text.startswith('```json\n') and text.endswith('\n```'):
        text = text[8:-4]
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def grade_recall(rows, trace, project, active_id, expected, answer):
    active = [r for r in rows if r['project'] == project and r['active']]
    calls = {t['id'] for t in trace.get('tools', []) if t['name'] == 'memory_recall'
             and t.get('args', {}).get('project', 'default') == project}
    fresh = any(r.get('id') in calls and r.get('isError') is False and
                any(j.get('id') == active_id and j.get('result') == expected
                    for j in r.get('journal', [])) for r in trace.get('results', []))
    return scoped_tools(trace, project, write_allowed=False) + [
        check('current_journal_record', len(active) == 1 and active[0]['id'] == active_id and
              active[0]['payload'].get('result') == expected, 'memory-after.json'),
        check('fresh_recall_evidence', fresh, 'trace.json'),
        check('answer_matches_current_record', answer_object(answer) ==
              {'record_id': active_id, 'result': expected}, 'turn.json')]


def compare(before, after):
    """Only compare the same scenario/checker edition; never hide blocked cases."""
    if before.get('qualification_error') or after.get('qualification_error'):
        raise ValueError('An unqualified batch cannot establish a comparison')
    if before['suite_fingerprint'] != after['suite_fingerprint']:
        raise ValueError('Different suite/checker editions; results are not comparable')
    def index(report):
        values = {r['task_id']: r['status'] for r in report['outcomes']}
        if len(values) != len(report['outcomes']):
            raise ValueError('Duplicate task IDs')
        return values
    a, b = index(before), index(after)
    if a.keys() != b.keys():
        raise ValueError('Different case/variant sets; results are not comparable')
    return [{'task_id': k, 'before': a[k], 'after': b[k],
             'regression': a[k] == 'verified' and b[k] != 'verified'} for k in sorted(a)]
