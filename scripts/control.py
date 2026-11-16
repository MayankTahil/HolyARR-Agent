#!/usr/bin/env python3
import json
import os
import sys
from urllib.request import Request, urlopen

routes=('tasks','control','goals')
route=sys.argv[1] if len(sys.argv)>1 and sys.argv[1] in routes else 'control'
args=sys.argv[2:] if len(sys.argv)>1 and sys.argv[1] in routes else sys.argv[1:]
body=json.loads(args[0]) if args else {'action':'status' if route=='control' else 'list'}
request=Request(os.environ.get('DREAMING_URL','http://dreamer:7432')+'/v1/'+route,data=json.dumps(body).encode(),
    headers={'Content-Type':'application/json','Authorization':'Bearer '+os.environ['MEMORY_TOKEN']})
with urlopen(request,timeout=20) as response:
    print(json.dumps(json.load(response),indent=2))
