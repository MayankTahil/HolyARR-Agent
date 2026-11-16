#!/usr/bin/env python3
"""Discover running standalone-agent installations and attach their workbench."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def discover():
    # Select metadata explicitly: never return container environments or credentials.
    ids=subprocess.run(['docker','ps','-q','--filter','label=com.docker.compose.service=agent'],
                       check=True,capture_output=True,text=True,timeout=10).stdout.split()
    if not ids:return []
    fields={'project':'com.docker.compose.project',
            'directory':'com.docker.compose.project.working_dir',
            'files':'com.docker.compose.project.config_files'}
    template='{'+','.join('"'+key+'":{{json (index .Config.Labels "'+label+'")}}'
                          for key,label in fields.items())
    template+=',"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}"running"{{end}}}'
    output=subprocess.run(['docker','inspect','--format',template,*ids],
                          check=True,capture_output=True,text=True,timeout=10).stdout
    found=[]
    for line in output.splitlines():
        item=json.loads(line)
        if not item.get('project'):continue
        root=Path(item.get('directory') or '/nonexistent')
        files=[Path(p) for p in (item.get('files') or '').split(',') if p]
        script=root/'scripts/workbench.py'
        supported=(root.is_dir() and (root/'agent').is_file() and (root/'.env').is_file()
                   and script.is_file() and bool(files) and all(p.is_file() for p in files))
        if supported:
            supported='--attach-only' in script.read_text()
        item['compatible']=supported
        found.append(item)
    return sorted(found,key=lambda item:item['project'])


def show(items):
    if not items:
        print('No running standalone agent stacks found on the selected Docker context.')
        return
    for number,item in enumerate(items,1):
        note='' if item['compatible'] else ' [attach helper unavailable on this host]'
        print(f"{number:>2}. {item['project']}  · agent {item['health']}  · {item['directory']}{note}")


def choose(items,name=None):
    if name is not None:
        matches=[item for item in items if item['project']==name]
        if len(matches)!=1:
            raise SystemExit('Choose an exact, unique running Compose project from interrogation --list.')
        selected=matches[0]
    else:
        show(items)
        if not items:raise SystemExit(1)
        if not sys.stdin.isatty():
            raise SystemExit('Pass a project name, or run interrogation in a terminal to select one.')
        answer=input('Select a stack number (Enter cancels): ').strip()
        if not answer:raise SystemExit(0)
        if not answer.isdigit() or not 1<=int(answer)<=len(items):
            raise SystemExit('Invalid selection; no services changed.')
        selected=items[int(answer)-1]
    if not selected['compatible']:
        raise SystemExit('This stack needs a compatible host checkout with --attach-only. Run on its Docker host; do not redeploy the agent just to attach.')
    return selected


def attach(item,prepare=False,session=None):
    root=Path(item['directory'])
    env=dict(os.environ)
    # Use the running installation's labels, never a sibling checkout's defaults.
    env['COMPOSE_PROJECT_NAME']=item['project']
    env['COMPOSE_FILE']=os.pathsep.join(item['files'].split(','))
    command=[str(root/'agent'),'desk','--attach-only']
    if prepare:command.append('--prepare')
    if session:command+=['--session',session]
    print('Attaching to '+item['project']+' at '+str(root),flush=True)
    subprocess.run(command,cwd=root,env=env,check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name',nargs='?',help='running Compose project; omit for a terminal picker')
    output=parser.add_mutually_exclusive_group()
    output.add_argument('--list',action='store_true',help='list running agent installations')
    output.add_argument('--json',action='store_true',help='return installation metadata for a coding agent')
    output.add_argument('--names',action='store_true',help='compatible running project names for shell completion')
    parser.add_argument('--prepare',action='store_true',help='attach the sidecar without opening a terminal workspace')
    parser.add_argument('--session',help='select a conversation; omit to preserve the current selection')
    args=parser.parse_args()
    if args.name=='sandbox':
        raise SystemExit('Fresh provisioning is the /interrogation sandbox skill workflow. This terminal helper selects existing running installations; see the docs skill.')
    items=discover()
    if args.json:print(json.dumps(items,indent=2))
    elif args.names:
        for item in items:
            if item['compatible']:print(item['project'])
    elif args.list:show(items)
    else:attach(choose(items,args.name),args.prepare,args.session)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:raise SystemExit('Interrogation attachment cancelled; no request was replayed.') from None
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,OSError,ValueError) as error:
        # Captured Docker stderr/configuration is intentionally not echoed.
        raise SystemExit('Interrogation could not attach ('+type(error).__name__+'). Check Docker availability and interrogation --list.') from None
