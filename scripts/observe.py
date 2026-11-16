#!/usr/bin/env python3
"""Read saved conversations and tool summaries without starting an agent turn."""
import argparse
import json
import os
import re
from pathlib import Path


def records(path, max_bytes=2_000_000):
    """Bound reads, tolerate a concurrent writer, and retain the session header."""
    with path.open('rb') as stream:
        try:
            header = json.loads(stream.readline(8192))
        except ValueError:
            header = {}
        size = stream.seek(0, 2)
        stream.seek(max(0, size - max_bytes))
        if size > max_bytes:
            stream.readline()
        lines = stream.read(max_bytes).decode('utf-8', errors='replace').splitlines()
    events = []
    for line in lines:
        try:
            event = json.loads(line)
            if isinstance(event, dict):
                events.append(event)
        except ValueError:
            pass
    return header if isinstance(header, dict) else {}, events, size > max_bytes


def inspect(root, session_id=None, run_id=None, limit=20):
    root = Path(root)
    if not 1 <= limit <= 100:
        raise ValueError('limit must be between 1 and 100')
    for value in (session_id, run_id):
        if value is not None and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', value):
            raise ValueError('Invalid session or run ID')
    if run_id:
        if run_id == 'latest':
            files = list((root / 'runs').glob('*/events.jsonl'))
            if not files:
                return {'run': None}
            path = max(files, key=lambda p: p.stat().st_mtime)
        else:
            path = root / 'runs' / run_id / 'events.jsonl'
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError('Refusing linked run files')
        _, events, truncated = records(path)
        tools = [{'name': e.get('toolName'), 'error': bool(e.get('isError'))}
                 for e in events if e.get('type') == 'tool_execution_end']
        messages = [e['message'] for e in events if e.get('type') == 'message_end'
                    and isinstance(e.get('message'), dict) and e['message'].get('role') == 'assistant']
        return {'run_id': path.parent.name, 'truncated': truncated,
                'tools': tools, 'last_stop_reason': messages[-1].get('stopReason') if messages else None,
                'usage': [m['usage'] for m in messages if 'usage' in m]}
    paths = sorted((root / 'sessions').rglob('*.jsonl'), key=lambda p: p.stat().st_mtime, reverse=True)
    sessions = []
    for path in paths:
        if path.is_symlink():
            continue
        # Check the header before reading a potentially large conversation.
        with path.open() as stream:
            try:
                header = json.loads(stream.readline(8192))
            except ValueError:
                continue
        if not isinstance(header, dict) or header.get('type') != 'session':
            continue
        if session_id and header.get('id') != session_id:
            continue
        summary = {'session_id': header.get('id'), 'file': str(path), 'modified': path.stat().st_mtime}
        if session_id:
            _, events, truncated = records(path)
            messages = []
            for event in events:
                msg = event.get('message', {})
                if event.get('type') != 'message' or msg.get('role') not in ('user', 'assistant'):
                    continue
                content = msg.get('content', [])
                text = content if isinstance(content, str) else '\n'.join(
                    p.get('text', '') for p in content if p.get('type') == 'text')
                if text.strip():
                    messages.append({'role': msg['role'], 'text': text[:12000],
                                     'text_truncated': len(text) > 12000})
            summary.update(messages=messages[-limit:], truncated=truncated,
                           earlier_messages_omitted=max(0, len(messages) - limit))
        sessions.append(summary)
        if len(sessions) >= (1 if session_id else limit):
            break
    return {'sessions': sessions}


def render(result):
    text = json.dumps(result, indent=2)
    # Known active credentials only; this is not a general-purpose secret scanner.
    for name, value in os.environ.items():
        if len(value) >= 8 and any(word in name for word in ('KEY', 'TOKEN', 'PASSWORD')):
            text = text.replace(json.dumps(value)[1:-1], '[REDACTED]')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument('--session-id', help='Show saved user/assistant messages in a session')
    selector.add_argument('--run-id', help='Show tool names, errors and usage; accepts latest')
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args()
    try:
        result = inspect(os.environ.get('PI_OS_ADMIN_HOME', '/data'), args.session_id, args.run_id, args.limit)
    except (ValueError, OSError) as error:
        parser.exit(1, 'Observation failed: ' + type(error).__name__ + '\n')
    print(render(result))


if __name__ == '__main__':
    main()
