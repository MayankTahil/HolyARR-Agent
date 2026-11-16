import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
from pi_os_admin.capabilities import Capabilities


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.received=[];self.code=202;self.secret='synthetic-fixture-secret-not-a-real-key'
        outer=self
        class Receiver(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                outer.received.append({'auth':self.headers.get('Authorization'),
                    'body':json.loads(self.rfile.read(int(self.headers['Content-Length'])))})
                self.send_response(outer.code)
                if outer.code==302:self.send_header('Location',f'http://127.0.0.1:{self.server.server_port}/redirect')
                self.end_headers();self.wfile.write(outer.secret.encode())
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Receiver)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.config={'version':1,'connectors':[{'name':'fixture','url':f'http://127.0.0.1:{self.server.server_port}/report',
                     'allow_loopback_http':True,'bearer_token':self.secret}]}
        self.configure();self.engine=Capabilities(self.root)

    def configure(self):
        (self.root/'connectors.json').write_text(json.dumps(self.config))

    def propose(self,key='first',payload=None):
        return self.engine.dispatch({'action':'propose','connector':'fixture','request_key':key,'payload':payload or {'rows':4}})

    def test_server_credential_single_effect_and_durable_receipt(self):
        proposal=self.propose()
        with self.assertRaises(ValueError):self.engine.execute(proposal['id'],proposal['digest'])
        self.assertEqual(self.received,[])
        self.engine.approve(proposal['id'],proposal['digest'])
        result=self.engine.execute(proposal['id'],proposal['digest'])
        self.assertEqual(result['state'],'accepted');self.assertFalse(result['effect_verified'])
        self.assertEqual(self.received,[{'auth':'Bearer '+self.secret,'body':{'rows':4}}])
        engine=Capabilities(self.root);self.assertEqual(engine.execute(proposal['id'],proposal['digest']),result)
        self.assertEqual(len(self.received),1)
        self.assertNotIn(self.secret,json.dumps([proposal,result,engine.catalog()]))

    def test_changed_payload_digest_target_or_credential_cannot_reuse_approval(self):
        p=self.propose();self.engine.approve(p['id'],p['digest'])
        with self.assertRaises(ValueError):self.propose(payload={'rows':400})
        with self.assertRaises(ValueError):self.engine.execute(p['id'],'0'*64)
        with self.assertRaises(ValueError):self.engine.dispatch({'action':'execute','id':p['id'],'digest':p['digest'],'payload':{'rows':400}})
        for field,value in [('url',self.config['connectors'][0]['url']+'/changed'),('bearer_token','different-synthetic-fixture-key')]:
            old=self.config['connectors'][0][field];self.config['connectors'][0][field]=value;self.configure()
            with self.assertRaises(ValueError):self.engine.execute(p['id'],p['digest'])
            self.config['connectors'][0][field]=old;self.configure()
        self.assertEqual(self.received,[])

    def test_no_approval_api_and_expiry(self):
        p=self.propose()
        with self.assertRaises(ValueError):self.engine.dispatch({'action':'approve','id':p['id'],'digest':p['digest']})
        with self.assertRaises(ValueError):self.engine.approve(p['id'],'wrong')
        with patch('pi_os_admin.capabilities.time.time',return_value=1):self.engine.approve(p['id'],p['digest'],1)
        with self.assertRaises(ValueError):self.engine.execute(p['id'],p['digest'])
        self.assertEqual(self.received,[])

    def test_redirect_and_uncertain_outcome_are_not_replayed(self):
        self.code=302;p=self.propose();self.engine.approve(p['id'],p['digest'])
        result=self.engine.execute(p['id'],p['digest'])
        self.assertEqual(result['state'],'uncertain');self.assertEqual(result['http_status'],302)
        self.engine.execute(p['id'],p['digest']);self.assertEqual(len(self.received),1)
        p=self.propose('crash');self.engine.approve(p['id'],p['digest'])
        with self.engine.db() as db:db.execute("UPDATE actions SET state='sending' WHERE id=?",(p['id'],))
        self.assertEqual(Capabilities(self.root).execute(p['id'],p['digest'])['state'],'sending')
        self.assertEqual(len(self.received),1)

    def test_concurrent_execute_only_sends_once(self):
        p=self.propose();self.engine.approve(p['id'],p['digest']);results=[]
        workers=[threading.Thread(target=lambda:results.append(self.engine.execute(p['id'],p['digest']))) for _ in range(4)]
        for worker in workers:worker.start()
        for worker in workers:worker.join()
        self.assertEqual(len(results),4);self.assertEqual(len(self.received),1)

    def test_missing_connector_unsafe_transport_and_credential_payload_fail(self):
        with self.assertRaises(ValueError):self.propose(payload={'key':self.secret})
        self.config['connectors']=[];self.configure()
        self.assertEqual(self.engine.catalog()['connectors'],[])
        with self.assertRaises(ValueError):self.propose()
        self.config['connectors']=[{'name':'unsafe','url':'http://external.invalid/path','bearer_token':self.secret}];self.configure()
        with self.assertRaises(ValueError):self.engine.catalog()
