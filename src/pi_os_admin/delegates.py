"""Explicit router-backed research and CLI delegation. No implicit cloud fallback."""
import argparse
import fcntl
import getpass
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from .config import home, load
from agent_runtime.provider_settings import route as provider_route, account_env, cli_binary, provider_home, PROVIDERS, definition


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(config, key, path, body=None):
    url = config['router_url'].rstrip('/') + path
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=min(config['timeout_seconds'], 180)) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError('Router response exceeds 8 MiB')
            result = json.loads(raw)
    except urllib.error.HTTPError as error:
        # Do not echo upstream error bodies/headers that might include credentials.
        code = error.code
        error.close()
        raise RuntimeError(f'Router returned HTTP {code} for {path}; inspect router access/model configuration') from None
    except urllib.error.URLError:
        raise RuntimeError('Router connection failed; check network, DNS, and TLS') from None
    if not isinstance(result, dict) or result.get('error'):
        raise RuntimeError('Router returned an error or unexpected response shape')
    return result


def research_result(data):
    if 'choices' in data:
        choice = data['choices'][0]
        text = choice['message'].get('content', '')
        complete = choice.get('finish_reason') == 'stop'
        sources = list(data.get('search_results') or [])
        sources += [{'url': url} for url in data.get('citations', [])]
    else:
        complete = data.get('status') == 'completed'
        text, sources = '', []
        for item in data.get('output', []):
            if item.get('type') == 'search_results':
                sources += item.get('results', [])
            if item.get('type') == 'message':
                for part in item.get('content', []):
                    if part.get('type') == 'output_text':
                        text += part.get('text', '') + '\n'
                        sources += [a for a in part.get('annotations', []) if a.get('type') == 'url_citation']
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError('Router returned no research answer')
    citations, seen = [], set()
    for source in sources:
        if not isinstance(source, dict):
            continue
        url = source.get('url', '')
        if urlparse(url).scheme not in ('https', 'http') or url in seen:
            continue
        seen.add(url)
        citations.append({key: source[key] for key in ('url', 'title', 'date', 'last_updated') if key in source})
    return {'answer': text.strip(), 'complete': complete, 'sources': citations,
            'usage': data.get('usage', {}), 'reported_model': data.get('model'),
            'warnings': ([] if citations else ['No source metadata returned; do not treat this as verified web research'])
                        + ([] if complete else ['Research output is incomplete; inspect token limits/status'])}

def clean_env(root, key):
    env = {k: os.environ[k] for k in ('HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'TERM') if k in os.environ}
    env.update(PATH='/opt/venv/bin:/usr/local/bin:/usr/bin:/bin',
               PI_ROUTER_API_KEY=key, DISABLE_AUTOUPDATER='1', DISABLE_TELEMETRY='1',
               DISABLE_ERROR_REPORTING='1', CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
    return env


def specialist_status():
    result = {}
    for service in PROVIDERS:
        selected = provider_route(home(), service)
        account = selected['mode'] == 'account'
        credential = provider_home(home(),service) / definition(service)['credential_file']
        result[service] = {'configured': bool(credential.exists()) if account else bool(selected['key'] and selected['model']),
            'mode': selected['mode'], 'model': selected['model'],
            'endpoint_host': urlparse(selected['base_url']).hostname,
            'native_continuation': False, 'capabilities_verified': False}
    return {'specialists':result,'read_only_default':True,'serial_execution':True,
            'note':'Credential presence is not provider or plugin verification. Calls use independent sessions.'}


def cli_command(service, root, config, workspace, run_dir, allow_edits):
    model = config[service]['model']
    if service=='gemini':
        if not isinstance(model,str) or model.startswith('-'):raise ValueError('Invalid Gemini model')
        return [cli_binary('gemini'),'--output-format','json','--approval-mode','default',
                '--admin-policy',str(run_dir/'gemini-policy.toml'),*(['--model',model] if model else [])]
    if config.get('auth_mode') == 'account':
        if not isinstance(model,str) or model.startswith('-'):
            raise ValueError('Invalid account model')
        if service == 'codex':
            cmd = [cli_binary(service),'exec','--ephemeral','--json','--skip-git-repo-check',
                   '--sandbox','workspace-write' if allow_edits else 'read-only','--cd',str(workspace),
                   '--output-last-message',str(run_dir/'answer.txt'),'-c','approval_policy="never"',
                   '-c','cli_auth_credentials_store="file"','-c','forced_login_method="chatgpt"']
            if model: cmd += ['--model',model]
            return cmd + ['-']
        if service == 'claude':
            scoped_tools = 'Read,Glob,Grep' + (',Edit,Write' if allow_edits else '')
            return [cli_binary(service),'--print','--output-format','json','--no-session-persistence',
                    '--max-turns',str(config['claude_max_turns']),'--permission-mode','dontAsk',
                    '--tools',scoped_tools,'--allowedTools',scoped_tools,
                    *(['--model',model] if model else [])]
    if not isinstance(model, str) or model.startswith('-'):
        raise ValueError(f'Configure an exact router model ID for {service}')
    if not config[service].get('enabled', True): raise ValueError(service + ' is disabled')
    if service == 'claude':
        tools = 'Read,Glob,Grep' + (',Edit,Write' if allow_edits else '')
        return [cli_binary('claude'), '--bare', '--restricted', '--print', '--output-format', 'json',
                '--no-session-persistence', *(['--model', model] if model else []), '--max-turns', str(config['claude_max_turns']),
                '--permission-mode', 'dontAsk', '--tools', tools, '--allowedTools', tools,
                '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--setting-sources', '']
    values = {'model_provider': 'pi_router', 'model': model,
              'model_providers.pi_router.name': 'Pi administrator router',
              'model_providers.pi_router.base_url': config['router_url'].rstrip('/'),
              'model_providers.pi_router.env_key': 'PI_ROUTER_API_KEY',
              'model_providers.pi_router.wire_api': 'responses',
              'model_providers.pi_router.requires_openai_auth': False,
              'model_providers.pi_router.supports_websockets': False,
              'model_providers.pi_router.request_max_retries': 1,
              'check_for_update_on_startup': False, 'web_search': 'disabled',
              'approval_policy': 'never'}
    if not model: values.pop('model')
    cmd = [cli_binary('codex'), 'exec', '--ephemeral', '--json', '--skip-git-repo-check',
           '--sandbox', 'workspace-write' if allow_edits else 'read-only', '--cd', str(workspace),
           '--output-last-message', str(run_dir / 'answer.txt')]
    for name, value in values.items():
        cmd += ['-c', name + '=' + json.dumps(value)]
    return cmd + ['-']


def run_cli(service, root, config, key, workspace, run_dir, prompt, allow_edits):
    if config.get('auth_mode') == 'account':
        env = account_env(root, service)
        if not provider_home(root,service).is_dir():
            raise ValueError('Connect the provider account first')
    else:
        env = clean_env(root, key)
        if service == 'gemini':
            if config['router_url'].rstrip('/')!='https://generativelanguage.googleapis.com':
                raise ValueError('Gemini configured access requires its native API endpoint')
            env.update(GEMINI_API_KEY=key,GEMINI_CLI_HOME=str(run_dir/'gemini-home'),GEMINI_FORCE_FILE_STORAGE='true',GEMINI_CLI_NO_RELAUNCH='1')
        elif service == 'claude':
            env.update(ANTHROPIC_BASE_URL=config['router_url'].rstrip('/'), ANTHROPIC_API_KEY=key,
                       CLAUDE_CONFIG_DIR=str(run_dir/'claude-home'))
            if config['claude']['model']:
                env.update(ANTHROPIC_MODEL=config['claude']['model'], ANTHROPIC_DEFAULT_HAIKU_MODEL=config['claude']['model'])
        else:
            env['CODEX_HOME'] = str(run_dir/'codex-home')
        (run_dir / (service+'-home')).mkdir(mode=0o700)
    if service=='gemini':
        from agent_runtime.configure import private_write
        allowed=['read_file','list_directory','glob','grep_search']+(['write_file','replace'] if allow_edits else [])
        # Admin settings override workspace discovery; tool restrictions are not
        # a claim of OS filesystem isolation (the same limitation as Claude).
        # Gemini ignores non-root-owned system settings on Linux. These public
        # policies are image-baked under root-owned /app, never generated in /data.
        mode='account' if config.get('auth_mode')=='account' else 'api-key'
        access='edit' if allow_edits else 'read-only'
        settings_path=Path(os.environ.get('AGENT_REPOSITORY',Path(__file__).resolve().parents[2]))/'pi/gemini'/f'{mode}-{access}.json'
        if not settings_path.is_file():
            raise RuntimeError('Gemini system policy missing from the installed image')
        env['GEMINI_CLI_SYSTEM_SETTINGS_PATH']=str(settings_path)
        env['GEMINI_CLI_TRUST_WORKSPACE']='true'
        policy='[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 500\n'
        for name in allowed:policy+='\n[[rule]]\ntoolName = '+json.dumps(name)+'\ndecision = "allow"\npriority = 600\n'
        private_write(run_dir/'gemini-policy.toml',policy)
    if service == 'codex':
        # Fail before any model request if the host cannot enforce the sandbox.
        binary = cli_binary('codex')
        check = subprocess.run([str(binary), 'sandbox', '-c',
            'permissions.delegate.extends=' + json.dumps(':workspace' if allow_edits else ':read-only'),
            '-P', 'delegate', '--cd', str(workspace), '--', '/bin/true'],
            env=env, cwd=workspace, capture_output=True, text=True, timeout=20)
        (run_dir / 'sandbox-check.log').write_text((check.stdout + check.stderr).replace(key, '[REDACTED]') if key else check.stdout + check.stderr)
        if check.returncode:
            raise RuntimeError('Codex sandbox preflight failed before a model request. Inspect sandbox-check.log and docs/specialists.md; do not bypass the sandbox.')
    command = cli_command(service, root, config, workspace, run_dir, allow_edits)
    with (run_dir / 'events.jsonl').open('w') as output, (run_dir / 'stderr.log').open('w') as error:
        process = subprocess.Popen(command, cwd=workspace, env=env, stdin=subprocess.PIPE,
                                   stdout=output, stderr=error, text=True, start_new_session=True)
        def interrupted(_signal, _frame):
            raise KeyboardInterrupt
        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            process.communicate(prompt, timeout=config['timeout_seconds'])
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=10)
            raise RuntimeError('Delegate stopped after timeout/interruption; inspect private trace') from None
        finally:
            signal.signal(signal.SIGTERM, previous)
    if process.returncode:
        if service=='gemini' and 'IneligibleTierError' in (run_dir/'stderr.log').read_text():
            raise RuntimeError('Google sign-in is saved, but this account is ineligible for Gemini Code Assist for individuals. Ask the owner for an eligible Google Cloud project ID and configure project_id; do not switch billing routes or read the task yourself.')
        raise RuntimeError(f'{service} exited {process.returncode}; inspect the private run trace')
    if service == 'gemini':
        result=json.loads((run_dir/'events.jsonl').read_text())
        if result.get('error'):raise RuntimeError('Gemini did not complete; inspect private trace')
        answer,usage=result.get('response',''),result.get('stats',{})
    elif service == 'claude':
        result = json.loads((run_dir / 'events.jsonl').read_text())
        if result.get('is_error') or result.get('subtype') != 'success':
            raise RuntimeError('Claude did not complete successfully; inspect private trace')
        answer, usage = result.get('result', ''), result.get('usage', {})
    else:
        events = [json.loads(line) for line in (run_dir / 'events.jsonl').read_text().splitlines() if line.startswith('{')]
        completed = [e for e in events if e.get('type') == 'turn.completed']
        if not completed or any(e.get('type') == 'turn.failed' for e in events):
            raise RuntimeError('Codex did not complete successfully; inspect private trace')
        answer, usage = (run_dir / 'answer.txt').read_text(), completed[-1].get('usage', {})
    if not answer.strip():
        raise RuntimeError('Delegate returned no final answer')
    # Credential scrubbing is a last resort, not a substitute for scoped tasks.
    return {'answer': answer.replace(key, '[REDACTED]') if key else answer, 'usage': usage, 'complete': True,
            'artifact_verified': False, 'note': 'Provider completed. Independently inspect changes and verify task outcomes.'}



def main():
    parser = argparse.ArgumentParser(prog='pi-delegate')
    parser.add_argument('service', choices=['status',*PROVIDERS,'research'])
    parser.add_argument('--prompt-file', type=Path)
    parser.add_argument('--workspace', type=Path, default=Path('/workspace'))
    parser.add_argument('--allow-edits', action='store_true')
    parser.add_argument('--timeout',type=int,default=None)
    args = parser.parse_args()
    if args.service=='status':
        print(json.dumps(specialist_status()));return 0
    if not args.prompt_file:parser.error('--prompt-file is required for a specialist run')
    if args.timeout is not None and not 30<=args.timeout<=600:parser.error('--timeout must be 30–600 seconds')
    allowed = Path(os.environ.get('AGENT_WORKSPACE', '/workspace')).resolve()
    brief = args.prompt_file.resolve()
    if allowed not in brief.parents:
        parser.error('Specialist brief must be inside the mounted workspace')
    service = 'perplexity' if args.service == 'research' else args.service
    root = home()
    selected = provider_route(root,service)
    key, model = selected['key'], selected['model'].strip()
    if selected['mode'] != 'account' and not key:
        parser.error('Connect the provider or configure its selected API credentials')
    if service == 'perplexity' and not model:
        parser.error('Configure an exact Perplexity model')
    from agent_runtime.configure import private_write
    from agent_runtime.turns import lock
    config = {'router_url': selected['base_url'], 'timeout_seconds': args.timeout or selected['timeout_seconds'],
              'auth_mode': selected['mode'], 'claude_max_turns':12, service:{'model':model,'enabled':True}}
    prompt = brief.read_text()
    if not prompt.strip() or len(prompt)>100000 or (key and key in prompt):
        parser.error('Expected a bounded task brief without credentials')
    parent = root / 'delegation-runs'
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    run = None
    try:
        with lock(parent / '.active.lock'):
            run = Path(tempfile.mkdtemp(prefix=service + '-', dir=parent))
            if service == 'perplexity':
                api = selected['api']
                if api == 'chat_completions':
                    route = '/chat/completions'
                    body = {'model': model, 'messages': [{'role':'user','content':prompt}], 'max_tokens': 2048, 'stream':False}
                elif api == 'responses':
                    route = '/responses'
                    body = {'model': model, 'input':prompt, 'max_output_tokens':2048, 'stream':False}
                else: raise ValueError('Unsupported PERPLEXITY_API')
                result = research_result(request(config, key, route, body))
            else:
                workspace = args.workspace.resolve()
                allowed = Path(os.environ.get('AGENT_WORKSPACE', '/workspace')).resolve()
                if workspace != allowed and allowed not in workspace.parents:
                    raise ValueError('Delegate workspace must be inside the mounted workspace')
                result = run_cli(service, root, config, key, workspace, run, prompt, args.allow_edits)
            result.update(service=service, model=model, run_id=run.name, auth_mode=selected['mode'])
            rendered = json.dumps(result)
            if key: rendered = rendered.replace(key, '[REDACTED]')
            private_write(run / 'result.json', rendered)
            print(rendered)
        return 0
    except Exception as error:
        result={'complete':False,'service':service,'error':type(error).__name__,
                'message':str(error).replace(key,'[REDACTED]') if key else str(error), 'run_id':run.name if run else None,
                'note':'Inspect private delegation-runs state and artifacts before retrying.'}
        if run:private_write(run/'result.json',json.dumps(result))
        print(json.dumps(result),file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
