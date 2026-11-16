"""Gemini CLI-owned manual OAuth in a private PTY; no custom token exchange."""
import fcntl
import json
import os
import pty
import struct
import subprocess
import termios
import threading
import time
from .provider_auth import ClaudeLogin
from .provider_settings import provider_home
from .configure import private_write


class GeminiLogin(ClaudeLogin):
    provider='gemini'
    def __init__(self,root,command=None,lifetime=300):
        super().__init__(root,command,lifetime)

    def _check(self):
        path=self.folder/'.gemini/oauth_creds.json'
        try:
            credentials=json.loads(path.read_text())
            # This is cached account readiness, not a successful model/tool call.
            connected=bool(credentials.get('access_token') and credentials.get('refresh_token') and
                           credentials.get('expiry_date',0)>time.time()*1000)
            path.chmod(0o600)
        except (OSError,ValueError,TypeError): connected=False
        if connected:
            self.state='connected';self._clear()
        elif self.state not in ('starting','awaiting_browser','verifying','cancelled','expired','failed'):
            self.state='credential_saved' if path.exists() else 'disconnected'
        return connected

    def _spawn(self,env):
        # Force only the official CLI's Google-account route; keys/Vertex variables
        # are excluded by account_env and never silently substitute billing modes.
        private_write(self.folder/'.gemini/settings.json',json.dumps({
            'security':{'auth':{'selectedType':'oauth-personal'}},
            'telemetry':{'enabled':False},'privacy':{'usageStatisticsEnabled':False},
            'advanced':{'autoConfigureMemory':False}}))
        work=self.folder/'login-work';work.mkdir(exist_ok=True,mode=0o700)
        master,slave=pty.openpty()
        try:
            flags=termios.tcgetattr(slave);flags[3]&=~termios.ECHO;termios.tcsetattr(slave,termios.TCSANOW,flags)
            fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',40,240,0,0))
            child=subprocess.Popen(self.command,stdin=slave,stdout=slave,stderr=slave,cwd=work,
                env=env,start_new_session=True)
            child.stdout=os.fdopen(master,'rb',buffering=0)
            child.stdin=os.fdopen(os.dup(master),'wb',buffering=0)
            return child
        except BaseException:
            os.close(master);raise
        finally:os.close(slave)

    def _after_start(self,child):
        def watch():
            while True:
                with self.lock:
                    if self.closed or self.process is not child:return
                    if self._check():
                        self._stop();self.state='connected';return
                time.sleep(0.2)
        threading.Thread(target=watch,daemon=True).start()

    def _inspect_output(self,buffer,child):
        # The CLI normally offers another code attempt. End the failed challenge
        # so a new attempt requires the owner's explicit action through the card.
        if any(text in buffer for text in ('Failed to authenticate with authorization code','Failed to authenticate with user code','Authentication timed out')):
            with self.lock:
                if self.process is child:self._stop();self.state='failed'
