#!/usr/bin/env python3
"""Locate the separately maintained Mac client; never download or copy credentials."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description='Launch the separate agent-voice client.')
    parser.add_argument('--client-repo',type=Path,default=None,help='Local MayankTahil/agent-voice checkout')
    args,remaining=parser.parse_known_args()
    root=Path(__file__).resolve().parents[1]
    client=args.client_repo or Path(os.environ.get('AGENT_VOICE_REPO',str(root.parent/'agent-voice')))
    entry=client.resolve()/'scripts/connect.py'
    if not entry.is_file():
        parser.error('Clone private MayankTahil/agent-voice and pass --client-repo /path/to/agent-voice (or set AGENT_VOICE_REPO). See docs/install.md.')
    subprocess.run([sys.executable,str(entry),'--repo',str(root),*remaining],check=True)


if __name__=='__main__':
    try: main()
    except (OSError,subprocess.CalledProcessError):
        print('Could not launch the separate Agent Voice client. See docs/install.md.',file=sys.stderr)
        sys.exit(1)
