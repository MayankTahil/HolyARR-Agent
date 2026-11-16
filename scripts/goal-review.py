"""Host-only goal review client, executed in dreamer; credential never printed."""
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen

body = json.loads(sys.argv[1]) if len(sys.argv) > 1 else json.load(sys.stdin)
body['operator_token'] = (Path(os.environ.get('PI_OS_ADMIN_HOME', '/data')) / 'goal-operator-token').read_text().strip()
request = Request('http://127.0.0.1:7432/v1/goals/operator', data=json.dumps(body).encode(),
                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + os.environ['MEMORY_TOKEN']})
with urlopen(request, timeout=20) as response:
    print(json.dumps(json.load(response), indent=2))
