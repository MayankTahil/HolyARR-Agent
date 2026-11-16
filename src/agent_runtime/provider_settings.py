"""One explicit credential route shared by connection management and delegates."""
import json
import os
import re
import shutil
from pathlib import Path
from .configure import private_write, url

def definitions():
    location = Path(os.environ.get('AGENT_REPOSITORY', Path(__file__).resolve().parents[2])) / 'pi/providers.json'
    values=json.loads(location.read_text())
    ids=[v['id'] for v in values]
    if len(ids)!=len(set(ids)) or any(not re.fullmatch(r'[a-z][a-z0-9-]{0,31}',v) for v in ids):
        raise ValueError('Invalid provider catalog')
    return values

PROVIDERS = tuple(v['id'] for v in definitions())

def definition(provider):
    return next(v for v in definitions() if v['id']==provider)



def provider_home(root, provider):
    if provider not in PROVIDERS:
        raise ValueError('Unknown provider')
    return Path(root) / 'provider-auth' / provider


def select_mode(root, provider, mode):
    allowed = ('configured', 'api_key') if provider == 'perplexity' else ('configured', 'account')
    if mode not in allowed:
        raise ValueError('Unsupported authentication mode')
    private_write(provider_home(root, provider) / 'selection.json', json.dumps({'mode': mode}))


def _selected_route(root, provider):
    folder = provider_home(root, provider)
    selection = folder / 'selection.json'
    mode = json.loads(selection.read_text())['mode'] if selection.exists() else 'configured'
    prefix = provider.upper()
    if mode == 'configured':
        return {'mode': mode, 'key': os.environ.get(prefix + '_API_KEY', ''),
                'base_url': url(os.environ.get(prefix + '_BASE_URL', definition(provider)['default_base_url'])),
                'model': os.environ.get(prefix + '_MODEL', 'sonar' if provider == 'perplexity' else ''),
                'api': os.environ.get('PERPLEXITY_API', 'chat_completions')}
    if mode == 'account' and definition(provider)['method'] in ('device_code','browser_code'):
        return {'mode': mode, 'key': '', 'base_url': '',
                'model': os.environ.get(prefix + '_ACCOUNT_MODEL', ''), 'home': str(folder)}
    if mode == 'api_key' and provider == 'perplexity':
        saved = json.loads((folder / 'credential.json').read_text())
        # A native key is never silently sent to the deployment's gateway.
        return {'mode': mode, 'key': saved['api_key'], 'base_url': 'https://api.perplexity.ai',
                'model': os.environ.get('PERPLEXITY_NATIVE_MODEL', 'sonar'), 'api': 'chat_completions'}
    raise ValueError('Invalid provider selection')


def cli_binary(provider):
    explicit = os.environ.get(provider.upper() + '_CLI')
    if explicit:
        path = Path(explicit)
        if not path.is_absolute() or not path.is_file():
            raise ValueError('Provider CLI override must be an installed absolute path')
        return str(path)
    local = Path(os.environ.get('AGENT_REPOSITORY', '/app')) / 'node_modules/.bin' / provider
    return str(local) if local.is_file() else shutil.which(provider) or str(local)


def account_env(root, provider):
    env = {k:v for k,v in os.environ.items() if k in (
        'PATH','HOME','USER','LOGNAME','LANG','LC_ALL','TMPDIR','TERM',
        'SSL_CERT_FILE','SSL_CERT_DIR','HTTPS_PROXY','HTTP_PROXY','NO_PROXY')}
    folder=str(provider_home(root,provider))
    if provider=='gemini':
        env.update(HOME=folder,GEMINI_CLI_HOME=folder,GEMINI_FORCE_FILE_STORAGE='true',GEMINI_CLI_NO_RELAUNCH='1',NO_BROWSER='true')
        project=read_options(root,provider).get('project_id')
        if project: env['GOOGLE_CLOUD_PROJECT']=project
    else:
        env['CODEX_HOME' if provider == 'codex' else 'CLAUDE_CONFIG_DIR'] = folder
    env.update(DISABLE_AUTOUPDATER='1', DISABLE_TELEMETRY='1')
    return env


def provider_catalog():
    public=('id','label','method','browser_hosts','browser_paths','allows_query')
    return [{k:v[k] for k in public} for v in definitions()]


def read_options(root,provider):
    path=provider_home(root,provider)/'options.json'
    return json.loads(path.read_text()) if path.exists() else {}


def _configure_provider(root,data):
    import re
    provider=data.get('provider');action=data.get('action','status')
    if provider not in PROVIDERS or action not in ('status','update','reset'):
        raise ValueError('Unknown provider configuration')
    if set(data)-{'provider','action','model','timeout_seconds','project_id'}:
        raise ValueError('Only nonsecret provider settings are configurable')
    changes={k:v for k,v in data.items() if k not in ('provider','action')}
    if action!='update' and changes:raise ValueError('Unexpected settings')
    options=read_options(root,provider)
    if action=='update':
        for key,value in changes.items():
            if key=='timeout_seconds':
                if type(value) is not int or not 30<=value<=300:raise ValueError('Use a timeout of 30–300 seconds')
            elif not isinstance(value,str) or len(value)>128 or value.startswith('-') or any(c.isspace() for c in value):
                raise ValueError('Use an exact model or project ID')
            if key=='project_id' and (provider!='gemini' or value and not re.fullmatch(r'[a-z][a-z0-9-]{4,61}[a-z0-9]',value)):
                raise ValueError('Use a Google Cloud project ID for Gemini')
        options={**options,**changes}
        private_write(provider_home(root,provider)/'options.json',json.dumps(options))
    if action=='reset':
        options={};private_write(provider_home(root,provider)/'options.json','{}')
    return {'provider':provider,'settings':options,'note':'Nonsecret settings apply to future specialist calls. Login and execution are verified separately.'}


def browser_url(provider,value):
    from urllib.parse import urlsplit
    try:
        parsed=urlsplit(value);d=definition(provider)
        return bool(parsed.scheme=='https' and parsed.hostname in d['browser_hosts'] and parsed.path in d['browser_paths'] and
                    parsed.port in (None,443) and not parsed.username and not parsed.password and not parsed.fragment and
                    (d['allows_query'] or not parsed.query))
    except (ValueError,StopIteration):return False


def route(root,provider):
    selected=_selected_route(root,provider)
    options=read_options(root,provider)
    if options.get('model'):selected['model']=options['model']
    selected['timeout_seconds']=options.get('timeout_seconds',180)
    return selected


def configure_provider(root,data):
    provider=data.get('provider')
    if provider not in PROVIDERS:raise ValueError('Unknown provider')
    if data.get('action','status')=='status':return _configure_provider(root,data)
    from .turns import lock
    with lock(provider_home(root,provider)/'options.lock'):
        return _configure_provider(root,data)
