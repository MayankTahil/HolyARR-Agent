"""Managed CLI login. Only the requesting UI receives the ephemeral device code."""
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit
from .provider_settings import cli_binary


class CodexLogin:
    def __init__(self, root, command=None):
        self.folder = Path(root) / 'provider-auth' / 'codex'
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.folder, 0o700)
        binary = cli_binary('codex')
        self.command = command or [str(binary), '-c', 'cli_auth_credentials_store="file"',
            '-c', 'forced_login_method="chatgpt"', 'app-server', '--listen', 'stdio://']
        self.lock = threading.RLock()
        self.operations = threading.RLock()
        self.process = None
        self.reader = None
        self.pending = {}
        self.sequence = 0
        self.state = 'unknown'
        self.session = None
        self.login_id = None
        self.url = None
        self.code = None
        self.expires = None
        self.timer = None
        self.closed = False

    def _clear_challenge(self):
        self.login_id = self.url = self.code = self.expires = None
        if self.timer: self.timer.cancel(); self.timer = None

    def _rpc(self, method, params=None, timeout=25):
        with self.lock:
            if not self.process or self.process.poll() is not None: raise RuntimeError('CLI unavailable')
            self.sequence += 1
            ident = self.sequence
            result = queue.Queue(maxsize=1)
            self.pending[ident] = result
            try:
                self.process.stdin.write(json.dumps({'id':ident, 'method':method, 'params':params or {}})+'\n')
                self.process.stdin.flush()
            except Exception:
                self.pending.pop(ident, None); raise RuntimeError('CLI unavailable') from None
        try:
            message = result.get(timeout=timeout)
            if 'error' in message: raise RuntimeError('CLI request failed')
            return message.get('result', {})
        finally:
            with self.lock: self.pending.pop(ident, None)

    def _read(self, child):
        try:
            while True:
                line = child.stdout.readline(2*1024*1024+1)
                if not line or len(line)>2*1024*1024: break
                try: message=json.loads(line)
                except ValueError: continue
                if not isinstance(message, dict): continue
                with self.lock:
                    if child is not self.process: return
                    target=self.pending.get(message.get('id'))
                    if target:
                        try: target.put_nowait(message)
                        except queue.Full: pass
                    else: self._event(message)
        finally:
            with self.lock:
                if child is self.process:
                    for target in self.pending.values():
                        try: target.put_nowait({'error':True})
                        except queue.Full: pass
                    self.state='interrupted'; self._clear_challenge()
            child.stdout.close()

    def _event(self, message):
        method, params=message.get('method'), message.get('params', {})
        if method=='account/login/completed' and params.get('loginId')==self.login_id:
            self.state='connected' if params.get('success') is True else 'failed'
            self._clear_challenge()
        elif method=='account/updated' and params.get('authMode')=='chatgpt':
            self.state='connected'; self._clear_challenge()

    def _ensure(self):
        if self.closed: raise RuntimeError('Login service stopped')
        if self.process and self.process.poll() is None: return
        # API keys from the main service must not override the requested account login.
        env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','USER','LOGNAME','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR','HTTPS_PROXY','HTTP_PROXY','NO_PROXY')}
        env['CODEX_HOME']=str(self.folder)
        if self.process and self.process.stdin: self.process.stdin.close()
        child=subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        with self.lock: self.process=child; self.state='starting'
        self.reader=threading.Thread(target=self._read, args=(child,), daemon=True)
        self.reader.start()
        self._rpc('initialize', {'clientInfo':{'name':'bilbo_agent','title':'Bilbo Agent','version':'0.1.0'},'capabilities':{'experimentalApi':False}})
        with self.lock:
            child.stdin.write(json.dumps({'method':'initialized','params':{}})+'\n'); child.stdin.flush()
        self._check()

    def _check(self):
        result=self._rpc('account/read', {'refreshToken':False})
        account=result.get('account')
        with self.lock:
            if account and account.get('type')=='chatgpt':
                self.state='connected'; self._clear_challenge()
            elif self.state not in ('awaiting_browser','cancelled','failed'):
                self.state='disconnected'; self._clear_challenge()

    def snapshot(self, session, ui=False):
        with self.lock:
            result={'provider':'codex','state':self.state, 'manual_action':self.state=='awaiting_browser','requested_here':self.session==session}
            if self.state=='awaiting_browser':
                result['message']='Complete the browser approval shown in the connection card. You can keep chatting or ask to cancel.'
                if self.session==session:
                    result['login_id']=self.login_id
                    if ui: result.update(verification_url=self.url, user_code=self.code, expires_at=self.expires)
                else:
                    result['state']='pending_elsewhere'; result['manual_action']=False
            elif self.state=='connected': result['message']='Codex account is connected and stored in persistent backend state.'
            elif self.state in ('failed','interrupted'):
                result['message']='The login did not finish. Ask Bilbo to try again; check that device-code login is enabled in your ChatGPT account or workspace.'
            elif self.state=='cancelled': result['message']='Login cancelled. You can continue chatting.'
            else: result['message']='Codex is not connected. Ask Bilbo to log in.'
            return result

    def control(self, data):
        provider=data.get('provider','codex'); action=data.get('action','status'); session=data.get('session_id','default')
        if provider!='codex': raise ValueError('This prototype supports Codex account login')
        if not isinstance(session,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}',session): raise ValueError('Invalid session')
        if action not in ('start','status','view','check','cancel'): raise ValueError('Unknown login action')
        with self.operations:
            try:
                self._ensure()
                if action in ('status','check'): self._check()
                if action=='start':
                    with self.lock:
                        if self.state in ('connected','awaiting_browser'): return self.snapshot(session)
                        self.session=session; self.state='starting'
                    result=self._rpc('account/login/start', {'type':'chatgptDeviceCode'})
                    url, code, ident=result.get('verificationUrl'), result.get('userCode'), result.get('loginId')
                    p=urlsplit(url or '')
                    if p.scheme!='https' or p.hostname!='auth.openai.com' or p.port not in (None,443) or p.username or p.password or p.path not in ('/codex/device','/device') or p.query or p.fragment:
                        raise RuntimeError('Unexpected verification URL')
                    if not isinstance(code,str) or not re.fullmatch(r'[A-Z0-9-]{4,32}',code) or not isinstance(ident,str):
                        raise RuntimeError('Invalid device login response')
                    with self.lock:
                        if self.state!='connected':
                            self.state='awaiting_browser'; self.url=url; self.code=code; self.login_id=ident
                            self.expires=time.time()+900
                            self.timer=threading.Timer(900,self._expire,args=(ident,session)); self.timer.daemon=True; self.timer.start()
                elif action=='cancel':
                    with self.lock:
                        if self.state=='awaiting_browser' and self.session!=session: raise ValueError('Login belongs to another session')
                        ident=self.login_id
                    if ident: self._rpc('account/login/cancel', {'loginId':ident})
                    with self.lock:
                        if self.state!='connected': self.state='cancelled'; self._clear_challenge()
            except ValueError: raise
            except Exception:
                with self.lock: self.state='failed'; self._clear_challenge()
            return self.snapshot(session, ui=action=='view')

    def _expire(self, ident, session):
        with self.lock:
            if self.login_id!=ident: return
        self.control({'action':'cancel','session_id':session})

    def close(self):
        with self.lock:
            self.closed=True; self._clear_challenge(); child=self.process
        if child:
            child.terminate()
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=3)
            child.stdin.close()
            if self.reader: self.reader.join(timeout=3)
