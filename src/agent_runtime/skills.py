"""Reviewed UTF-8 skill bundles, atomic activation and explicit rollback.

This is versioning and drift detection, not a security boundary against the agent
that owns the same volume. Only the host CLI exposes installation to operators.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import time
from .turns import lock
from .configure import private_write
from pi_os_admin.config import home


def describe(files):
    if not isinstance(files, dict) or not 1 <= len(files) <= 64:
        raise ValueError('Skill needs 1–64 UTF-8 files')
    total = 0
    for name, content in files.items():
        path = PurePosixPath(name)
        if (not isinstance(name, str) or path.is_absolute() or
                any(not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*', part) for part in path.parts) or
                str(path) != name):
            raise ValueError('Unsafe skill file path')
        if not isinstance(content, str) or '\x00' in content:
            raise ValueError('Skill files must be UTF-8 text')
        total += len(content.encode())
        if len(content.encode()) > 128000 or total > 512000:
            raise ValueError('Skill bundle exceeds size bounds')
    entry = files.get('SKILL.md', '')
    front = re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|$)', entry, re.S)
    name = re.search(r'^name: ([a-z0-9][a-z0-9-]{0,62})$', front[1], re.M) if front else None
    description = re.search(r'^description: (.+)$', front[1], re.M) if front else None
    if not name or not description:
        raise ValueError('Skill needs a plain name and one-line description in frontmatter')
    hashes = {key: hashlib.sha256(value.encode()).hexdigest() for key, value in sorted(files.items())}
    checksum = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'name': name[1], 'description': description[1], 'digest': checksum, 'files': hashes, 'bytes': total}


def bundle(path):
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError('Skill root must be a real directory')
    files = {}
    for entry in sorted(path.rglob('*')):
        if entry.is_symlink():
            raise ValueError('Skill symlinks are not permitted')
        if entry.is_dir():
            continue
        if not entry.is_file() or entry.stat().st_size > 128000:
            raise ValueError('Invalid skill file')
        files[entry.relative_to(path).as_posix()] = entry.read_text()
        if len(files) > 64:
            raise ValueError('Skill has too many files')
    describe(files)
    return files


class Skills:
    def __init__(self, root=None):
        self.root = Path(root or home()).resolve()
        self.store = self.root / 'reviewed-skills'
        self.active = self.root / 'pi/skills'
        self.store.mkdir(parents=True, exist_ok=True)
        self.active.mkdir(parents=True, exist_ok=True)

    def versions(self, name):
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}', name):
            raise ValueError('Invalid skill name')
        if (self.store / name).is_symlink():
            raise ValueError('Version directory must not be a link')
        return self.store / name

    def inspected(self, path, checksum=None):
        info = describe(bundle(path))
        if checksum and info['digest'] != checksum:
            raise ValueError('Skill bytes differ from reviewed digest')
        return info

    def current(self, name):
        path = self.active / name
        if not path.is_symlink():
            if path.exists():
                raise ValueError('Existing skill is unmanaged; review before migration')
            return None
        resolved = path.resolve()
        parent = self.versions(name)
        if resolved.parent != parent or not re.fullmatch('[0-9a-f]{64}', resolved.name):
            raise ValueError('Active skill points outside reviewed versions')
        return self.inspected(resolved, resolved.name)

    def catalog(self):
        items = []
        for path in sorted(self.active.iterdir()):
            try:
                info = self.current(path.name)
                items.append({**info, 'state': 'reviewed', 'path': str(path)})
            except (ValueError, OSError):
                items.append({'name': path.name, 'state': 'unmanaged_or_changed', 'path': str(path)})
        return {'skills': items}

    def activate(self, name, checksum):
        if not re.fullmatch('[0-9a-f]{64}', checksum):
            raise ValueError('Expected reviewed SHA-256 digest')
        directory = self.versions(name) / checksum
        info = self.inspected(directory, checksum)
        if info['name'] != name:
            raise ValueError('Skill name mismatch')
        previous = self.current(name)
        link = self.active / (name + '.pending')
        if link.exists() or link.is_symlink():
            raise ValueError('Unresolved installation; inspect pending link')
        link.symlink_to(directory)
        link.replace(self.active / name)
        receipt = {'name': name, 'digest': checksum,
                   'previous': previous['digest'] if previous else None, 'activated_at': time.time()}
        with (self.store / 'history.jsonl').open('a') as stream:
            stream.write(json.dumps(receipt) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        return receipt

    def install(self, files, checksum):
        info = describe(files)
        if info['digest'] != checksum:
            raise ValueError('Bundle changed since review')
        parent = self.versions(info['name'])
        parent.mkdir(parents=True, exist_ok=True)
        directory = parent / checksum
        self.current(info['name'])  # Refuse to overwrite unmanaged skills.
        if not directory.exists():
            temp = Path(tempfile.mkdtemp(prefix='staged-', dir=parent))
            try:
                for name, content in files.items():
                    private_write(temp / name, content)
                self.inspected(temp, checksum)
                temp.rename(directory)
            finally:
                if temp.exists():
                    shutil.rmtree(temp)
        return self.activate(info['name'], checksum)

    def disable(self, name, checksum):
        current = self.current(name)
        if not current or current['digest'] != checksum:
            raise ValueError('Active skill differs from requested removal')
        (self.active / name).unlink()
        return {'name': name, 'disabled': True, 'retained_version': checksum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['list', 'install', 'rollback', 'disable'])
    parser.add_argument('--name')
    parser.add_argument('--sha256')
    args = parser.parse_args()
    os.umask(0o077)
    engine = Skills()
    if args.command == 'list':
        result = engine.catalog()
    else:
        with lock(engine.root / 'turn.lock'), lock(engine.store / 'install.lock'):
            if args.command == 'install':
                raw = sys.stdin.read(1024001)
                if len(raw) > 1024000:
                    raise ValueError('Bundle exceeds transport bound')
                result = engine.install(json.loads(raw), args.sha256)
            elif args.command == 'rollback':
                result = engine.activate(args.name, args.sha256)
            else:
                result = engine.disable(args.name, args.sha256)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
