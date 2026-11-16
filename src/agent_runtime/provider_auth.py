"""Client-neutral provider onboarding. Challenges and secrets never enter model output."""
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from .codex_auth import CodexLogin
from .configure import private_write
from .provider_settings import PROVIDERS, account_env, cli_binary, provider_home, route, select_mode, provider_catalog, browser_url, definition

SESSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')


class ClaudeLogin:
    provider = 'claude'
    """Supervise the installed CLI's supported auth command, never implement OAuth ourselves."""
    def __init__(self, root, command=None, lifetime=900):
        self.root = Path(root)
        self.folder = provider_home(root, self.provider)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.command = command or [cli_binary(self.provider)]
        self.lifetime = lifetime
        self.lock = threading.RLock()
        self.process = None
        self.state = 'disconnected'
        self.session = self.login_id = self.url = self.expires = None
        self.timer = None
        self.submitted = False
        self.closed = False

    def _check(self):
        try:
            result = subprocess.run(self.command + ['auth','status','--json'],
                env=account_env(self.root,'claude'), capture_output=True, text=True, timeout=12)
            value = json.loads(result.stdout)
            # A Console/API-key login must not be reported as a subscription connection.
            connected = result.returncode == 0 and value.get('loggedIn') is True and value.get('authMethod') == 'claude.ai'
        except (OSError, ValueError, subprocess.TimeoutExpired):
            connected = False
        if connected:
            self.state = 'connected'
            self._clear()
        elif self.state not in ('starting','awaiting_browser','verifying','cancelled','expired','failed'):
            self.state = 'disconnected'
        return connected

    def _clear(self):
        self.url = self.login_id = self.expires = None
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def _stop(self):
        child = self.process
        self.process = None
        if child and child.poll() is None:
            try: os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try: os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                child.wait(timeout=3)
        if child and child.stdin:
            child.stdin.close()
        self._clear()

    def _expire(self, ident):
        with self.lock:
            if self.login_id == ident:
                self._stop()
                self.state = 'expired'

    def _read(self, child):
        buffer = ''
        try:
            while True:
                block = os.read(child.stdout.fileno(), 4096)
                if not block: break
                # Bound retained CLI text; never return or persist raw output.
                buffer = (buffer + block.decode(errors='replace'))[-16384:]
                self._inspect_output(buffer,child)
                for candidate in re.findall(r'https://[^\s\x1b]+(?=[\s\x1b])', buffer):
                    parsed = urlsplit(candidate)
                    if browser_url(self.provider,candidate):
                        with self.lock:
                            if self.process is child and self.state in ('starting','awaiting_browser'):
                                self.url = candidate
                                self.state = 'awaiting_browser'
            child.wait(timeout=3)
            with self.lock:
                if self.process is child:
                    self.process = None
                    if not self._check():
                        self.state = 'failed'
                        self._clear()
        except (OSError, ValueError, subprocess.TimeoutExpired):
            with self.lock:
                if self.process is child:
                    self._stop()
                    self.state = 'failed'
        finally:
            child.stdout.close()
            if child.stdin: child.stdin.close()

    def _spawn(self,env):
        return subprocess.Popen(self.command+['auth','login','--claudeai'],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env,start_new_session=True)

    def _after_start(self,child): pass
    def _inspect_output(self,buffer,child): pass

    def snapshot(self, session, ui=False):
        pending = self.state in ('starting','awaiting_browser','verifying')
        own = session == self.session
        state = 'pending_elsewhere' if pending and not own else self.state
        result = {'provider':self.provider,'state':state,'method':'browser_code',
                  'requested_here':own,'manual_action':state == 'awaiting_browser',
                  'message': 'Complete the browser step in the connection card; keep chatting while it is pending.' if pending else
                             definition(self.provider)['label']+' account connected.' if state == 'connected' else 'Ask Bilbo to connect '+definition(self.provider)['label']+'.'}
        if ui and own and pending:
            result.update(login_id=self.login_id, verification_url=self.url, expires_at=self.expires,
                          input_kind='authorization_code', input_optional=True)
        return result

    def control(self, data):
        action, session = data['action'], data['session_id']
        with self.lock:
            if self.closed: raise ValueError('Connection service stopped')
            if action in ('status','check'):
                self._check()
            elif action == 'start':
                if not self.process and not self._check():
                    self.session, self.login_id = session, uuid.uuid4().hex
                    self.state, self.expires, self.submitted = 'starting', time.time()+self.lifetime, False
                    env = account_env(self.root,self.provider)
                    env['BROWSER'] = '/bin/true'
                    try:
                        child = self._spawn(env)
                        self.process = child
                        self.timer = threading.Timer(self.lifetime,self._expire,args=(self.login_id,))
                        self.timer.daemon = True
                        self.timer.start()
                        threading.Thread(target=self._read,args=(child,),daemon=True).start()
                        self._after_start(child)
                    except OSError:
                        self.state = 'failed'
                        self._clear()
            elif action in ('submit','cancel'):
                if self.session != session: raise ValueError('Connection belongs to another session')
                if action == 'cancel':
                    self._stop()
                    if self.state != 'connected': self.state = 'cancelled'
                else:
                    code = data.get('value','')
                    if (data.get('login_id') != self.login_id or not self.process or self.submitted or
                        self.state != 'awaiting_browser' or not isinstance(code,str) or
                        not re.fullmatch(r'[A-Za-z0-9_#.=~+/-]{8,4096}',code)):
                        raise ValueError('Invalid or stale login input')
                    self.process.stdin.write((code+'\n').encode())
                    self.process.stdin.flush()
                    self.submitted = True
                    self.state = 'verifying'
            elif action != 'view':
                raise ValueError('Unsupported login action')
            return self.snapshot(session,ui=action == 'view')

    def close(self):
        with self.lock:
            self.closed = True
            self._stop()


class PerplexityLogin:
    def __init__(self, root, checker=None, lifetime=900):
        self.root = Path(root)
        self.folder = provider_home(root,'perplexity')
        self.folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.checker = checker or self._validate
        self.lifetime = lifetime
        self.lock = threading.RLock()
        self.closed = False
        self.state = 'credential_saved' if (self.folder/'credential.json').exists() else 'disconnected'
        self.session = self.login_id = self.expires = None

    def _validate(self, key):
        from pi_os_admin.delegates import request, research_result
        response = request({'router_url':'https://api.perplexity.ai','timeout_seconds':20},key,
            '/chat/completions',{'model':os.environ.get('PERPLEXITY_NATIVE_MODEL','sonar'),
                'messages':[{'role':'user','content':'Reply with READY.'}],'max_tokens':16,'stream':False})
        if not research_result(response)['complete']: raise ValueError('Incomplete verification')

    def _check(self, key, persist):
        try:
            self.checker(key)
            with self.lock:
                if self.closed: return
                if persist: private_write(self.folder/'credential.json',json.dumps({'api_key':key}))
                self.state = 'connected'
                self.login_id = self.expires = None
        except Exception:
            with self.lock:
                if self.closed: return
                self.state = 'failed'
                self.login_id = self.expires = None
        # No raw error bodies, credentials, or provider responses are returned.

    def control(self, data):
        action, session = data['action'], data['session_id']
        with self.lock:
            if self.closed: raise ValueError('Connection service stopped')
            if self.expires and self.expires < time.time() and self.state == 'awaiting_input':
                self.state = 'expired'; self.login_id = self.expires = None
            if action == 'start':
                if self.state == 'credential_saved':
                    key=json.loads((self.folder/'credential.json').read_text())['api_key']
                    self.state,self.session='verifying',session
                    threading.Thread(target=self._check,args=(key,False),daemon=True).start()
                elif self.state not in ('awaiting_input','verifying','connected'):
                    self.state, self.session = 'awaiting_input', session
                    self.login_id, self.expires = uuid.uuid4().hex, time.time()+self.lifetime
            elif action == 'submit':
                key = data.get('value','')
                if (self.state != 'awaiting_input' or self.session != session or
                    not self.login_id or data.get('login_id') != self.login_id or
                    not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{16,4096}',key)):
                    raise ValueError('Invalid or stale credential input')
                self.state = 'verifying'
                threading.Thread(target=self._check,args=(key,True),daemon=True).start()
            elif action == 'check':
                if self.state not in ('verifying','awaiting_input') and (self.folder/'credential.json').exists():
                    key = json.loads((self.folder/'credential.json').read_text())['api_key']
                    self.state,self.session = 'verifying',session
                    threading.Thread(target=self._check,args=(key,False),daemon=True).start()
            elif action == 'cancel':
                if self.session != session: raise ValueError('Connection belongs to another session')
                if self.state == 'verifying': raise ValueError('Verification already submitted; inspect status')
                if self.state != 'connected': self.state = 'cancelled'
                self.login_id = self.expires = None
            elif action not in ('view','status'):
                raise ValueError('Unsupported login action')
            pending = self.state in ('awaiting_input','verifying')
            own = self.session == session
            result = {'provider':'perplexity','method':'api_key','state':'pending_elsewhere' if pending and not own else self.state,
                      'requested_here':own,'manual_action':self.state == 'awaiting_input' and own,
                      'message':'Create a Perplexity API key and submit it through the secure connection card. Verification makes one small billable API request.' if pending else
                                'Perplexity connected.' if self.state == 'connected' else 'Credential saved; check to verify access.' if self.state == 'credential_saved' else 'Ask Bilbo to connect Perplexity.'}
            if action == 'view' and own and self.state == 'awaiting_input':
                result.update(login_id=self.login_id,expires_at=self.expires,input_kind='api_key',
                    verification_url='https://www.perplexity.ai/account/api',endpoint_host='api.perplexity.ai')
            return result

    def close(self):
        with self.lock:
            self.closed = True
            if self.state in ('verifying','awaiting_input'):
                self.state = 'interrupted'
            self.login_id = self.expires = None


class ProviderConnections:
    def __init__(self, root):
        self.root = Path(root)
        self.activation = {}
        self.locks = {provider:threading.RLock() for provider in PROVIDERS}
        from .gemini_auth import GeminiLogin
        self.providers = {'codex':CodexLogin(root), 'claude':ClaudeLogin(root), 'perplexity':PerplexityLogin(root), 'gemini':GeminiLogin(root)}

    def control(self, data):
        if data.get('action') == 'catalog':
            if set(data)-{'action','session_id'}: raise ValueError('Unknown catalog fields')
            return {'protocol_version':1,'providers':provider_catalog()}
        provider = data.get('provider','codex')
        if provider not in PROVIDERS: raise ValueError('Unknown provider')
        with self.locks[provider]:
            return self._control(data)

    def _control(self, data):
        provider, action, session = data.get('provider','codex'), data.get('action','status'), data.get('session_id','default')
        if provider not in PROVIDERS or not isinstance(session,str) or not SESSION.fullmatch(session):
            raise ValueError('Invalid provider/session')
        if action not in ('start','status','check','cancel','view','submit','use_configured'):
            raise ValueError('Unknown provider action')
        if set(data)-{'provider','action','session_id','login_id','value'}: raise ValueError('Unknown fields')
        if action != 'submit' and ('value' in data or 'login_id' in data): raise ValueError('Unexpected login input')
        if action == 'use_configured':
            state = self.providers[provider].control({'action':'view','session_id':session})['state']
            if state in ('verifying','pending_elsewhere'):
                raise ValueError('Wait for pending verification or cancel it in its owning session')
            if state in ('starting','awaiting_browser','awaiting_input'):
                self.providers[provider].control({'action':'cancel','session_id':session})
            self.activation.pop(provider, None)
            select_mode(self.root,provider,'configured')
            result={'provider':provider,'state':'configured','message':'Using deployment credentials; this does not verify provider or plugin access.'}
        else:
            result=self.providers[provider].control({**data,'action':action,'session_id':session})
            if action == 'start' and result['state'] not in ('pending_elsewhere','failed'):
                self.activation[provider] = session
            if action == 'cancel' or result['state'] in ('failed','expired','interrupted'):
                self.activation.pop(provider,None)
            if result['state']=='connected' and self.activation.get(provider)==session:
                select_mode(self.root,provider,'api_key' if provider=='perplexity' else 'account')
                self.activation.pop(provider,None)
        # Reading status must not undo an explicit configured-mode selection.
        result['selected_mode']=route(self.root,provider)['mode']
        result['protocol_version']=1
        result.setdefault('method',definition(provider)['method'])
        return result

    def close(self):
        for provider in self.providers.values(): provider.close()
