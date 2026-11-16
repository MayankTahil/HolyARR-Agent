#!/usr/bin/env python3
"""Send one attributed developer test turn; retain a private receipt and never retry."""
import argparse
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler
import uuid

ROOT=Path(__file__).resolve().parents[1]
IDENTIFIER=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
PREFIX='Operator-run diagnostic, not a human preference.\n\n'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def connection(root=ROOT, *, use_environment=True):
    values={}
    for line in (root/'.env').read_text().splitlines():
        key,sep,value=line.partition('=')
        if sep and key in ('AGENT_API_TOKEN','AGENT_PORT'):
            values[key]=value.strip().strip("\"'")
    overrides=os.environ if use_environment else {}
    token=overrides.get('AGENT_API_TOKEN',values.get('AGENT_API_TOKEN',''))
    port=overrides.get('AGENT_PORT',values.get('AGENT_PORT','8787'))
    if not port.isdigit() or not 1024<=int(port)<=65535 or len(token)<24:
        raise ValueError('Configure this installation’s AGENT_PORT and AGENT_API_TOKEN privately.')
    return 'http://127.0.0.1:'+port+'/v1/chat',token


def save(path,value):
    temporary=path.with_suffix('.tmp')
    with temporary.open('w') as stream:
        os.chmod(temporary,0o600)
        json.dump(value,stream,indent=2);stream.write('\n')
    temporary.replace(path)


def send(prompt,session,*,root=ROOT,timeout=660,follow=False,project=None,use_environment=True):
    if not IDENTIFIER.fullmatch(session) or project is not None and not IDENTIFIER.fullmatch(project):
        raise ValueError('Use a session/project of 1–64 letters, digits, dots, underscores or hyphens.')
    if not prompt.strip() or len(PREFIX+prompt)>100000:
        raise ValueError('Supply a nonempty prompt shorter than 100000 characters.')
    url,token=connection(root,use_environment=use_environment)
    if token in prompt:raise ValueError('Do not include API credentials in prompts.')
    parent=root/'private/interactions';parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=parent/(uuid.uuid4().hex+'.json')
    message=PREFIX+prompt
    receipt={'session_id':session,'origin':'operator','prompt':message,'started':time.time(),'status':'prepared'}
    save(path,receipt)
    if follow:
        import workbench
        update={'session':session,'run':'latest'}
        if project:update['project']=project
        workbench.state(update,root=root)
    request=Request(url,data=json.dumps({'message':message,'session_id':session}).encode(),
                    headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
    receipt['status']='uncertain';save(path,receipt)
    try:
        with build_opener(NoRedirect()).open(request,timeout=timeout) as response:
            result=json.load(response)
        if not isinstance(result,dict) or not result.get('run_id') or not isinstance(result.get('answer'),str):
            raise ValueError('Unexpected response')
        receipt.update(status='answered',result=result)
    except HTTPError as error:
        receipt.update(http_status=error.code,error='HTTPError')
        if error.code in (400,401,403,404,409,413):receipt['status']='not_started'
        error.close()
    except (Exception,KeyboardInterrupt) as error:
        receipt['error']=type(error).__name__
    finally:
        receipt['elapsed_seconds']=round(time.time()-receipt['started'],3)
        # The API token itself must never appear in a receipt or output.
        receipt=json.loads(json.dumps(receipt).replace(token,'[REDACTED]'))
        save(path,receipt)
    return {'receipt':str(path),'status':receipt['status'],**receipt.get('result',{}),
            'elapsed_seconds':receipt['elapsed_seconds']}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session',required=True)
    parser.add_argument('--prompt-file',required=True,type=Path)
    parser.add_argument('--follow',action='store_true',help='show this diagnostic session in the workbench')
    parser.add_argument('--project',help='memory view selection only; name the project in the prompt too')
    parser.add_argument('--timeout',type=int,default=660)
    args=parser.parse_args()
    if not 1<=args.timeout<=3600:parser.error('--timeout must be 1–3600 seconds')
    try:
        result=send(args.prompt_file.read_text(),args.session,timeout=args.timeout,follow=args.follow,project=args.project)
    except (ValueError,OSError) as error:
        parser.exit(1,'Interaction was not sent: '+str(error)+'\n')
    print(json.dumps(result,indent=2))
    if result['status']!='answered':
        parser.exit(2,'No automatic retry. Inspect the receipt, session and run artifacts before resubmitting.\n')


if __name__=='__main__':main()
