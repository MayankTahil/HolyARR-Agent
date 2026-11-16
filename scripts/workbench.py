#!/usr/bin/env python3
"""Zellij workspace and dependency-free terminal client for the optional sidecar."""
import argparse
import curses
import fcntl
import hashlib
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT/'private/workbench'
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
ESCAPES = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f]')
DEFAULT = {'session':'sandbox','project':'default','run':'latest'}
TITLES = {'chat':'CONVERSATION','timeline':'LIVE ACTIVITY','trace':'TRACE EXPLORER','runs':'RUN HISTORY',
          'memory':'EXPERIENCE JOURNAL','reflection':'REFLECTION & PREFERENCES',
          'tasks':'SCHEDULED WORK','health':'SERVICE STATUS','files':'SOURCE WORKSPACE'}
WORKSPACE_TABS = {
    '01 Cockpit': [('chat','Conversation'),('timeline','Live activity'),('health','Services')],
    '02 Evidence': [('trace','Tool arguments & results'),('runs','Select a saved run')],
    '03 Memory': [('memory','Journal & evidence'),('reflection','Reflection & preferences')],
    '04 Operations': [('tasks','Task definitions & receipts'),('health','Service status')],
    '05 Develop': [('shell','Agent shell · /workspace'),('files','Repository & commands')],
}
SERVICES = {'agent','memory','neo4j','knowledge','dreamer','workbench'}


def state(update=None, *, root=None):
    private = Path(root)/'private/workbench' if root is not None else PRIVATE
    private.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (private/'selection.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            value = {**DEFAULT,**json.loads((private/'selection.json').read_text())}
        except (OSError,ValueError):
            value = dict(DEFAULT)
        if update:
            if set(update)-set(DEFAULT) or any(not ID.fullmatch(v) for v in update.values()):
                raise ValueError('Use 1–64 letters, digits, dots, underscores or hyphens.')
            value.update(update)
            temp = private/'selection.tmp'
            temp.write_text(json.dumps(value)); temp.chmod(0o600)
            temp.replace(private/'selection.json')
        return value


def config():
    values = {}
    for line in (ROOT/'.env').read_text().splitlines():
        key,sep,value = line.partition('=')
        if sep and key in ('WORKBENCH_TOKEN','WORKBENCH_PORT'):
            values[key] = value.strip().strip("\"'")
    token = os.environ.get('WORKBENCH_TOKEN',values.get('WORKBENCH_TOKEN',''))
    port = os.environ.get('WORKBENCH_PORT',values.get('WORKBENCH_PORT','8790'))
    if not port.isdigit() or not 1024 <= int(port) <= 65535 or len(token) < 24:
        raise ValueError('Run ./agent init and configure a valid WORKBENCH_PORT.')
    return 'http://127.0.0.1:'+port,token


def request(route, body=None, timeout=8):
    base,token = config()
    req = Request(base+route,data=json.dumps(body).encode() if body is not None else None,
                  headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    try:
        with urlopen(req,timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            message = json.loads(error.read(4096)).get('error','Request failed')
        except ValueError:
            message = 'Request failed'
        error.close()
        raise RuntimeError(str(error.code)+': '+message) from None


def snapshot():
    return request('/v1/snapshot?'+urlencode(state()))


def age(timestamp):
    if not isinstance(timestamp,(float,int)):
        return '—'
    seconds = max(0,int(time.time()-timestamp))
    return f'{seconds}s ago' if seconds<60 else f'{seconds//60}m ago' if seconds<3600 else f'{seconds//3600}h ago'


def safe(value):
    return ESCAPES.sub('',str(value))


def rows(view, data, detail=False):
    """Semantic text/color rows, kept separate from terminal rendering for tests."""
    out = []
    def add(text='',color=1):
        for line in safe(text).split('\n'):
            out.append((line,color))
    selection = data.get('selection',DEFAULT)
    trace = data.get('trace')
    if view == 'chat':
        if not data.get('messages'):
            add('Your workspace agent, with evidence beside it.',2)
            add('')
            add('Give it a task. Watch its tool calls in Live Activity.')
            add('Inspect arguments and results in the Evidence tab.')
            add('')
            add('Try: Inspect /workspace and tell me what is available.')
            add('')
            add('/session NAME  /project NAME  /run ID  /export  /help',5)
            add('Enter sends · Ctrl+e inserts a newline · PgUp scrolls',5)
        for message in data.get('messages',[]):
            add('')
            add('YOU' if message['role']=='user' else 'AGENT',2 if message['role']=='user' else 4)
            add(message['text'])
    elif view in ('timeline','trace'):
        if not trace:
            add('No traced run for this conversation yet.',5)
            add('Send a message, or select a saved run in Evidence.')
        else:
            add(trace['id'],2)
            add(f"{trace['state'].upper()} · {trace['tools']} tools · {trace['tool_errors']} tool errors",6 if trace['tool_errors'] else 3)
            add('Settled describes execution, not outcome correctness.',5)
            if trace.get('truncated'):
                add('Showing the bounded tail of a long trace.',7)
            for i,event in enumerate(trace.get('timeline',[]),1):
                if event['kind']=='tool':
                    status = event.get('state','unknown')
                    add('')
                    duration = f" · {event['duration_ms']}ms" if event.get('duration_ms') is not None else ''
                    add(f"{i:02d}  {event.get('name','tool')}  [{status}]{duration}",6 if status=='error' else 3 if status=='ok' else 7)
                    if view=='trace':
                        add('INPUT  '+event.get('args',''),5)
                        add('OUTPUT '+event.get('result',''),1)
                    else:
                        add(event.get('args','')[:220],5)
                else:
                    add('')
                    add(f'{i:02d}  AGENT EXPLANATION',4)
                    add(event.get('text','') if view=='trace' else event.get('text','')[:260])
            if view=='trace' and trace.get('stderr'):
                add('');add('PROCESS DIAGNOSTICS',7);add(trace['stderr'],5)
    elif view=='runs':
        add('Select a run with ↑/↓ and Enter.',5)
        add('Selection follows its conversation across all panes.',5)
        for run in data.get('runs',[]):
            add(f"{run['id']}  {run['state']}",6 if run['tool_errors'] else 2)
            add(f"  {run.get('session_id','?')} · {run['tools']} tools · {run['tool_errors']} errors · {age(run['updated'])}",5)
        if trace:
            add(''); add('REPORTED TOKEN USAGE',4)
            add('  '.join(f'{k} {v:,}' for k,v in trace['usage'].items()))
            add('Cost: unavailable (provider pricing is not configured).',5)
    elif view=='memory':
        memory = data.get('memory',{})
        add('PROJECT  '+selection['project'],2)
        add('Recorded labels are agent claims, not independent proof.',7)
        if memory.get('projects'):
            add('Projects: '+', '.join(f"{p['project']} ({p['count']})" for p in memory['projects']),5)
        if memory.get('note'):add(memory['note'],5)
        if memory.get('error'):
            add('Journal unavailable: '+memory['error'],6)
        for item in memory.get('items',[]):
            payload = item['payload']; add('')
            add(f"{item['lifecycle'].upper()} · {payload.get('status','')} · generation {item['generation']}",3 if item['lifecycle']=='active' else 5)
            add(item['id'],5)
            add(payload.get('goal',''),2)
            add(payload.get('result',''))
            if payload.get('action'):add('Action: '+payload['action'],5)
            add('Evidence: '+payload.get('evidence',''),5)
            if payload.get('lesson'):add('Lesson: '+payload['lesson'],4)
        if not memory.get('items'):
            add(''); add('No recorded experiences in this project.')
            add('Use /project NAME in Conversation to inspect another.',5)
    elif view=='reflection':
        reflection = data.get('reflection',{}); cfg=reflection.get('config',{})
        add('SCHEDULE '+('ENABLED' if cfg.get('enabled') else 'PAUSED'),3 if cfg.get('enabled') else 7)
        add(f"{cfg.get('schedule','—')}  {cfg.get('timezone','—')}",5)
        add(''); add('EXPLICIT PREFERENCES',4)
        preferences=reflection.get('profile',{}).get('items',[])
        if not preferences:
            add('No learned preferences.')
        for pref in preferences:
            add(('ON  ' if pref.get('enabled') else 'OFF ')+pref.get('text',''))
            add('Source: '+pref.get('evidence',{}).get('source_id','unknown'),5)
        add(''); add('REFLECTION RECEIPTS',4)
        for run in reflection.get('runs',[]):
            add(run.get('id','—'),5)
            add(f"{run.get('status','?')} · {len(run.get('proposals',[]))} proposals · {len(run.get('rejected',[]))} rejected",6 if run.get('status')=='failed' else 3)
            if run.get('error'):
                add(run['error'],6)
            for attempt in run.get('proposal_attempts',[]):
                add('  '+attempt['child_run_id']+' · '+attempt.get('validation_error','validated'),5)
            for proposal in run.get('proposals',[]):
                add('  '+proposal.get('text',''))
    elif view=='tasks':
        tasks=data.get('tasks',{})
        add('TASK DEFINITIONS',4)
        for job in tasks.get('jobs',[]):
            add(''); add(('ENABLED  ' if job['enabled'] else 'PAUSED   ')+job['name'],3 if job['enabled'] else 7)
            add(job['id'],5); add(job['schedule']+' · '+job['timezone'])
            add(job['prompt'],5)
        add(''); add('EXECUTION RECEIPTS',4)
        add('Completed = a final answer, not independent verification.',7)
        for run in tasks.get('runs',[]):
            add(''); add(run.get('name','')+' · '+run['status'],6 if 'fail' in run['status'] else 2)
            add(run['id'],5)
            if run.get('agent_run_id'):add('Trace: '+run['agent_run_id'],5)
            add(run.get('answer',run.get('error','Waiting for execution.')))
    elif view=='health':
        add('PROCESS REACHABILITY',4)
        for service in data.get('health',[]):
            add(f"{'●' if service['state']=='reachable' else '○'}  {service['name']:<10} {service['state']}",3 if service['state']=='reachable' else 6)
        add(''); add('BACKEND',4); add(data.get('model','—'))
        add(''); add('PROJECTION QUEUE',4)
        for item in data.get('memory',{}).get('projections',[]):
            add(f"{item['target']:<7} {item['status']:<12} {item['count']}",6 if item['status']=='incomplete' else 5)
        add(''); add('Health checks do not test inference or task quality.',5)
        add('Read-only state mounts · no Docker socket',5)
    elif view=='files':
        add(str(ROOT),2)
        add(''); add('LOCAL CHANGES',4)
        add(data.get('git_status','No tracked changes.'),1)
        add(''); add('DIFF SUMMARY',4); add(data.get('git_diff',''))
        add(''); add('HOST OPERATOR COMMANDS',4)
        add('Run from a host terminal in the repository above.',5)
        for command in ('./agent check','./agent observe --session-id sandbox','./agent observe --run-id latest',
                        './agent dream \'{"action":"status"}\'','./agent schedule','./agent desk --stop'):
            add(command,5)
        add(''); add('Artifacts: work/  ·  private exports: private/workbench/exports/',5)
    return out


class Pane:
    def __init__(self,view):
        self.view=view; self.data={}; self.last_ok=0; self.error='Connecting to workbench…'
        self.updates=queue.Queue(); self.stop=threading.Event(); self.offset=0; self.selected=0
        self.input=''; self.cursor=0; self.busy=False; self.note=''; self.help=False
        self.esc=''; self.pasting=False

    def poll(self):
        while not self.stop.is_set():
            try:
                value=snapshot()
                if self.view=='files':
                    for key,args in [('git_status',['git','status','--short']),('git_diff',['git','diff','--stat'])]:
                        result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=3)
                        value[key]=result.stdout[:12000]
                self.updates.put(('snapshot',value))
            except Exception as error:
                self.updates.put(('error',safe(str(error))[:180]))
            self.stop.wait(2)

    def send(self,prompt,session):
        try:
            result=request('/v1/chat',{'message':prompt,'session_id':session},timeout=660)
            self.updates.put(('answer',result))
        except Exception as error:
            self.updates.put(('send_error',(safe(str(error))[:250],prompt)))

    def submit(self):
        text=self.input.strip()
        if not text:
            return
        if text.startswith('/'):
            command,_,value=text.partition(' '); value=value.strip()
            try:
                if command in ('/session','/project','/run'):
                    if self.busy and command=='/session':
                        raise ValueError('Wait for the current turn before switching conversation.')
                    update={command[1:]:value}
                    if command=='/session':update['run']='latest'
                    state(update); self.data={}; self.offset=0
                    self.note='Selection updated.'
                elif command=='/export':
                    directory=PRIVATE/'exports';directory.mkdir(mode=0o700,exist_ok=True)
                    path=directory/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns())[-6:]+'.json')
                    with path.open('x') as f:json.dump(self.data,f,indent=2)
                    path.chmod(0o600);self.note='Saved '+str(path.relative_to(ROOT))
                elif command=='/help':self.help=not self.help
                elif command=='/quit':self.stop.set()
                else:raise ValueError('Commands: /session /project /run /export /help /quit')
            except (OSError,ValueError) as error:self.note=str(error)
            self.input='';self.cursor=0;return
        if self.busy:
            self.note='A turn is in progress. Keep this draft until it finishes.';return
        self.busy=True;self.note='Working — live tool evidence appears in the adjacent pane.'
        self.help=False;self.offset=0;self.input='';self.cursor=0
        chosen=state({'run':'latest'})
        threading.Thread(target=self.send,args=(text,chosen['session']),daemon=True).start()

    def key(self,key):
        if isinstance(key,str) and (self.esc or key=='\x1b'):
            self.esc+=key
            if self.esc=='\x1b[200~':self.pasting=True;self.esc=''
            elif self.esc=='\x1b[201~':self.pasting=False;self.esc=''
            elif len(self.esc)>8 or (len(self.esc)>1 and not any(x.startswith(self.esc) for x in ('\x1b[200~','\x1b[201~'))):self.esc=''
            return
        from_top=self.view in ('health','runs','files')
        def scroll(delta):self.offset=max(0,self.offset+(delta if from_top else -delta))
        if key==curses.KEY_PPAGE:scroll(-10);return
        if key==curses.KEY_NPAGE:scroll(10);return
        if self.view!='chat':
            if key in ('q','\x03'):self.stop.set()
            elif key in ('k',curses.KEY_UP):
                if self.view=='runs':self.selected=max(0,self.selected-1)
                else:scroll(-1)
            elif key in ('j',curses.KEY_DOWN):
                if self.view=='runs':self.selected=min(max(0,len(self.data.get('runs',[]))-1),self.selected+1)
                else:scroll(1)
            elif key=='g':self.offset=0 if from_top else 100000
            elif key=='G':self.offset=100000 if from_top else 0
            elif key in ('\n','\r') and self.view=='runs' and self.data.get('runs'):
                run=self.data['runs'][self.selected]
                state({'run':run['id'],'session':run.get('session_id') or state()['session']})
                self.note='Pinned '+run['id']+' · /run latest to follow new turns'
            return
        if key in ('\n','\r') and not self.pasting:self.submit()
        elif key=='\x03':self.input='';self.cursor=0;self.note='Input cleared. Any running turn continues.'
        elif key=='\x15':self.input='';self.cursor=0
        elif key in (curses.KEY_BACKSPACE,'\x7f','\b'):
            self.input=self.input[:max(0,self.cursor-1)]+self.input[self.cursor:];self.cursor=max(0,self.cursor-1)
        elif key==curses.KEY_LEFT:self.cursor=max(0,self.cursor-1)
        elif key==curses.KEY_RIGHT:self.cursor=min(len(self.input),self.cursor+1)
        elif key==curses.KEY_HOME:self.cursor=0
        elif key==curses.KEY_END:self.cursor=len(self.input)
        elif isinstance(key,str) and (key.isprintable() or key=='\x05' or (self.pasting and key in '\n\r\t')):
            value='\n' if key in ('\x05','\r') else key
            if len(self.input)<16000:
                self.input=self.input[:self.cursor]+value+self.input[self.cursor:];self.cursor+=len(value)

    def draw(self,screen):
        height,width=screen.getmaxyx();screen.erase()
        if height<8 or width<20:return
        def put(y,text,color=1,x=1):
            if 0<=y<height:
                try:screen.addnstr(y,x,safe(text),max(0,width-x-1),curses.color_pair(color))
                except curses.error:pass
        put(0,' AGENT LAB  /  '+TITLES[self.view],2)
        chosen=state()
        put(1,f" {chosen['session']}  ·  {chosen['project']}  ·  {'LIVE' if self.last_ok and not self.error else 'OFFLINE'}",5)
        put(2,'─'*(width-2),5)
        input_height=5 if self.view=='chat' else 0
        body_height=max(1,height-5-input_height)
        content=rows(self.view,self.data)
        if self.help:
            content=[(line,2 if line.startswith('/') else 1) for line in (
                '/session NAME — resume or start a conversation\n/project NAME — inspect a memory namespace\n'
                '/run ID — pin a trace; /run latest follows this session\n/export — save the current redacted snapshot\n'
                '/help — toggle this help\n/quit — close this pane\n\n'
                'Enter sends. Ctrl+e inserts a newline. Ctrl+u clears.\n'
                'Paste is bracketed: pasted newlines do not send.\n'
                'PgUp/PgDn scroll. Ctrl+p then f zooms a pane.\n'
                'Ctrl+t then 1–5 selects a tab. Ctrl+o then d detaches.\n\n'
                'Closing the interface does not cancel a running agent.\n'
                'The sidecar never calls a model while observing.\n'
                'Known credentials and terminal control sequences are masked.').splitlines()]
        lines=[];selected_line=None
        for index,(text,color) in enumerate(content):
            if self.view=='runs' and index>=2 and (index-2)//2==self.selected and index<2+2*len(self.data.get('runs',[])):
                if (index-2)%2==0:selected_line=len(lines)
                text=('› ' if (index-2)%2==0 else '  ')+text;color=7
            lines.extend((line,color) for line in (textwrap.wrap(text,max(8,width-3),replace_whitespace=False,drop_whitespace=False) or ['']))
        if self.view in ('health','runs','files'):
            if self.view=='runs' and selected_line is not None:
                if selected_line<self.offset:self.offset=selected_line
                elif selected_line>=self.offset+body_height:self.offset=selected_line-body_height+2
            start=min(self.offset,max(0,len(lines)-body_height))
        else:
            self.offset=min(self.offset,max(0,len(lines)-body_height))
            start=max(0,len(lines)-body_height-self.offset)
        for y,(line,color) in enumerate(lines[start:start+body_height],3):put(y,line,color)
        note=self.error or self.note or ('Updated '+age(self.last_ok) if self.last_ok else 'Connecting…')
        put(height-2,note,6 if self.error else 5)
        put(height-1,'PgUp/PgDn scroll · /help' if self.view=='chat' else '↑/↓ browse · Enter select' if self.view=='runs' else 'j/k scroll · G follow latest',5)
        if self.view=='chat':
            top=height-7
            put(top,'─'*(width-2),5)
            put(top+1,('● WORKING  ' if self.busy else '› MESSAGE  ')+'Enter send · Ctrl+e newline',7 if self.busy else 2)
            before=self.input[:self.cursor]
            def wrap_input(value):
                return [part for line in value.split('\n') for part in ([line[i:i+max(1,width-4)] for i in range(0,len(line),max(1,width-4))] or [''])]
            all_lines=wrap_input(self.input);cursor_lines=wrap_input(before)
            cursor_y=len(cursor_lines)-1;start_input=max(0,cursor_y-2)
            for i,line in enumerate(all_lines[start_input:start_input+3]):put(top+2+i,line,1,2)
            try:
                curses.curs_set(1)
                screen.move(top+2+min(2,cursor_y-start_input),min(width-2,2+len(cursor_lines[-1])))
            except curses.error:pass
        else:
            try:curses.curs_set(0)
            except curses.error:pass
        screen.refresh()

    def run(self,screen):
        curses.start_color()
        background=0
        try:curses.use_default_colors();background=-1
        except curses.error:pass
        palette=[252,81,114,147,244,203,221]
        if curses.has_colors():
            for i,color in enumerate(palette,1):curses.init_pair(i,color if curses.COLORS>=256 else [7,6,2,5,7,1,3][i-1],234 if curses.COLORS>=256 else background)
        screen.bkgd(' ',curses.color_pair(1));screen.keypad(True);screen.timeout(100)
        if self.view=='chat':sys.stdout.write('\x1b[?2004h');sys.stdout.flush()
        threading.Thread(target=self.poll,daemon=True).start()
        try:
            while not self.stop.is_set():
                while not self.updates.empty():
                    kind,value=self.updates.get()
                    if kind=='snapshot':self.data=value;self.last_ok=time.time();self.error=''
                    elif kind=='error':self.error='OFFLINE · '+value
                    elif kind=='answer':self.busy=False;self.note='Turn finished · '+value.get('run_id','')
                    elif kind=='send_error':
                        self.busy=False;self.note=value[0]
                        if not self.input:self.input=value[1];self.cursor=len(self.input)
                try:
                    self.draw(screen)
                    self.key(screen.get_wch())
                except curses.error:pass
                except KeyboardInterrupt:self.key('\x03')
        finally:
            self.stop.set()
            if self.view=='chat':sys.stdout.write('\x1b[?2004l');sys.stdout.flush()


def layout(only=None):
    def pane(view,name,size=None,focus=False):
        props=f' name={json.dumps(name)}'+(f' size="{size}%"' if size else '')+(' focus=true' if focus else '')
        return f'pane{props} command={json.dumps(sys.executable)} {{ args {json.dumps(str(Path(__file__).resolve()))} "pane" "{view}"; }}'
    tabs = [f'''
    tab name="01 Cockpit" focus=true split_direction="vertical" {{
        {pane('chat','Conversation',60,True)}
        pane split_direction="horizontal" {{
            {pane('timeline','Live activity',62)}
            {pane('health','Services')}
        }}
    }}''',f'''
    tab name="02 Evidence" split_direction="vertical" {{
        {pane('trace','Tool arguments & results',68)}
        {pane('runs','Select a saved run')}
    }}''',f'''
    tab name="03 Memory" split_direction="vertical" {{
        {pane('memory','Journal & evidence',60)}
        {pane('reflection','Reflection & preferences')}
    }}''',f'''
    tab name="04 Operations" split_direction="vertical" {{
        {pane('tasks','Task definitions & receipts',65)}
        {pane('health','Service status')}
    }}''',f'''
    tab name="05 Develop" split_direction="vertical" {{
        pane name="Agent shell · /workspace" size="60%" command={json.dumps(str(ROOT/'agent'))} {{ args "shell"; }}
        {pane('files','Repository & commands')}
    }}''']
    return f'''layout {{
    cwd {json.dumps(str(ROOT))}
    default_tab_template {{
        pane size=1 borderless=true {{ plugin location="zellij:tab-bar"; }}
        children
        pane size=2 borderless=true {{ plugin location="zellij:status-bar"; }}
    }}
''' + '\n'.join(body for name,body in zip(WORKSPACE_TABS,tabs) if only is None or only==name) + '\n}'


def ensure_services(attach_only=False):
    """Recover the workspace, or attach diagnostics to an already running core."""
    if not shutil.which('docker'):
        raise SystemExit('Docker CLI is missing. Install Docker with Compose on this host.')
    engine = subprocess.run(['docker','info','--format','{{.ServerVersion}}'],
                            capture_output=True,text=True,timeout=15)
    if engine.returncode:
        raise SystemExit('Docker is unavailable. Start Docker Desktop/OrbStack or the host Docker service, then reopen the workspace.')
    compose = ['docker','compose','--profile','workbench']
    PRIVATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (PRIVATE/'startup.lock').open('a') as startup:
        fcntl.flock(startup,fcntl.LOCK_EX)
        if not attach_only:
            subprocess.run([sys.executable,str(ROOT/'scripts/bootstrap.py')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        else:
            # Observation must not regenerate credentials or initialize another stack.
            try:config()
            except (OSError,ValueError):
                raise SystemExit('Attach needs the existing installation’s .env and a valid WORKBENCH_TOKEN/WORKBENCH_PORT. Configure only missing sidecar settings; do not replace core credentials.') from None
        configured = subprocess.run(compose+['config','-q'],cwd=ROOT,capture_output=True,text=True)
        if configured.returncode:
            raise SystemExit('Compose configuration is invalid. Configure .env (LLM_BASE_URL and LLM_MODEL), then run docker compose config -q for details.')
        status = subprocess.run(compose+['ps','-a','--format','json'],cwd=ROOT,check=True,capture_output=True,text=True)
        raw = status.stdout.strip()
        records = json.loads(raw) if raw.startswith('[') else [json.loads(line) for line in raw.splitlines()]
        ready = {item['Service'] for item in records if item.get('State')=='running' and item.get('Health') in ('healthy','',None)}
        if attach_only and not SERVICES-{'workbench'} <= ready:
            missing=', '.join(sorted(SERVICES-{'workbench'}-ready))
            raise SystemExit('Attach requires a running, ready core. Not ready: '+missing+'. No services were started. Use normal ./agent desk only if core recovery is intended.')
        if SERVICES <= ready:
            print('Agent services and workbench are ready.',flush=True)
            return
        print('Attaching workbench only; leaving core containers running…' if attach_only else
              'Starting missing/stopped agent services and workbench; preserving existing containers…',flush=True)
        try:
            command=compose+['up','-d','--wait','--wait-timeout','180','--no-recreate']
            if attach_only:command+=['--no-deps','workbench']
            subprocess.run(command,cwd=ROOT,check=True)
        except subprocess.CalledProcessError:
            if attach_only:
                raise SystemExit('Workbench did not become ready. Inspect ./agent logs workbench; core recovery was not requested. Do not restart the agent or replay messages to fix attachment.') from None
            raise SystemExit('Services did not become ready. Inspect ./agent status and ./agent logs; existing state was retained. Use ./agent up for a deliberate rebuild.') from None


def repair_workspace(name):
    """Restore standard tabs/panes, without replacing live processes or user tabs."""
    def action(*args):
        return subprocess.run(['zellij','--session',name,'action',*args],
                              cwd=ROOT,check=True,capture_output=True,text=True).stdout
    tabs = json.loads(action('list-tabs','--json','--all'))
    panes = json.loads(action('list-panes','--json','--all'))
    for position,(title,views) in enumerate(WORKSPACE_TABS.items()):
        tab = next((item for item in tabs if item['name']==title),None)
        if tab is None:
            target=PRIVATE/f'restore-{position+1}.kdl';target.write_text(layout(title))
            tab_id=action('new-tab','--layout',str(target)).strip()
            fresh=json.loads(action('list-tabs','--json','--all'))
            created=next(item for item in fresh if str(item['tab_id'])==tab_id)
            distance=created['position']-min(position,len(fresh)-1)
            for _ in range(abs(distance)):
                action('move-tab','--tab-id',tab_id,'left' if distance>0 else 'right')
            print('Restored '+title,flush=True)
            continue
        for view,label in views:
            command = [str(ROOT/'agent'),'shell'] if view=='shell' else [sys.executable,str(ROOT/'scripts/workbench.py'),'pane',view]
            candidates=[p for p in panes if not p['is_plugin'] and p.get('tab_id')==tab['tab_id'] and p['title']==label]
            if not candidates:
                action('new-pane','--tab-id',str(tab['tab_id']),'--name',label,'--cwd',str(ROOT),'--',*command)
                print('Restored '+label,flush=True)
            else:
                for pane in candidates:
                    saved=pane.get('terminal_command') or ''
                    owned = saved==' '.join(command) if view=='shell' else saved.endswith(' '.join(command[1:]))
                    if pane['exited'] and owned:
                        action('send-keys','--pane-id','terminal_'+str(pane['id']),'Enter')
                        print('Reopened '+label,flush=True)


def terminal_profile(name=None, install=False):
    """Generate a checkout-specific iTerm profile without starting any services."""
    if install and sys.platform != 'darwin':
        raise SystemExit('iTerm installation requires macOS. Run ./agent desk in your host terminal instead.')
    identity = hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
    profile = {'Name':name or f'Agent Workspace — {ROOT.name} ({identity})',
               'Guid':str(uuid.uuid5(uuid.NAMESPACE_URL, ROOT.as_uri()+'#agent-workspace')),
               'Custom Command':'Yes',
               'Command':shlex.join(['/bin/sh',str(ROOT/'terminal/Agent Workspace.command')]),
               'Custom Directory':'Yes', 'Working Directory':str(ROOT),
               'Initial Text':'', 'Columns':170, 'Rows':50, 'Terminal Type':'xterm-256color'}
    target = (Path.home()/'Library/Application Support/iTerm2/DynamicProfiles'/f'agent-workspace-{identity}.json'
              if install else PRIVATE/'iterm-profile.json')
    if target.exists():
        try:
            previous = json.loads(target.read_text())['Profiles']
            owned = len(previous)==1 and previous[0]['Guid']==profile['Guid']
        except (ValueError, KeyError, TypeError):
            owned = False
        if not owned:
            raise SystemExit(f'Refusing to replace an unrelated or invalid profile: {target}')
    target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Stage outside the watched DynamicProfiles directory before publishing.
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w',dir=target.parent.parent,delete=False) as output:
        temporary = Path(output.name)
        json.dump({'Profiles':[profile]},output,indent=2); output.write('\n')
    try:
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f'Profile: {profile["Name"]}\nFile: {target}')
    print('Open it from iTerm’s Profiles menu.' if install else
          'On macOS, run ./agent desk profile --install to add it to iTerm.')
    return target


def launch(args):
    if args.stop:
        subprocess.run(['docker','compose','--profile','workbench','stop','workbench'],cwd=ROOT,check=True)
        print('Workbench stopped. Core agent services remain running.');return
    if not args.prepare and not shutil.which('zellij'):
        raise SystemExit('Install Zellij first, then run ./agent desk again.')
    if args.session:state({'session':args.session,'run':'latest'})
    if not args.no_start:
        ensure_services(attach_only=args.attach_only)
    if args.prepare:return
    PRIVATE.mkdir(parents=True,exist_ok=True,mode=0o700)
    target=PRIVATE/'layout.kdl';target.write_text(layout())
    name='agent-desk-'+hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
    if args.check:
        subprocess.run(['zellij','--config',str(ROOT/'terminal/zellij.kdl'),'setup','--check'],check=True)
        print('Layout:',target);return
    sessions=subprocess.run(['zellij','list-sessions','--short'],capture_output=True,text=True)
    command=['zellij','--config',str(ROOT/'terminal/zellij.kdl')]
    if name in sessions.stdout.splitlines():
        with (PRIVATE/'repair.lock').open('a') as repair:
            fcntl.flock(repair,fcntl.LOCK_EX)
            repair_workspace(name)
        command+=['attach',name]
    else:
        command+=['--session',name,'--new-session-with-layout',str(target)]
    if not sys.stdin.isatty():
        raise SystemExit('Interactive attachment needs a terminal. Run ./agent desk --no-start there.')
    os.execvp(command[0],command)


def main():
    os.umask(0o077)
    if os.environ.get('TERM','dumb') in ('dumb','unknown',''):
        os.environ['TERM']='xterm-256color'
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',nargs='?',choices=['launch','pane','snapshot','profile'],default='launch')
    parser.add_argument('view',nargs='?',choices=list(TITLES))
    parser.add_argument('--session')
    lifecycle=parser.add_mutually_exclusive_group()
    lifecycle.add_argument('--no-start',action='store_true')
    lifecycle.add_argument('--stop',action='store_true')
    lifecycle.add_argument('--attach-only',action='store_true',help='start only the sidecar; require an already ready core')
    parser.add_argument('--prepare',action='store_true',help='ensure services without opening Zellij (no terminal needed)')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--install',action='store_true',help='install the generated iTerm profile (macOS only)')
    parser.add_argument('--name',help='display name for the generated iTerm profile')
    args=parser.parse_args()
    if args.prepare and (args.no_start or args.stop or args.check):
        parser.error('--prepare cannot be combined with --no-start, --stop or --check')
    if (args.prepare or args.attach_only) and args.command!='launch':
        parser.error('--prepare and --attach-only require launch')
    if args.command=='profile':
        if args.view or args.session or args.no_start or args.stop or args.check:
            parser.error('profile accepts only --install and --name')
        terminal_profile(args.name,args.install)
    elif args.install or args.name is not None:
        parser.error('--install and --name require the profile command')
    elif args.command=='pane':
        if not args.view:parser.error('pane requires a view')
        curses.wrapper(Pane(args.view).run)
    elif args.command=='snapshot':print(json.dumps(snapshot(),indent=2))
    else:launch(args)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:
        raise SystemExit('Workspace interrupted. Reopen it to reconnect; no agent message was retried.') from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
        raise SystemExit('Workspace could not open: '+str(error)) from None
