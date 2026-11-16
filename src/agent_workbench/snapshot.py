"""Bounded views of existing state. Never call models or mutate the stores."""
import json
import os
import re
import socket
import sqlite3
import time
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
SENSITIVE = re.compile(r'^(?:.*_)?(?:api_key|token|password|secret|authorization|cookie)$', re.I)
ANSI = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f]')


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError('Invalid identifier')
    return value


def read_json(path, fallback=None):
    try:
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            return fallback
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def jsonl(path, budget=2_000_000):
    if path.is_symlink() or path.parent.is_symlink():
        return {}, [], True
    try:
        with path.open('rb') as f:
            try:
                header = json.loads(f.readline(8192))
            except ValueError:
                header = {}
            size = f.seek(0, 2)
            f.seek(max(0, size-budget))
            if size > budget:
                f.readline()
            lines = f.read(budget).decode('utf-8', errors='replace').splitlines()
        events = []
        for line in lines:
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    events.append(value)
            except ValueError:
                pass  # A running writer can leave its final line incomplete.
        return header if isinstance(header, dict) else {}, events, size > budget
    except OSError:
        return {}, [], False


class Reader:
    def __init__(self, agent='/agent-data', memory='/memory-data', dream='/dream-data', workspace='/workspace'):
        self.agent, self.memory, self.dream, self.workspace = map(Path, (agent, memory, dream, workspace))
        self.secrets = set()
        self.reload_secrets()

    def reload_secrets(self):
        def walk(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if SENSITIVE.match(key) and isinstance(item, str) and len(item) >= 8:
                        self.secrets.add(item)
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
        walk(dict(os.environ))
        walk(read_json(self.agent/'config.json', {}))
        walk(read_json(self.memory/'config.json', {}))

    def clean(self, value):
        if isinstance(value, dict):
            return {k: '[REDACTED]' if SENSITIVE.match(k) else self.clean(v)
                    for k, v in value.items() if k not in ('thinking', 'reasoning_content', 'thinkingSignature')}
        if isinstance(value, list):
            return [self.clean(v) for v in value]
        if isinstance(value, str):
            for secret in sorted(self.secrets, key=len, reverse=True):
                value = value.replace(secret, '[REDACTED]')
            value = re.sub(r'(?i)(Bearer\s+)\S+', r'\1[REDACTED]', value)
            return ANSI.sub('', value)
        return value

    def text(self, value, limit=1600):
        value = self.clean(value)
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return text[:limit] + (' … [truncated]' if len(text) > limit else '')

    @staticmethod
    def message_text(message):
        content = message.get('content', [])
        if isinstance(content, str):
            return content
        return '\n'.join(p.get('text', '') for p in content if isinstance(p, dict) and p.get('type') == 'text')

    def sessions(self, selected):
        files = sorted((self.agent/'sessions').glob('**/*.jsonl'), key=lambda p:p.stat().st_mtime, reverse=True)
        rows, messages, truncated = [], [], False
        for path in files[:100]:
            if path.is_symlink():
                continue
            try:
                with path.open() as f:
                    head = json.loads(f.readline(8192))
            except (OSError, ValueError):
                continue
            if not isinstance(head, dict) or head.get('type') != 'session':
                continue
            rows.append({'id':head.get('id'), 'modified':path.stat().st_mtime, 'bytes':path.stat().st_size})
            if head.get('id') == selected and not messages:
                _, events, truncated = jsonl(path)
                for event in events:
                    msg = event.get('message', {})
                    if event.get('type') == 'message' and msg.get('role') in ('user', 'assistant'):
                        text = self.message_text(msg)
                        if text.strip():
                            messages.append({'role':msg['role'], 'text':self.text(text, 16000),
                                             'timestamp':event.get('timestamp')})
        return rows[:30], messages[-60:], truncated

    def run(self, path, budget=2_000_000):
        header, events, truncated = jsonl(path, budget)
        timeline, tools, usage = [], {}, {'input':0, 'output':0, 'cacheRead':0, 'cacheWrite':0, 'reasoning':0}
        state, last_stop = 'unsettled', None
        for event in events:
            kind = event.get('type')
            if kind == 'tool_execution_start':
                item = {'kind':'tool', 'id':event.get('toolCallId'), 'name':event.get('toolName'),
                        'state':'started', 'args':self.text(event.get('args', {}), 8000), 'result':''}
                tools[event.get('toolCallId')] = item
                timeline.append(item)
            elif kind in ('tool_execution_update', 'tool_execution_end'):
                identity = event.get('toolCallId')
                item = tools.get(identity)
                if item is None:
                    item = {'kind':'tool', 'id':identity, 'name':event.get('toolName'), 'args':'[outside retained trace]'}
                    timeline.append(item); tools[identity] = item
                result = event.get('result', event.get('partialResult', {}))
                item['result'] = self.text(result, 12000)
                item['state'] = ('error' if event.get('isError') else 'ok') if kind.endswith('_end') else 'streaming'
                item['duration_ms'] = event.get('durationMs')
            elif kind == 'message_end' and event.get('message', {}).get('role') == 'assistant':
                msg = event['message']; last_stop = msg.get('stopReason')
                text = self.message_text(msg)
                if text.strip():
                    timeline.append({'kind':'assistant', 'state':last_stop, 'text':self.text(text, 8000)})
                for key in usage:
                    usage[key] += msg.get('usage', {}).get(key, 0) or 0
            elif kind == 'agent_settled':
                state = 'aborted' if event.get('aborted') else 'settled'
        if last_stop in ('error', 'aborted'):
            state = last_stop
        try:
            updated = path.stat().st_mtime
        except OSError:
            updated = 0
        stderr = ''
        err = path.with_name('stderr.log')
        if budget > 65536 and err.exists() and not err.is_symlink():
            try:
                with err.open('rb') as f:
                    f.seek(max(0, f.seek(0, 2)-8000))
                    stderr = self.text(f.read(8000).decode(errors='replace'), 8000)
            except OSError:
                pass
        return {'id':path.parent.name, 'session_id':header.get('id'), 'updated':updated, 'state':state,
                'last_stop':last_stop, 'timeline':timeline[-100:], 'usage':usage, 'truncated':truncated,
                'tools':len(tools), 'tool_errors':sum(x.get('state')=='error' for x in tools.values()),
                'stderr':stderr,
                'cost':None, 'cost_note':'Provider pricing is not configured; zero is not an estimate.'}

    def runs(self, session, selected):
        files = sorted((self.agent/'runs').glob('*/events.jsonl'), key=lambda p:p.stat().st_mtime, reverse=True)
        rows, chosen = [], None
        for path in files[:40]:
            if path.is_symlink() or path.parent.is_symlink():
                continue
            summary = self.run(path, budget=65536)
            rows.append({k:v for k,v in summary.items() if k != 'timeline'})
            if chosen is None and ((selected == 'latest' and summary['session_id'] == session) or path.parent.name == selected):
                chosen = path
        return rows[:30], self.run(chosen) if chosen else None

    def memories(self, project):
        path = self.memory/'memory.sqlite3'
        if not path.exists():
            return {'error':'Journal not available', 'items':[], 'projects':[], 'projections':[]}
        try:
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
                db.row_factory = sqlite3.Row
                db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN')
                projects = [dict(r) for r in db.execute('SELECT project,COUNT(*) count FROM experiences WHERE active=1 GROUP BY project')]
                rows = db.execute('SELECT id,payload,created,lifecycle,generation FROM experiences WHERE project=? ORDER BY created DESC LIMIT 30', (project,)).fetchall()
                items = [{**dict(r), 'payload':json.loads(r['payload'])} for r in rows]
                jobs = [dict(r) for r in db.execute('SELECT target,status,COUNT(*) count FROM outbox GROUP BY target,status')]
                failures = [dict(r) for r in db.execute("SELECT experience_id,target,status,attempts,error FROM outbox WHERE error IS NOT NULL ORDER BY id DESC LIMIT 8")]
            return self.clean({'items':items, 'projects':projects, 'projections':jobs, 'projection_errors':failures})
        except (sqlite3.Error, ValueError):
            # WAL readers need existing -shm/-wal files on a read-only mount.
            # Never use immutable=1 on this live store: it can miss committed WAL data.
            return self.memory_catalog(project)

    def memory_catalog(self, project):
        """Existing catalog/health operations are read-only and do not run models."""
        token = read_json(self.agent/'config.json', {}).get('memory', {}).get('token', '')
        def fetch(route, body=None):
            req = Request('http://memory:7431'+route,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
            with urlopen(req,timeout=2) as response:
                return json.load(response)
        try:
            items = []
            for archived in (False, True):
                items.extend(fetch('/v1/catalog', {'project':project,'limit':30,'archived':archived})['items'])
            return self.clean({'items':sorted(items,key=lambda x:x['created'],reverse=True)[:30],
                               'projects':[], 'projections':fetch('/healthz')['projections'],
                               'note':'Catalog view: active and archived entries. Superseded entries and project totals require direct journal access.'})
        except Exception as error:
            return {'error':type(error).__name__, 'items':[], 'projects':[], 'projections':[]}

    def tasks(self):
        state = read_json(self.dream/'tasks.json', {})
        runs = state.get('runs', [])[-20:][::-1]
        return self.clean({'jobs':list(state.get('jobs', {}).values()),
                          'runs':[{k:v for k,v in r.items() if k != 'prompt'} for r in runs],
                          'goals':[{k:v for k,v in g.items() if k != 'checkpoints'}
                                   for g in state.get('goals', {}).values()],
                          'inbox':[n for n in state.get('notices', {}).values()
                                   if n['delivery']['status'] in ('available','acknowledged')]})

    def reflection(self):
        directory = self.dream/'dreaming'
        files = sorted(directory.glob('run-*.json'), key=lambda p:p.stat().st_mtime, reverse=True)[:6]
        return self.clean({'config':read_json(directory/'config.json', {}),
                           'profile':read_json(directory/'profile.json', {'items':[]}),
                           'runs':[read_json(p, {}) for p in files]})

    def health(self):
        config = read_json(self.agent/'config.json', {})
        def probe(name, url):
            started = time.monotonic()
            try:
                if name == 'knowledge':
                    with socket.create_connection(('knowledge',8766),timeout=1):
                        pass
                else:
                    headers = {'Authorization':'Bearer '+config.get('memory',{}).get('token','')} if name=='memory' else {}
                    with urlopen(Request(url,headers=headers),timeout=1) as response:
                        response.read(8192)
                return {'name':name,'state':'reachable','ms':round((time.monotonic()-started)*1000)}
            except Exception as error:
                return {'name':name,'state':'unavailable','error':type(error).__name__}
        checks = [('agent','http://agent:8787/healthz'),('memory','http://memory:7431/healthz'),
                  ('dreamer','http://dreamer:7432/healthz'),('knowledge',None)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(lambda pair:probe(*pair), checks))

    def snapshot(self, session='sandbox', project='default', run='latest'):
        for value in (session, project, run):
            identifier(value)
        self.reload_secrets()
        sessions, messages, limited = self.sessions(session)
        runs, trace = self.runs(session, run)
        config = read_json(self.agent/'config.json', {})
        return self.clean({'generated':time.time(), 'selection':{'session':session,'project':project,'run':run},
                          'model':config.get('model',{}).get('id','unknown'),
                          'sessions':sessions, 'messages':messages, 'conversation_truncated':limited,
                          'runs':runs, 'trace':trace, 'memory':self.memories(project),
                          'tasks':self.tasks(), 'reflection':self.reflection(), 'health':self.health(),
                          'notice':'Observable assistant text and tool evidence. Hidden reasoning is not exposed. Settled/completed does not verify the requested outcome.'})
