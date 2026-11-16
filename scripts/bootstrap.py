#!/usr/bin/env python3
"""Idempotently create local config; never print credentials."""
import os
import re
import secrets
from pathlib import Path


def initialize(root):
    root=Path(root)
    target=root/'.env'
    if target.is_symlink(): raise ValueError('Refusing symlink .env')
    text=target.read_text() if target.exists() else (root/'.env.example').read_text()
    for name in ('AGENT_API_TOKEN','MEMORY_TOKEN','NEO4J_PASSWORD','WORKBENCH_TOKEN'):
        pattern=rf'^{name}=(.*)$'
        match=re.search(pattern,text,re.M)
        if not match:
            text+='\n'+name+'='+secrets.token_urlsafe(32)+'\n'
        elif not match.group(1).strip().strip("\"'"):
            text=re.sub(pattern,name+'='+secrets.token_urlsafe(32),text,flags=re.M)
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as output:
        os.fchmod(output.fileno(),0o600)
        output.write(text)
    (root/'work').mkdir(exist_ok=True)


if __name__=='__main__':
    initialize(Path(__file__).resolve().parents[1])
    print('Private .env is ready. Set LLM_BASE_URL, LLM_MODEL and optional API keys, then run ./agent up.')
