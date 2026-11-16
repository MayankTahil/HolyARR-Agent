#!/usr/bin/env python3
"""Switch the conversational model on the existing gateway with a guarded restart."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import re
import select
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = 'private/compose.backend.json'
MARKER = 'x-agent-backend'
FIELDS = ('LLM_MODEL', 'LLM_THINKING', 'LLM_REASONING', 'LLM_COMPAT_JSON',
          'LLM_CONTEXT_WINDOW', 'LLM_MAX_TOKENS')

# This process holds the same lock as API, ask and interactive chat until the
# container stops or the host closes stdin. A prior turn is never terminated.
GUARD = '''import fcntl,hashlib,json,os,sys,time
from pathlib import Path
root=Path(os.environ.get('PI_OS_ADMIN_HOME','/data'))
expected=json.loads(sys.stdin.readline());deadline=time.monotonic()+float(sys.argv[1]);locks=[]
for path in (root/'turn.lock',root/'delegation-runs/.active.lock'):
 path.parent.mkdir(parents=True,exist_ok=True)
 f=path.open('a');locks.append(f)
 while True:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);break
  except BlockingIOError:
   if time.monotonic()>=deadline:print(json.dumps({'error':'busy'}),flush=True);sys.exit(1)
   time.sleep(.2)
def digest(raw):return hashlib.sha256(raw).hexdigest()
sessions={};preserved=True
for p in (root/'sessions').glob('*.jsonl'):
 raw=p.read_bytes();name=str(p.relative_to(root));sessions[name]={'bytes':len(raw),'sha256':digest(raw)}
 old=expected.get('sessions',{}).get(name)
 if old and digest(raw[:old['bytes']])!=old['sha256']:preserved=False
preserved=preserved and set(expected.get('sessions',{}))<=set(sessions)
print(json.dumps({'identity':digest((root/'identity.md').read_bytes()),
 'sessions':sessions,'history_preserved':preserved}),flush=True)
sys.stdin.read(1)
'''

REMOTE = '''import json,os,sys,urllib.request
from urllib.parse import urlparse
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
data=json.load(sys.stdin);base=os.environ['LLM_BASE_URL'].rstrip('/')
url=urlparse(base)
assert url.scheme in ('http','https') and url.hostname and not url.username and not url.query
headers={'Authorization':'Bearer '+os.environ.get('LLM_API_KEY',''),'Content-Type':'application/json'}
if data['action']=='models':path='/models';body=None
else:
 path='/chat/completions';p=data['profile'];compat=json.loads(p['LLM_COMPAT_JSON'])
 body={'model':p['LLM_MODEL'],'messages':[{'role':'user','content':'Reply with the single word READY.'}],
       compat.get('maxTokensField','max_tokens'):min(int(p['LLM_MAX_TOKENS']),1024),'stream':False}
 if compat.get('chatTemplateKwargs') is not None:body['chat_template_kwargs']=compat['chatTemplateKwargs']
 body=json.dumps(body).encode()
try:
 with urllib.request.build_opener(NoRedirect()).open(urllib.request.Request(base+path,data=body,headers=headers),timeout=45) as r:
  raw=r.read(8*1024*1024+1);assert len(raw)<=8*1024*1024;result=json.loads(raw)
 if data['action']=='models':print(json.dumps({'models':sorted(x['id'] for x in result['data'])}))
 else:
  choice=result['choices'][0];answer=choice['message'].get('content')
  assert isinstance(answer,str) and answer.strip() and choice.get('finish_reason')=='stop'
  print(json.dumps({'ok':True,'reported_model':result.get('model')}))
except Exception as error:
 print(json.dumps({'ok':False,'error':type(error).__name__,'http_status':getattr(error,'code',None)}));sys.exit(1)
'''


class SwitchError(Exception):
    pass


def private_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('wb') as stream:
        os.chmod(temp, 0o600)
        stream.write(data)
    temp.replace(path)


def profile(values):
    """Require deliberate model compatibility, including its thinking setting."""
    if not isinstance(values, dict) or set(values) != set(FIELDS):
        raise SwitchError('Profile must contain exactly: ' + ', '.join(FIELDS))
    result = dict(values)
    model = result['LLM_MODEL']
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:@+-]{0,255}', model):
        raise SwitchError('Use an exact model ID without credentials, whitespace or shell syntax.')
    if result['LLM_THINKING'] not in ('off', 'minimal', 'low', 'medium', 'high', 'xhigh'):
        raise SwitchError('Invalid thinking level.')
    if result['LLM_REASONING'] not in ('true', 'false'):
        raise SwitchError('LLM_REASONING must be the string true or false.')
    compat = result['LLM_COMPAT_JSON']
    if isinstance(compat, str):
        try: compat = json.loads(compat)
        except ValueError: raise SwitchError('Invalid compatibility JSON.') from None
    if not isinstance(compat, dict): raise SwitchError('Compatibility must be a JSON object.')
    result['LLM_COMPAT_JSON'] = json.dumps(compat, separators=(',', ':'), sort_keys=True)
    try:
        context, output = int(result['LLM_CONTEXT_WINDOW']), int(result['LLM_MAX_TOKENS'])
    except (TypeError, ValueError): raise SwitchError('Context and output limits must be integers.') from None
    if not 1024 <= context <= 2000000 or not 128 <= output < context:
        raise SwitchError('Invalid context/output limits.')
    result.update(LLM_CONTEXT_WINDOW=str(context), LLM_MAX_TOKENS=str(output))
    return result


def dotenv_with_overlay(original, files, root):
    # Use literal paths, not interpolation or shell evaluation. Keep every other
    # setting byte-for-byte, including comments and credentials.
    paths = [str(p.relative_to(root)) if p.is_relative_to(root) else str(p) for p in files]
    if OVERLAY not in paths: paths.append(OVERLAY)
    value = ':'.join(paths)
    if any(c in value for c in "'\n\r") or any(':' in p for p in paths):
        raise SwitchError('Compose paths contain unsupported delimiters.')
    lines = original.decode().splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if re.match(r'^\s*(?:export\s+)?COMPOSE_FILE\s*=', line)]
    if len(matches) > 1: raise SwitchError('Resolve duplicate COMPOSE_FILE assignments first.')
    line = "COMPOSE_FILE='" + value + "'\n"
    if matches: lines[matches[0]] = line
    else:
        if lines and not lines[-1].endswith('\n'): lines[-1] += '\n'
        lines.append(line)
    return ''.join(lines).encode()


class Backend:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve()

    def run(self, args, *, data=None, timeout=90):
        try:
            result = subprocess.run(args, cwd=self.root, input=data, text=True,
                                    capture_output=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            raise SwitchError('Docker operation failed or timed out; inspect state before retrying.') from None
        if result.returncode:
            # Docker/Compose diagnostics can contain expanded secrets.
            raise SwitchError('Docker operation failed; no automatic retry. Inspect the selected stack.')
        return result.stdout

    def compose(self, *args, files=None):
        prefix = ['docker', 'compose']
        if files:
            for path in files: prefix += ['-f', str(path)]
        return self.run(prefix + list(args))

    def inspect(self):
        ids = self.compose('ps', '--all', '-q', 'agent').split()
        if len(ids) != 1: raise SwitchError('Expected one existing agent container in this installation.')
        return json.loads(self.run(['docker', 'inspect', ids[0]]))[0]

    def inventory(self):
        ids = self.compose('ps', '--all', '-q').split()
        items = json.loads(self.run(['docker', 'inspect', *ids]))
        return {x['Config']['Labels']['com.docker.compose.service']:x['Id'] for x in items
                if not x['Config']['Labels'].get('com.docker.compose.oneoff', '').lower() == 'true'}

    def current(self):
        item = self.inspect()
        if not item['State']['Running'] or item['State'].get('Health', {}).get('Status') != 'healthy':
            raise SwitchError('Agent must be running and healthy; recover the installation first.')
        values = dict(x.split('=', 1) for x in item['Config']['Env'])
        return item, profile({key:values[key] for key in FIELDS})

    def remote(self, action, candidate=None):
        started = time.monotonic()
        result = json.loads(self.run(['docker', 'compose', 'exec', '-T', 'agent', 'python3', '-c', REMOTE],
                                     data=json.dumps({'action':action, 'profile':candidate}), timeout=55))
        result['seconds'] = round(time.monotonic() - started, 3)
        return result

    @contextmanager
    def guard(self, wait, expected=None):
        child = subprocess.Popen(['docker', 'compose', 'exec', '-T', 'agent', 'python3', '-c', GUARD, str(wait)],
                                 cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True)
        try:
            child.stdin.write(json.dumps(expected or {})+'\n'); child.stdin.flush()
            if not select.select([child.stdout], [], [], wait + 10)[0]:
                raise SwitchError('Timed out acquiring the turn lock; no switch applied.')
            line = child.stdout.readline()
            state = json.loads(line) if line else {}
            if not state.get('identity') or 'error' in state:
                raise SwitchError('Agent is busy or the guard failed; no switch applied. Close an idle native chat first.')
            yield state, child
        finally:
            child.stdin.close()
            try: child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
            child.stdout.close()

    def switch(self, candidate, wait=30):
        candidate = profile(candidate)
        private = self.root / 'private'
        private.mkdir(exist_ok=True, mode=0o700)
        with (private / 'backend-switch.lock').open('a') as host_lock:
            try: fcntl.flock(host_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: raise SwitchError('Another backend switch is active.') from None
            return self._switch(candidate, wait)

    def _switch(self, candidate, wait):
        if os.environ.get('COMPOSE_FILE') or os.environ.get('COMPOSE_PROJECT_NAME'):
            raise SwitchError('Run from the selected checkout using its .env; unset shell Compose overrides first.')
        item, previous = self.current()
        config = json.loads(self.compose('config', '--format', 'json'))
        configured_hash = self.compose('config', '--hash', 'agent').split()[-1]
        if configured_hash != item['Config']['Labels'].get('com.docker.compose.config-hash'):
            raise SwitchError('Compose settings differ from the running container; resolve existing drift first.')
        agent = config['services']['agent']
        env = dict(x.split('=', 1) for x in item['Config']['Env'])
        if any(env.get(k) != v for k, v in agent['environment'].items()):
            raise SwitchError('Compose environment differs from the running agent; resolve existing drift first.')
        image = json.loads(self.run(['docker', 'image', 'inspect', agent['image']]))[0]['Id']
        if image != item['Image']:
            raise SwitchError('Configured image differs from the running image; deploy code separately first.')
        if candidate == previous:
            return {'status':'unchanged', 'model':previous['LLM_MODEL'], 'container_id':item['Id']}
        labels = item['Config']['Labels']
        if Path(labels['com.docker.compose.project.working_dir']).resolve() != self.root:
            raise SwitchError('Running container belongs to another checkout.')
        files = [Path(p) for p in labels['com.docker.compose.project.config_files'].split(',')]
        overlay = self.root / OVERLAY
        if overlay in files and files[-1] != overlay:
            raise SwitchError('Backend override must be last in the Compose file list.')
        if overlay.exists() and json.loads(overlay.read_text()).get(MARKER) != 1:
            raise SwitchError('Backend override is not managed by this helper; inspect it before replacing.')
        probe = self.remote('check', candidate)
        folder = self.root / 'private/backend-switches' / uuid.uuid4().hex
        folder.mkdir(parents=True, mode=0o700)
        original = (self.root / '.env').read_bytes()
        original_overlay = overlay.read_bytes() if overlay.exists() else None
        private_write(folder / 'env.before', original)
        if original_overlay is not None: private_write(folder / 'compose.backend.before.json', original_overlay)
        private_write(folder / 'previous-profile.json', (json.dumps(previous, indent=2)+'\n').encode())
        staged = folder / 'candidate.json'
        content = (json.dumps({MARKER:1, 'services':{'agent':{'environment':candidate}}}, indent=2)+'\n').encode()
        private_write(staged, content)
        active_files = [p for p in files if p != overlay]
        resolved = json.loads(self.compose('config', '--format', 'json', files=active_files + [staged]))
        expected = deepcopy(config)
        expected['services']['agent']['environment'].update(candidate)
        for value in (resolved, expected): value.pop(MARKER, None)
        if resolved != expected:
            raise SwitchError('Candidate changes more than agent model settings; no switch applied.')
        updated = dotenv_with_overlay(original, active_files, self.root)
        receipt = {'status':'prepared', 'previous':previous, 'requested':candidate,
                   'probe':probe, 'backup_directory':str(folder)}
        def save(): private_write(folder / 'receipt.json', (json.dumps(receipt, indent=2)+'\n').encode())
        save()
        applied = False
        try:
            with self.guard(wait) as (state, child):
                if self.inspect()['Id'] != item['Id'] or child.poll() is not None:
                    raise SwitchError('Container changed or idle guard was lost; no switch applied.')
                if (self.root / '.env').read_bytes() != original or (overlay.read_bytes() if overlay.exists() else None) != original_overlay:
                    raise SwitchError('Configuration changed concurrently; no switch applied.')
                receipt.update(before=state, containers_before=self.inventory())
                receipt['status'] = 'applying'; save()
                applied = True
                private_write(overlay, content)
                private_write(self.root / '.env', updated)
                if child.poll() is not None:
                    raise SwitchError('Idle guard was lost before recreation; inspect the saved configuration.')
                self.compose('up', '-d', '--no-deps', '--no-build', '--pull', 'never',
                             '--wait', '--wait-timeout', '60', 'agent')
            new, actual = self.current()
            if actual != candidate: raise SwitchError('Running backend does not match the requested profile.')
            # A separate short lock also keeps the state comparison internally consistent.
            with self.guard(wait, state) as (after, _):
                if after['identity'] != state['identity'] or not after['history_preserved']:
                    raise SwitchError('Identity or an existing conversation changed; inspect retained state.')
            others = self.inventory()
            if any(others.get(k) != v for k,v in receipt['containers_before'].items() if k != 'agent'):
                raise SwitchError('Another service container changed; inspect the deployment.')
            receipt.update(status='switched', container_id=new['Id'], after=after)
            save()
            return {'status':'switched', 'model':actual['LLM_MODEL'], 'receipt':str(folder/'receipt.json')}
        except BaseException as error:
            receipt.update(status='needs_review' if applied else 'not_applied', error=type(error).__name__)
            save()
            raise SwitchError('Switch '+receipt['status']+'. Inspect '+str(folder/'receipt.json')+
                              '; no automatic rollback or request replay.') from None


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['status', 'models', 'check', 'switch'])
    parser.add_argument('profile', nargs='?', type=Path)
    parser.add_argument('--filter', default='', help='model catalog substring')
    parser.add_argument('--wait-idle', type=int, default=30)
    args = parser.parse_args()
    if not 0 <= args.wait_idle <= 300: parser.error('--wait-idle must be 0–300 seconds')
    if args.action in ('check','switch') and not args.profile: parser.error('A profile JSON file is required.')
    backend = Backend()
    try:
        if args.action == 'status':
            item, current = backend.current()
            result = {'profile':current, 'container_id':item['Id'], 'health':'healthy'}
        elif args.action == 'models':
            result = {'models':[x for x in backend.remote('models')['models'] if args.filter.lower() in x.lower()]}
        else:
            candidate = profile(json.loads(args.profile.read_text()))
            result = backend.remote('check', candidate) if args.action == 'check' else backend.switch(candidate, args.wait_idle)
    except (SwitchError, OSError, ValueError, KeyError) as error:
        message = str(error) if isinstance(error, SwitchError) else 'Invalid profile/configuration or inaccessible installation.'
        parser.exit(1, message+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
