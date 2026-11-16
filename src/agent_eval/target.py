"""Explicit Docker target selection; no lifecycle operations or automatic retries."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlparse

from . import probe

CORE = {'agent', 'memory', 'neo4j', 'knowledge', 'dreamer'}


class EvaluationError(Exception):
    pass


def command(args, *, root, data=None, timeout=90):
    try:
        result = subprocess.run(args, cwd=root, input=data, text=True,
                                capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise EvaluationError('Operation failed or timed out; inspect private receipts before retrying.') from None
    if result.returncode:
        # Docker diagnostics may contain expanded environment secrets.
        raise EvaluationError('Operation failed; no automatic retry. Inspect the selected stack.')
    return result.stdout


def validate_inventory(items, root, project, port):
    inventory = {}
    for item in items:
        labels = item['labels']
        if labels.get('com.docker.compose.oneoff', '').lower() == 'true':
            continue
        if labels.get('com.docker.compose.project') != project or Path(
                labels.get('com.docker.compose.project.working_dir', '/')).resolve() != root:
            raise EvaluationError('Container ownership does not match the explicit root/project.')
        service = labels.get('com.docker.compose.service')
        if service in inventory:
            raise EvaluationError('Expected one container per service.')
        inventory[service] = item
    if not CORE <= inventory.keys():
        raise EvaluationError('Missing core services.')
    for service in CORE:
        state = inventory[service]['state']
        if not state['Running'] or state.get('Health', {}).get('Status') != 'healthy':
            raise EvaluationError('Core services must be running and healthy.')
    bindings = inventory['agent']['ports'].get('8787/tcp') or []
    if bindings != [{'HostIp': '127.0.0.1', 'HostPort': port}]:
        raise EvaluationError('Agent endpoint does not match the selected loopback port.')
    # Only return allowlisted provenance; no environment, mount contents or labels.
    return {s: {k: v[k] for k in ('id', 'image')} | {'started': v['state']['StartedAt']}
            for s, v in inventory.items()}


class DockerTarget:
    def __init__(self, root, project, client):
        self.root, self.project, self.client = Path(root).resolve(), probe.identifier(project), client
        if any(os.environ.get(k) for k in ('COMPOSE_FILE', 'COMPOSE_PROJECT_NAME', 'COMPOSE_ENV_FILES')):
            raise EvaluationError('Unset inherited Compose overrides; select the installation explicitly.')
        self.url, _ = client.connection(self.root, use_environment=False)
        self.inventory = None

    def snapshot(self):
        ids = command(['docker', 'compose', 'ps', '--all', '-q'], root=self.root).split()
        if not ids:
            raise EvaluationError('Selected installation is not running.')
        fmt = ('{"id":{{json .Id}},"image":{{json .Image}},"state":{{json .State}},'
               '"labels":{{json .Config.Labels}},"ports":{{json .NetworkSettings.Ports}}}')
        raw = command(['docker', 'inspect', '--format', fmt, *ids], root=self.root)
        return validate_inventory([json.loads(line) for line in raw.splitlines()], self.root,
                                  self.project, str(urlparse(self.url).port))

    def read(self, service, action, **data):
        if service not in ('agent', 'memory') or self.inventory is None:
            raise EvaluationError('A validated target is required.')
        raw = command(['docker', 'exec', '-i', self.inventory[service]['id'],
                       'python3', '-c', Path(probe.__file__).read_text()], root=self.root,
                      data=json.dumps({'action': action, **data}), timeout=90)
        return json.loads(raw)

    def preflight(self):
        inventory = self.snapshot()
        if self.inventory is not None and self.inventory != inventory:
            raise EvaluationError('Containers changed during evaluation; stop and inspect receipts.')
        self.inventory = inventory
        metadata = self.read('agent', 'metadata')
        if metadata['reflection_enabled'] or metadata['reflection_active'] or metadata['tasks_active'] or metadata['enabled_tasks']:
            raise EvaluationError('Pause reflection and scheduled work before evaluating this sandbox.')
        metadata['containers'] = inventory
        metadata['auxiliary_model'] = self.read('memory', 'model')
        metadata['root'], metadata['project'] = str(self.root), self.project
        metadata['runtime_git_head'] = command(['git', 'rev-parse', 'HEAD'], root=self.root).strip()
        return metadata

    def send(self, prompt, session, *, follow=False, project=None):
        # Recheck immediately before each turn; an API 409 is never replayed.
        self.preflight()
        return self.client.send(prompt, session, root=self.root, follow=follow,
                                project=project, use_environment=False)

    @contextmanager
    def lock(self):
        parent = self.root / 'private'
        parent.mkdir(exist_ok=True, mode=0o700)
        with (parent / 'evaluation.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise EvaluationError('Another evaluator owns this target.') from None
            yield
