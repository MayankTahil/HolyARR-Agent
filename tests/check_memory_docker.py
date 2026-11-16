"""Qualify candidate memory code with the installed image's pinned dependencies."""
import argparse
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',required=True,help='installed runtime image tag or ID')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    command=['docker','run','--rm','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges',
             '--read-only','--tmpfs','/tmp:rw,exec,size=128m','--workdir','/app']
    for name in ('pi','src','tests','tsconfig.json'):
        command+=['--mount',f'type=bind,source={root/name},target=/app/{name},readonly']
    command+=['--env','HOME=/tmp/home','--env','PYTHONPATH=/app/src','--entrypoint','sh',args.image,'-c',
              'node node_modules/typescript/bin/tsc --noEmit false --outDir /tmp/compiled && '
              'AGENT_TEST_COMPILED=/tmp/compiled node --test tests/memory-guard.test.mjs && '
              'python3 tests/check_memory_runtime.py']
    subprocess.run(command,check=True,timeout=240)


if __name__=='__main__':main()
