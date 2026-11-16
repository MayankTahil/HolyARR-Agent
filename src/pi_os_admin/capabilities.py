"""Single-owner JSON webhook contract. Approval is a host operation, never an API action.

Secrets and receipts live in the memory service's private volume. A request is
claimed durably before sending; uncertain outcomes are inspectable, never replayed.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from .config import home
from .synthesis import NoRedirect


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}',value):
        raise ValueError('Expected a bounded identifier')
    return value


class Capabilities:
    def __init__(self,root=None):
        self.root=Path(root or home());self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'capabilities.sqlite3'
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS actions (id TEXT PRIMARY KEY, digest TEXT NOT NULL, '
                       'spec TEXT NOT NULL, state TEXT NOT NULL, expires REAL, http_status INTEGER, error TEXT)')
        self.path.chmod(0o600)

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=5);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()

    def connectors(self):
        path=self.root/'connectors.json'
        if not path.exists():return {}
        data=json.loads(path.read_text())
        if not isinstance(data,dict) or data.get('version')!=1 or not isinstance(data.get('connectors'),list):
            raise ValueError('Invalid operator connector configuration')
        result={}
        for item in data['connectors']:
            name=identifier(item['name']);url=urlsplit(item['url'])
            if name in result or not url.hostname or url.username or url.password or url.query or url.fragment:
                raise ValueError('Connector requires a unique name and credential-free target')
            local=url.scheme=='http' and url.hostname in ('127.0.0.1','::1') and item.get('allow_loopback_http') is True
            if url.scheme!='https' and not local:raise ValueError('Connector requires HTTPS (explicit loopback fixtures excepted)')
            key=item.get('bearer_token','')
            if not isinstance(key,str) or len(key)<24 or any(ord(c)<33 or ord(c)>126 for c in key):
                raise ValueError('Connector bearer credential must be configured privately')
            result[name]=item
        return result

    def catalog(self):
        return {'contract':'json-webhook/v1','connectors':[
            {'name':name,'target':item['url'],'configured':True,'method':'POST','requires_approval':True}
            for name,item in self.connectors().items()],
            'limits':{'payload_bytes':16000,'timeout_seconds':10,'automatic_retries':0},
            'approval':'Host operator approves exact digest; no API action grants approval.'}

    def proposal(self,data):
        key=identifier(data['request_key']);name=identifier(data['connector'])
        item=self.connectors().get(name)
        if not item:raise ValueError('Connector is not configured; request operator setup')
        payload=data['payload'];body=canonical(payload)
        if not isinstance(payload,dict) or not 1<=len(body.encode())<=16000:raise ValueError('Payload must be a JSON object of at most 16000 bytes')
        if item['bearer_token'] in body:raise ValueError('Payload contains a configured credential')
        spec={'connector':name,'target':item['url'],'method':'POST','payload':payload,
              'credential_revision':hashlib.sha256(item['bearer_token'].encode()).hexdigest()}
        checksum=digest(spec)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT digest FROM actions WHERE id=?',(key,)).fetchone()
            if old and old['digest']!=checksum:raise ValueError('Request key already identifies different content; do not overwrite')
            if not old:db.execute('INSERT INTO actions(id,digest,spec,state) VALUES(?,?,?,?)',(key,checksum,canonical(spec),'proposed'))
        return self.status(key)

    def status(self,key):
        with self.db() as db:row=db.execute('SELECT * FROM actions WHERE id=?',(identifier(key),)).fetchone()
        if not row:raise ValueError('Unknown action')
        spec=json.loads(row['spec']);spec.pop('credential_revision')
        return {'id':row['id'],'digest':row['digest'],**spec,'state':row['state'],
                'expires':row['expires'],'http_status':row['http_status'],'error':row['error'],
                'effect_verified':False,'note':'HTTP acceptance is not independent verification of the intended effect.'}

    def approve(self,key,checksum,ttl=300):
        if not 1<=ttl<=3600:raise ValueError('Approval lifetime must be 1–3600 seconds')
        with self.db() as db:
            result=db.execute("UPDATE actions SET state='approved',expires=? WHERE id=? AND digest=? AND state='proposed'",
                              (time.time()+ttl,identifier(key),checksum))
            if result.rowcount!=1:raise ValueError('Approval does not match a pending exact proposal')
        return self.status(key)

    def execute(self,key,checksum):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM actions WHERE id=?',(identifier(key),)).fetchone()
            if not row or row['digest']!=checksum:raise ValueError('Action digest does not match')
            if row['state'] in ('sending','accepted','uncertain'):
                return self.status(key)  # No second request, even after process loss.
            if row['state']!='approved' or row['expires']<time.time():raise ValueError('Exact action needs unexpired operator approval')
            spec=json.loads(row['spec']);item=self.connectors().get(spec['connector'])
            if not item or item['url']!=spec['target'] or hashlib.sha256(item['bearer_token'].encode()).hexdigest()!=spec['credential_revision']:
                raise ValueError('Connector changed; a new reviewed proposal is required')
            db.execute("UPDATE actions SET state='sending' WHERE id=?",(key,))
        state='uncertain';status=None;error=None
        try:
            req=Request(spec['target'],data=canonical(spec['payload']).encode(),method='POST',headers={
                'Content-Type':'application/json','Authorization':'Bearer '+item['bearer_token'],
                'Idempotency-Key':key})
            with build_opener(NoRedirect()).open(req,timeout=10) as response:status=response.status
            state='accepted' if 200<=status<300 else 'uncertain'
        except HTTPError as failure:
            status=failure.code;error='HTTPError'  # Never expose provider bodies or headers.
            failure.close()
        except Exception as failure:error=type(failure).__name__
        with self.db() as db:db.execute('UPDATE actions SET state=?,http_status=?,error=? WHERE id=?',(state,status,error,key))
        return self.status(key)

    def dispatch(self,data):
        fields={'list':{'action'},'propose':{'action','request_key','connector','payload'},
                'status':{'action','id'},'execute':{'action','id','digest'}}
        action=data.get('action')
        if action not in fields or set(data)!=fields[action]:raise ValueError('Unsupported capability action or fields')
        if action=='list':return self.catalog()
        if action=='propose':return self.proposal(data)
        if action=='status':return self.status(data['id'])
        return self.execute(data['id'],data['digest'])


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['list','inspect','approve'])
    parser.add_argument('--id');parser.add_argument('--digest');parser.add_argument('--ttl',type=int,default=300)
    args=parser.parse_args();os.umask(0o077);engine=Capabilities()
    if args.command=='list':result=engine.catalog()
    elif args.command=='inspect':result=engine.status(args.id)
    else:result=engine.approve(args.id,args.digest,args.ttl)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
