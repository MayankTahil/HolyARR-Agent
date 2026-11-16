#!/usr/bin/env python3
"""Review and install exact skill bundles from the selected Docker-host checkout."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from agent_runtime.skills import bundle,describe


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['inspect','install','list','rollback','disable'])
    parser.add_argument('path',nargs='?',type=Path);parser.add_argument('--name');parser.add_argument('--sha256')
    args=parser.parse_args()
    payload=None
    if args.command in ('inspect','install'):
        if not args.path:parser.error('A skill directory is required')
        files=bundle(args.path);info=describe(files)
        if args.command=='inspect':print(json.dumps(info,indent=2));return
        if args.sha256!=info['digest']:parser.error('Review all listed files, then supply their exact --sha256 digest')
        payload=json.dumps(files)
    command=['docker','compose','exec','-T','agent','python3','-m','agent_runtime.skills',args.command]
    if args.sha256:command+=['--sha256',args.sha256]
    if args.name:command+=['--name',args.name]
    result=subprocess.run(command,cwd=ROOT,input=payload,text=True,capture_output=True)
    if result.returncode:raise SystemExit('Skill operation failed; inspect the selected installation. No automatic retry.')
    print(result.stdout,end='')


if __name__=='__main__':main()
