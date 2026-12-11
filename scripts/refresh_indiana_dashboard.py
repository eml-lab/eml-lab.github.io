"""Regenerate the Indiana dashboard's initial interface from its Python source."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'public' / 'indiana-economy-dashboard'
CACHE = ROOT / 'scripts' / 'indiana-dashboard-snapshot.sha256.json'
TEXT_SUFFIXES = {'.py', '.json', '.geojson', '.csv', '.txt', '.css', '.js', '.md', '.html'}


def file_digest(path):
    data = path.read_bytes()
    # Git may change line endings between Windows and Linux checkouts.
    if path.suffix.lower() in TEXT_SUFFIXES:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def source_digest():
    files = [p for p in (BASE / 'python').rglob('*')
             if p.is_file() and '__pycache__' not in p.parts
             and p.suffix.lower() not in {'.pyc', '.pyo'}
             and p.name != '.DS_Store']
    if not (BASE / 'python' / 'build_snapshot.py').is_file():
        raise FileNotFoundError('Dashboard snapshot builder is missing.')
    files.append(Path(__file__).resolve())
    for p in (BASE / 'manifest.json', ROOT / 'scripts' / 'indiana-dashboard-requirements.txt'):
        if p.is_file():
            files.append(p)
    entries = [(p.relative_to(ROOT).as_posix(), file_digest(p)) for p in files]
    return hashlib.sha256(json.dumps(sorted(entries), separators=(',', ':')).encode('utf-8')).hexdigest()


def read_cache():
    try:
        return json.loads(CACHE.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError, UnicodeError):
        return None


def atomic_write(target, data):
    fd, name = tempfile.mkstemp(prefix='.' + target.name + '-', suffix='.tmp', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


def build_snapshot(base):
    # The existing forecast module writes a plot at import time. Build in an
    # isolated temporary copy so the only changed public file is snapshot.json.
    with tempfile.TemporaryDirectory(prefix='indiana-snapshot-') as directory:
        staged = Path(directory) / 'python'
        shutil.copytree(base / 'python', staged,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        env = dict(os.environ, MPLBACKEND='Agg', PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable, 'build_snapshot.py'], cwd=staged,
                       env=env, check=True)
        output = staged.parent / 'snapshot.json'
        data = json.loads(output.read_text(encoding='utf-8'))
        if not isinstance(data.get('layout'), dict) or not data.get('callbacks'):
            raise ValueError('Snapshot builder did not produce a valid dashboard.')
        return output.read_bytes()


def main():
    target = BASE / 'snapshot.json'
    source = source_digest()
    # Check the inputs and the generated output before importing any models.
    if target.is_file() and read_cache() == {
        'source_sha256': source, 'snapshot_sha256': file_digest(target)
    }:
        print('Indiana dashboard snapshot is current; regeneration skipped.')
        return

    try:
        data = build_snapshot(BASE)
    except (ImportError, subprocess.CalledProcessError) as exc:
        raise SystemExit('Snapshot regeneration failed. Existing snapshot preserved. '
                         'If dependencies are missing, run: python -m pip install -r '
                         'scripts/indiana-dashboard-requirements.txt') from exc

    if source_digest() != source:
        raise SystemExit('Dashboard source changed during regeneration. Existing snapshot preserved; rerun the command.')

    if not target.is_file() or target.read_bytes() != data:
        atomic_write(target, data)
        print('Indiana dashboard snapshot regenerated.')
    else:
        print('Indiana dashboard snapshot is already current.')

    # Record the verified correspondence only after a successful build.
    record = {'source_sha256': source, 'snapshot_sha256': file_digest(target)}
    atomic_write(CACHE, (json.dumps(record, indent=2) + '\n').encode('utf-8'))


if __name__ == '__main__':
    main()
