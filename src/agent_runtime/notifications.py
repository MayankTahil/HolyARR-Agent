"""Private durable session mailbox. Receipt is not the same as read."""
import os
import re
import sqlite3
import time
from pathlib import Path


_schemas_ready: set = set()


def _ensure_schema(path) -> None:
    key = str(path)
    if key in _schemas_ready:
        return
    with sqlite3.connect(path, timeout=10) as db:
        os.chmod(path, 0o600)
        db.execute('CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, session TEXT, text TEXT, delivery TEXT, created REAL, received INTEGER DEFAULT 0, read INTEGER DEFAULT 0)')
    _schemas_ready.add(key)


def control(root, data):
    session = data.get('session_id', 'default')
    if not isinstance(session, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', session):
        raise ValueError('Invalid session')
    path = Path(root) / 'notifications.sqlite3'
    _ensure_schema(path)
    with sqlite3.connect(path, timeout=10) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        action = data.get('action', 'list')
        if action == 'publish':
            ident, text, delivery = data.get('id'), data.get('text'), data.get('delivery', 'message')
            if not isinstance(ident, str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,128}', ident):
                raise ValueError('Use a stable notification id')
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 6000 or delivery not in ('message', 'speak'):
                raise ValueError('Invalid notification')
            existing = db.execute('SELECT * FROM notifications WHERE id=?', (ident,)).fetchone()
            if existing:
                if (existing['session'], existing['text'], existing['delivery']) != (session, text.strip(), delivery):
                    raise ValueError('Notification id already used for different content')
                return {'id': ident, 'accepted': True, 'duplicate': True}
            if db.execute('SELECT count(*) FROM notifications WHERE session=? AND read=0', (session,)).fetchone()[0] >= 200:
                raise ValueError('Inbox is full; read existing messages first')
            db.execute('INSERT INTO notifications(id,session,text,delivery,created) VALUES(?,?,?,?,?)', (ident, session, text.strip(), delivery, time.time()))
            return {'id': ident, 'accepted': True}
        if action == 'read':
            ident = data.get('id')
            if not isinstance(ident, str): raise ValueError('Missing id')
            if not db.execute('UPDATE notifications SET read=1 WHERE session=? AND id=?', (session, ident)).rowcount:
                raise ValueError('Unknown notification')
            return {'id': ident, 'read': True}
        if action == 'latest':
            row = db.execute('SELECT id,text,created FROM notifications WHERE session=? ORDER BY created DESC,id DESC LIMIT 1', (session,)).fetchone()
            return {'item': dict(row) if row else None}
        if action not in ('list', 'receive'):
            raise ValueError('Unknown mailbox action')
        # Receipt claims are serialized: a reconnect cannot replay speech.
        rows = [dict(r) for r in db.execute('SELECT * FROM notifications WHERE session=? AND (read=0 OR id IN (SELECT id FROM notifications WHERE session=? AND read=1 ORDER BY created DESC,id DESC LIMIT 100)) ORDER BY created DESC,id DESC', (session, session))]
        if action == 'receive':
            for row in rows:
                row['fresh'] = not row['received']
            db.execute('UPDATE notifications SET received=1 WHERE session=?', (session,))
        # Retain all unread items and the 100 newest read items.
        db.execute('DELETE FROM notifications WHERE session=? AND read=1 AND id NOT IN (SELECT id FROM notifications WHERE session=? AND read=1 ORDER BY created DESC LIMIT 100)', (session, session))
        return {'items': rows}
