#!/usr/bin/env python3
"""Opt-in bounded gateway checks. Run in an isolated container with explicit credentials.

Creates synthetic files in a new private report directory, calls the configured
Claude/Perplexity providers once each, and prints metadata only. Retains failures
and receipts. Does not log in or alter existing connections.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,help='Private directory for retained run evidence, outside source control')
    args=parser.parse_args()
    output=Path(args.output).resolve();output.mkdir(parents=True,exist_ok=True,mode=0o700)
    reports=[]
    directory=tempfile.mkdtemp(prefix='providers-live-',dir=output)
    try:
        root=Path(directory); workspace=root/'workspace'; workspace.mkdir()
        marker=uuid.uuid4().hex
        (workspace/'fixture.txt').write_text(marker+'\n')
        briefs={
            'claude':'Use your Read tool to read fixture.txt in the current workspace and return exactly its content. Do not edit anything.',
            'research':'What does HTTP status 404 mean? Answer in one sentence and cite an authoritative source.',
        }
        for service,prompt in briefs.items():
            prefix='CLAUDE' if service=='claude' else 'PERPLEXITY'
            if not os.environ.get(prefix+'_API_KEY'):
                reports.append({'service':service,'state':'unconfigured'});continue
            brief=workspace/(service+'.txt');brief.write_text(prompt)
            state=root/service;state.mkdir()
            env=dict(os.environ,PI_OS_ADMIN_HOME=str(state),AGENT_WORKSPACE=str(workspace),PYTHONDONTWRITEBYTECODE='1')
            result=subprocess.run([sys.executable,'-m','pi_os_admin.delegates',service,'--workspace',str(workspace),
                '--prompt-file',str(brief),'--timeout','60'],capture_output=True,text=True,env=env,timeout=80)
            try:value=json.loads(result.stdout if result.returncode==0 else result.stderr)
            except ValueError:value={}
            report={'service':service,'exit_code':result.returncode,'complete':value.get('complete',False),
                    'auth_mode':value.get('auth_mode'),'run_id':value.get('run_id')}
            if service=='claude': report['fixture_read_verified']=value.get('answer','').strip()==marker
            else:report['source_count']=len(value.get('sources',[]))
            if result.returncode:
                report['error_type']=value.get('error','unparsed')
                diagnostic=result.stderr[-2000:]
                for name,secret in os.environ.items():
                    if len(secret)>=8 and any(part in name for part in ('KEY','TOKEN','PASSWORD')):
                        diagnostic=diagnostic.replace(secret,'[REDACTED]')
                report['diagnostic']=diagnostic
            reports.append(report)
    finally:
        report=Path(directory)/'summary.json'
        report.write_text(json.dumps(reports,indent=2)+'\n');report.chmod(0o600)
    print(json.dumps({'evidence_directory':directory,'results':reports},indent=2))
    return 0 if all(r.get('complete') and (r.get('fixture_read_verified',True)) and r.get('source_count',1)>0 for r in reports) else 1

if __name__=='__main__':raise SystemExit(main())
