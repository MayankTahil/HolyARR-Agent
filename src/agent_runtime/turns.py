"""A bounded original-Pi invocation, with persistent sessions and private traces."""
import fcntl
import json
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path
from contextlib import contextmanager


class BusyError(Exception):
    pass


@contextmanager
def lock(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BusyError('An agent turn is active; retry when it finishes') from None
        yield


def pi_command():
    command = ['node', str(Path(os.environ.get('AGENT_REPOSITORY', '/app')) /
                          'node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js')]
    system = Path(os.environ.get('PI_CODING_AGENT_DIR', '/data/pi')) / 'SYSTEM.md'
    if system.is_file():
        command += ['--system-prompt', str(system)]
    return command


def terminate(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def final_answer(path):
    messages = []
    for line in Path(path).read_text().split('\n'):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') == 'message_end' and event.get('message', {}).get('role') == 'assistant':
            messages.append(event['message'])
    if not messages or messages[-1].get('stopReason') in ('error', 'aborted', 'toolUse'):
        raise RuntimeError('Model did not complete a final answer; inspect the private run trace')
    text = '\n'.join(p['text'] for p in messages[-1].get('content', []) if p.get('type') == 'text')
    if not text.strip():
        raise RuntimeError('Model returned no final text')
    return text


def run_turn(root, prompt, session_id='default', *, dream=False, timeout=None, cwd=None, memory_project=None, response_instructions=''):
    if not isinstance(response_instructions, str) or len(response_instructions) > 4000:
        raise ValueError('response_instructions must be a string of at most 4000 characters')
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 100000:
        raise ValueError('message must contain 1–100000 characters')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', session_id):
        raise ValueError('Invalid session_id')
    if memory_project is not None and (not isinstance(memory_project, str) or
            not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', memory_project)):
        raise ValueError('Invalid memory_project')
    root = Path(root)
    runs = root / 'runs'
    runs.mkdir(exist_ok=True)
    with lock(root / 'turn.lock'):
        run = Path(tempfile.mkdtemp(prefix='dream-' if dream else 'turn-', dir=runs))
        env = dict(os.environ, AGENT_MEMORY_RECEIPT=str(run / 'memory-validation.json'),
                   AGENT_COMPANION_SESSION=session_id)
        if memory_project is not None: env['AGENT_MEMORY_PROJECT'] = memory_project
        env['AGENT_COMPANION_SESSION'] = session_id
        env['AGENT_TURN_RUN_DIR'] = str(run.resolve())
        env.pop('AGENT_RESPONSE_INSTRUCTIONS_FILE', None)
        if response_instructions.strip():
            # The services extension appends to Pi's resolved system context.
            # CLI --append-system-prompt would suppress discovered APPEND_SYSTEM
            # files, so pass a private file to the extension for this turn only.
            # A private file keeps multiline preferences out of process arguments
            # and preserves the user's actual message in the session transcript.
            instructions = run / 'response-instructions.txt'
            with os.fdopen(os.open(instructions, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as handle:
                handle.write('The owner supplied these conversational preferences for this reply:\n\n' + response_instructions)
            env['AGENT_RESPONSE_INSTRUCTIONS_FILE'] = str(instructions.resolve())
        args = pi_command() + ['--mode', 'json', '--print', '--session-dir', str(root / 'sessions'), '--session-id', session_id]
        if dream:
            args += ['--no-tools', '--no-extensions', '--no-skills', '--no-mcp']
        with (run / 'events.jsonl').open('w') as out, (run / 'stderr.log').open('w') as err:
            child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=out, stderr=err, text=True,
                                     cwd=cwd or os.environ.get('AGENT_WORKSPACE', '/workspace'), env=env, start_new_session=True)
            try:
                child.communicate(prompt, timeout=timeout or int(os.environ.get('AGENT_TIMEOUT_SECONDS', '600')))
            except BaseException:
                terminate(child)
                raise
        if child.returncode:
            raise RuntimeError('Pi exited unsuccessfully; inspect the private run trace')
        result = {'answer': final_answer(run / 'events.jsonl'), 'session_id': session_id, 'run_id': run.name}
        if (run / 'memory-validation.json').exists():
            result['memory_validation'] = json.loads((run / 'memory-validation.json').read_text())
        return result
