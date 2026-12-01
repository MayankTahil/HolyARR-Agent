"""SQLite journal plus transactional projection outbox. No model calls on writes."""
import hashlib
import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .config import project_name


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS experiences (
                id TEXT PRIMARY KEY, project TEXT NOT NULL, payload TEXT NOT NULL,
                created REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                request_key TEXT, digest TEXT NOT NULL, UNIQUE(project,request_key));
              CREATE TABLE IF NOT EXISTS outbox (
                id INTEGER PRIMARY KEY, experience_id TEXT NOT NULL, target TEXT NOT NULL,
                action TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                due REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending',
                error TEXT, UNIQUE(experience_id,target,action));
              CREATE INDEX IF NOT EXISTS experience_project ON experiences(project,active);
            """)

            db.execute('BEGIN IMMEDIATE')
            columns = {r['name'] for r in db.execute('PRAGMA table_info(experiences)')}
            for name, definition in {'lifecycle': "TEXT NOT NULL DEFAULT 'active'", 'generation': 'INTEGER NOT NULL DEFAULT 1',
                                     'pinned': 'INTEGER NOT NULL DEFAULT 0', 'priority': 'REAL NOT NULL DEFAULT 1', 'record_digest': "TEXT NOT NULL DEFAULT ''"}.items():
                if name not in columns: db.execute('ALTER TABLE experiences ADD COLUMN '+name+' '+definition)
            if 'record_digest' not in columns: db.execute('UPDATE experiences SET record_digest=digest')
            if 'lifecycle' not in columns:
                db.execute("UPDATE experiences SET lifecycle=CASE WHEN payload='{}' THEN 'forgotten' ELSE 'superseded' END WHERE active=0")
            if 'generation' not in {r['name'] for r in db.execute('PRAGMA table_info(outbox)')}:
                migration = """
                    ALTER TABLE outbox RENAME TO outbox_legacy;
                    CREATE TABLE outbox(id INTEGER PRIMARY KEY,experience_id TEXT NOT NULL,target TEXT NOT NULL,
                        action TEXT NOT NULL,generation INTEGER NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,
                        due REAL NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'pending',error TEXT,
                        UNIQUE(experience_id,target,generation));
                    INSERT OR IGNORE INTO outbox(id,experience_id,target,action,generation,attempts,due,status,error)
                        SELECT o.id,o.experience_id,o.target,CASE WHEN e.active=1 THEN 'add' ELSE 'remove' END,
                        e.generation,o.attempts,o.due,CASE WHEN o.status='done' THEN 'pending' ELSE o.status END,o.error
                        FROM outbox_legacy o JOIN experiences e ON e.id=o.experience_id ORDER BY o.id DESC;
                    DROP TABLE outbox_legacy;
                """
                for statement in migration.split(';'):
                    if statement.strip(): db.execute(statement)
            db.execute("""CREATE TABLE IF NOT EXISTS memory_actions(id TEXT PRIMARY KEY,project TEXT NOT NULL,
                experience_id TEXT NOT NULL,action TEXT NOT NULL,fingerprint TEXT NOT NULL,before_state TEXT NOT NULL,
                after_generation INTEGER NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL,undone INTEGER NOT NULL DEFAULT 0)""")
            if 'layer' not in {r['name'] for r in db.execute('PRAGMA table_info(experiences)')}:
                db.execute("ALTER TABLE experiences ADD COLUMN layer TEXT NOT NULL DEFAULT 'memory'")
            if 'receipt' not in {r['name'] for r in db.execute('PRAGMA table_info(outbox)')}:
                db.execute('ALTER TABLE outbox ADD COLUMN receipt TEXT')
            db.execute('CREATE TABLE IF NOT EXISTS project_revisions(project TEXT PRIMARY KEY, revision INTEGER NOT NULL)')
            db.execute('INSERT OR IGNORE INTO project_revisions SELECT DISTINCT project,1 FROM experiences')
            # Triggers cover every writer, including maintenance/undo and operator
            # fixtures. The revision advances in the SAME transaction as the data.
            for event, row in (('INSERT', 'NEW'), ('UPDATE', 'NEW'), ('DELETE', 'OLD')):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS memory_revision_{event.lower()}
                    AFTER {event} ON experiences BEGIN
                    INSERT INTO project_revisions(project,revision) VALUES({row}.project,1)
                    ON CONFLICT(project) DO UPDATE SET revision=revision+1; END""")


    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def record(self, data, targets=()):
        project = project_name(data.get("project", "default"))
        payload = {k: data.get(k, "") for k in ("goal", "action", "result", "evidence", "lesson", "environment")}
        for key, value in payload.items():
            if not isinstance(value, str) or len(value) > 12000:
                raise ValueError(f"{key} must be text, at most 12000 characters")
        if not payload["goal"].strip() or not payload["result"].strip():
            raise ValueError("goal and result are required")
        payload["status"] = data.get("status", "observed")
        if payload["status"] not in ("observed", "verified", "hypothesis", "failed"):
            raise ValueError("invalid experience status")
        if payload["status"] == "verified" and not payload["evidence"].strip():
            raise ValueError("verified experiences require evidence")
        layer = data.get('layer', 'memory')
        if layer not in ('memory', 'knowledge'): raise ValueError('Invalid memory layer')
        if layer == 'knowledge': payload['layer'] = layer
        supersedes = data.get('supersedes')
        if supersedes:
            if not isinstance(supersedes, str) or str(uuid.UUID(supersedes)) != supersedes:
                raise ValueError('Invalid supersedes ID')
            # Preserve correction lineage and include its target in idempotency.
            payload['supersedes'] = supersedes
        encoded = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        request_key = data.get("request_key")
        if request_key is not None and (not isinstance(request_key, str) or not 1 <= len(request_key) <= 128):
            raise ValueError("request_key must contain 1–128 characters")
        supersedes = data.get("supersedes")
        identity = str(uuid.uuid4())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM experiences WHERE project=? AND request_key=?", (project, request_key)).fetchone()
            if existing:
                if (existing["record_digest"] or existing["digest"]) != digest:
                    raise ValueError("request_key already used with a different experience")
                return {"id": existing["id"], "durable": True, "duplicate": True}
            self.check_revision(db, project, data.get("expected_revision"))
            if supersedes:
                old = db.execute("SELECT id FROM experiences WHERE id=? AND project=? AND active=1", (supersedes, project)).fetchone()
                if not old:
                    raise ValueError("supersedes must identify an active experience in this project")
                db.execute("UPDATE experiences SET active=0,lifecycle='superseded',generation=generation+1 WHERE id=?", (supersedes,))
                self._queue(db, supersedes, targets, "remove")
            db.execute("INSERT INTO experiences(id,project,payload,created,request_key,digest,layer,record_digest) VALUES(?,?,?,?,?,?,?,?)",
                       (identity, project, encoded, time.time(), request_key, digest, layer, digest))
            self._queue(db, identity, targets, "add")
        return {"id": identity, "durable": True, "projections": "queued" if targets else "disabled"}

    @staticmethod
    def _queue(db, identity, targets, action):
        generation = db.execute('SELECT generation FROM experiences WHERE id=?', (identity,)).fetchone()[0]
        db.execute("UPDATE outbox SET status='cancelled' WHERE experience_id=? AND generation!=? AND status='pending'", (identity, generation))
        for target in targets:
            db.execute("INSERT INTO outbox(experience_id,target,action,generation) VALUES(?,?,?,?) ON CONFLICT(experience_id,target,generation) DO UPDATE SET action=excluded.action,status='pending',due=0,error=NULL,attempts=0,receipt=NULL", (identity, target, action, generation))

    def get(self, identity):
        with self.connect() as db:
            row = db.execute("SELECT * FROM experiences WHERE id=?", (identity,)).fetchone()
        if not row:
            raise ValueError("experience not found")
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        return result

    @staticmethod
    def check_revision(db, project, expected):
        if expected is None:
            return
        row = db.execute('SELECT revision FROM project_revisions WHERE project=?', (project,)).fetchone()
        if type(expected) is not int or expected < 0 or expected != (row['revision'] if row else 0):
            raise ValueError('Memory changed; recall this project before writing')

    def revision(self, project):
        project_name(project)
        with self.connect() as db:
            row = db.execute('SELECT revision FROM project_revisions WHERE project=?', (project,)).fetchone()
        return {'project': project, 'revision': row['revision'] if row else 0}

    def recall(self, project, query, limit=6):
        return self.recall_snapshot(project, query, limit)['journal']

    def recall_snapshot(self, project, query, limit=6):
        project_name(project)
        if not isinstance(query, str) or len(query) > 2000 or not 1 <= limit <= 20:
            raise ValueError("query too long or invalid result limit")
        words = set(re.findall(r"\w+", query.lower()))
        with self.connect() as db:
            db.execute('BEGIN')
            revision = db.execute('SELECT revision FROM project_revisions WHERE project=?', (project,)).fetchone()
            rows = db.execute("SELECT * FROM experiences WHERE project=? AND active=1 ORDER BY created DESC LIMIT 2001", (project,)).fetchall()
        # Keyword intersection over at most 2000 rows is fast enough for a single-owner
        # journal and keeps recall dependency-free. Semantic ranking happens in the model.
        scored = []
        for row in rows[:2000]:
            body = json.loads(row["payload"])
            score = len(words & set(re.findall(r"\w+", row["payload"].lower())))
            if score or not words:
                scored.append((score * row["priority"], row["created"], {
                    **body, 'id': row['id'], 'created': row['created'], 'layer': row['layer'],
                    'project': project, 'generation': row['generation'], 'digest': row['digest']}))
        selected = [x[2] for x in sorted(scored, key=lambda x: (x[0], x[1]), reverse=True)[:limit]]
        journal, used = [], 0
        for record in selected:
            size = len(json.dumps(record).encode())
            if used + size > 48000:
                break
            journal.append(record); used += size
        return {'project': project, 'revision': revision['revision'] if revision else 0,
                'journal': journal, 'bounded': len(rows) > 2000 or len(journal) != len(selected),
                'source': 'authoritative journal snapshot'}

    def forget(self, project, identity, targets=(), expected_revision=None):
        project_name(project)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.check_revision(db, project, expected_revision)
            row = db.execute("SELECT id FROM experiences WHERE id=? AND project=?", (identity, project)).fetchone()
            if not row:
                raise ValueError("experience not found in this project")
            db.execute("UPDATE experiences SET active=0,payload='{}',lifecycle='forgotten',generation=generation+1 WHERE id=?", (identity,))
            db.execute("UPDATE outbox SET status='cancelled' WHERE experience_id=? AND action='add' AND status='pending'", (identity,))
            # Explicit Forget also removes recoverable payload snapshots.
            db.execute("UPDATE memory_actions SET before_state='{}',undone=1 WHERE experience_id=?", (identity,))
            self._queue(db, identity, targets, "remove")
        return {"id": identity, "local_content_removed": True, "downstream_removal": "queued" if targets else "disabled",
                "note": "Backups and Letta conversations require separate retention management."}

    def pending(self):
        with self.connect() as db:
            row = db.execute("SELECT * FROM outbox WHERE status='pending' AND due<=? ORDER BY id LIMIT 1", (time.time(),)).fetchone()
        return dict(row) if row else None

    def finish(self, task, error=None, receipt=None):
        with self.connect() as db:
            current = db.execute('SELECT generation FROM experiences WHERE id=?', (task['experience_id'],)).fetchone()
            if not current or current['generation'] != task['generation']:
                db.execute("UPDATE outbox SET status='cancelled' WHERE id=?", (task['id'],))
                if current:
                    # An old network operation may have finished after a newer intent.
                    self._queue(db, task['experience_id'], [task['target']], 'add' if self.get_active(db,task['experience_id']) else 'remove')
                return
            if error:
                delay = min(3600, 10 * 2 ** min(task["attempts"], 8))
                # Semantic repair is bounded; operational outages keep durable retries.
                status = 'incomplete' if error == 'IncompleteExtraction' and task['attempts'] >= 2 else 'pending'
                db.execute("UPDATE outbox SET attempts=attempts+1,due=?,error=?,status=?,receipt=NULL WHERE id=?", (time.time() + delay, error[:500], status, task["id"]))
            else:
                db.execute("UPDATE outbox SET status='done',error=NULL,receipt=? WHERE id=?", (json.dumps(receipt) if receipt else None, task["id"]))

    def projection_status(self, project, identities=None):
        project_name(project)
        with self.connect() as db:
            rows=db.execute('''SELECT o.experience_id,o.target,o.action,o.status,o.attempts,o.error,o.receipt
                FROM outbox o JOIN experiences e ON e.id=o.experience_id AND e.generation=o.generation
                WHERE e.project=? ORDER BY o.id DESC LIMIT 100''',(project,)).fetchall()
        return [{**dict(r),'receipt':json.loads(r['receipt']) if r['receipt'] else None}
                for r in rows if identities is None or r['experience_id'] in identities]

    def status(self):
        with self.connect() as db:
            rows = db.execute("SELECT target,status,count(*) count FROM outbox GROUP BY target,status").fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def get_active(db, identity):
        return bool(db.execute('SELECT active FROM experiences WHERE id=?', (identity,)).fetchone()[0])

    def reindex(self, targets):
        with self.connect() as db:
            rows = db.execute("SELECT id FROM experiences WHERE active=1").fetchall()
            for row in rows: self._queue(db, row['id'], targets, 'add')
        return len(rows)

    def maintain(self, project, identity, action, request_id, expected_generation, targets=(), reason='', replacement=None, minimum_active=None):
        project_name(project)
        if action not in ('archive','restore','pin','unpin','decay','correct'):
            raise ValueError('Unsupported maintenance operation')
        if not isinstance(request_id,str) or not 8 <= len(request_id) <= 128: raise ValueError('Invalid operation ID')
        if not isinstance(reason,str) or len(reason)>1200: raise ValueError('Invalid maintenance reason')
        fingerprint=hashlib.sha256(json.dumps([project,identity,action,expected_generation,reason,replacement],sort_keys=True).encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            prior=db.execute('SELECT * FROM memory_actions WHERE id=?',(request_id,)).fetchone()
            if prior:
                if prior['fingerprint']!=fingerprint: raise ValueError('Operation ID conflict')
                return {'id':request_id,'duplicate':True,'generation':prior['after_generation']}
            row=db.execute('SELECT * FROM experiences WHERE id=? AND project=?',(identity,project)).fetchone()
            if not row or row['generation']!=expected_generation: raise ValueError('Memory changed; refresh first')
            if row['lifecycle']=='forgotten': raise ValueError('Forgotten content cannot be restored')
            before={k:row[k] for k in ('payload','active','lifecycle','pinned','priority','digest')}
            after=dict(before)
            if action=='archive':
                if minimum_active is not None:
                    count = db.execute('SELECT COUNT(*) FROM experiences WHERE project=? AND active=1', (project,)).fetchone()[0]
                    if count <= minimum_active: raise ValueError('Retention minimum reached')
                if row['pinned'] or not row['active']: raise ValueError('Only active unpinned memory can be archived')
                after.update(active=0,lifecycle='archived')
            elif action=='restore':
                if row['lifecycle']!='archived': raise ValueError('Only archived memory can be restored')
                after.update(active=1,lifecycle='active',pinned=1)
            elif action in ('pin','unpin'): after['pinned']=int(action=='pin')
            elif action=='decay':
                if row['pinned'] or not row['active']: raise ValueError('Protected memory cannot decay')
                after['priority']=0.25
            elif action=='correct':
                if row['pinned'] or not row['active']: raise ValueError('Unpin and review this memory before correction')
                if not isinstance(replacement,str) or not 1<=len(replacement)<=1200: raise ValueError('Correction must contain 1–1200 characters')
                payload=json.loads(row['payload']);payload.update(result=replacement,lesson='',status='observed',evidence=reason)
                after['payload']=json.dumps(payload,sort_keys=True);after['digest']=hashlib.sha256(after['payload'].encode()).hexdigest()
            generation=row['generation']+1
            db.execute('UPDATE experiences SET '+','.join(k+'=?' for k in after)+',generation=? WHERE id=?',[*after.values(),generation,identity])
            db.execute('INSERT INTO memory_actions VALUES(?,?,?,?,?,?,?,?,?,0)',(request_id,project,identity,action,fingerprint,json.dumps(before),generation,reason,time.time()))
            self._queue(db,identity,targets,'add' if after['active'] else 'remove')
        return {'id':request_id,'generation':generation,'applied':True}

    def undo(self, project, operation_id, targets=()):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            op=db.execute('SELECT * FROM memory_actions WHERE id=? AND project=?',(operation_id,project)).fetchone()
            if not op: raise ValueError('Unknown memory operation')
            if op['undone']: return {'undone':True,'duplicate':True}
            row=db.execute('SELECT * FROM experiences WHERE id=? AND project=?',(op['experience_id'],project)).fetchone()
            if not row or row['lifecycle']=='forgotten' or row['generation']!=op['after_generation']: raise ValueError('A later change prevents this undo; review current memory')
            before=json.loads(op['before_state'])
            # Keep/Undo protects a memory from repeating the automatic action.
            before['pinned']=1
            db.execute('UPDATE experiences SET '+','.join(k+'=?' for k in before)+',generation=generation+1 WHERE id=?',[*before.values(),row['id']])
            db.execute('UPDATE memory_actions SET undone=1 WHERE id=?',(operation_id,))
            self._queue(db,row['id'],targets,'add' if before['active'] else 'remove')
        return {'undone':True}
