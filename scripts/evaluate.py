#!/usr/bin/env python3
"""Run bounded, independently graded diagnostic cases on an explicit installation."""
import argparse
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import interact
from agent_eval.outcomes import compare
from agent_eval.runner import Runner, provenance
from agent_eval.target import DockerTarget, EvaluationError


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run')
    run.add_argument('--root', type=Path, required=True, help='selected sandbox checkout')
    run.add_argument('--project', required=True, help='exact Docker Compose project name')
    run.add_argument('--variants', type=int, choices=(1, 2, 3), default=2)
    run.add_argument('--follow', action='store_true', help='select each session in the target workbench')
    diff = sub.add_parser('compare')
    diff.add_argument('before', type=Path)
    diff.add_argument('after', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'compare':
            changes = compare(json.loads(args.before.read_text()), json.loads(args.after.read_text()))
            print(json.dumps(changes, indent=2))
            return 1 if any(c['regression'] for c in changes) else 0
        target = DockerTarget(args.root, args.project, interact)
        folder = ROOT / 'private/evaluations' / uuid.uuid4().hex
        folder.mkdir(parents=True, mode=0o700)
        print('Private evaluation receipts: ' + str(folder), flush=True)
        report = Runner(target, folder, provenance(ROOT), variants=args.variants, follow=args.follow).run()
        print(json.dumps({'summary': report['summary'], 'qualification_error': report.get('qualification_error')}))
        return 1 if report.get('qualification_error') or any(x['status'] != 'verified' for x in report['outcomes']) else 0
    except (EvaluationError, ValueError, OSError) as exc:
        parser.exit(2, 'Evaluation stopped: ' + str(exc) + '\n')


if __name__ == '__main__':
    sys.exit(main())
