"""One-time maintenance migration. Run from the EML website repository root.
Keeps public/indiana-economy-dashboard authoritative; never changes models or data.
"""
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd().resolve()
BASE = Path('public/indiana-economy-dashboard')
DUPLICATE = Path('src/public/indiana-economy-dashboard')
PAGE = Path('src/pages/dashboards/indiana-forecasting.astro')
DUPLICATE_PAGE = Path('src/src/pages/dashboards/indiana-forecasting.astro')
REFRESH = Path('scripts/refresh_indiana_dashboard.py')
REQUIREMENTS = Path('scripts/indiana-dashboard-requirements.txt')
REQ = '''# Native snapshot build dependencies (Python 3.13 in CI).
numpy==2.3.5
pandas==2.2.3
scipy==1.17.0
statsmodels==0.14.6
scikit-learn==1.8.0
matplotlib==3.10.8
openpyxl==3.1.5
plotly==6.5.2
'''
REFRESH_SOURCE = '''"""Regenerate the Indiana dashboard's initial interface from its Python source."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'public' / 'indiana-economy-dashboard'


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
    try:
        data = build_snapshot(BASE)
    except (ImportError, subprocess.CalledProcessError) as exc:
        raise SystemExit('Snapshot regeneration failed. Existing snapshot preserved. '\n                         'If dependencies are missing, run: python -m pip install -r '\n                         'scripts/indiana-dashboard-requirements.txt') from exc
    target = BASE / 'snapshot.json'
    if target.exists() and target.read_bytes() == data:
        print('Indiana dashboard snapshot is already current.')
        return
    # Write atomically; the browser never sees an incomplete JSON file.
    fd, name = tempfile.mkstemp(prefix='.snapshot-', suffix='.tmp', dir=BASE)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    print('Indiana dashboard snapshot regenerated.')


if __name__ == '__main__':
    main()
'''
CI_STEP = '''      - name: Install Python for Indiana dashboard snapshots
        uses: actions/setup-python@v5
        with:
          python-version: '3.13'
          cache: pip
          cache-dependency-path: scripts/indiana-dashboard-requirements.txt

      - name: Install Indiana dashboard Python dependencies
        run: python -m pip install -r scripts/indiana-dashboard-requirements.txt

'''
IGNORE = '\n# Python dashboard build caches\n__pycache__/\n*.py[cod]\n'


def read(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def files_in(path):
    return {p.relative_to(path).as_posix(): p for p in path.rglob('*')
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'
            and p.name not in ('snapshot.json', '.DS_Store')}


def differences(a, b):
    left, right = files_in(a), files_in(b)
    return sorted(k for k in left.keys() | right.keys()
                  if k not in left or k not in right or
                  hashlib.sha256(left[k].read_bytes()).digest() !=
                  hashlib.sha256(right[k].read_bytes()).digest())


def stage_text(path, content, updates):
    target = ROOT / path
    if not target.exists() or target.read_text(encoding='utf-8') != content:
        updates[path] = content


def main():
    if not (ROOT / BASE / 'python/build_snapshot.py').is_file() or not (ROOT / PAGE).is_file():
        raise SystemExit('Run this script from the EML website repository root.')
    config = read('astro.config.mjs')
    # Do not assume the default if the repository configuration has changed.
    if any(key in config for key in ('publicDir', 'srcDir', 'root:')):
        raise SystemExit('Custom Astro directory configuration detected. No changes made.')
    if '/indiana-economy-dashboard/index.html' not in read(PAGE):
        raise SystemExit('Unexpected dashboard iframe URL. No changes made.')

    updates = {}
    package = json.loads(read('package.json'))
    scripts = package['scripts']
    for k, v in {'dashboard:refresh': 'python scripts/refresh_indiana_dashboard.py',
                 'predev': 'npm run dashboard:refresh',
                 'prebuild': 'npm run dashboard:refresh'}.items():
        if k in scripts and scripts[k] != v:
            raise SystemExit(f'Existing custom npm script {k!r}; refusing to overwrite it.')
        scripts[k] = v
    stage_text(Path('package.json'), json.dumps(package, indent=2, ensure_ascii=False)+'\n', updates)
    workflow = Path('.github/workflows/deploy.yml')
    ci = read(workflow)
    if CI_STEP not in ci:
        anchor = '      - name: Build Astro website\n        run: npm run build\n'
        if ci.count(anchor) != 1 or 'actions/setup-python' in ci:
            raise SystemExit('Unexpected deployment workflow. No changes made.')
        ci = ci.replace(anchor, CI_STEP+anchor, 1)
    stage_text(workflow, ci, updates)
    ignore = read('.gitignore')
    if IGNORE.strip() not in ignore:
        ignore = ignore.rstrip()+'\n'+IGNORE
    stage_text(Path('.gitignore'), ignore, updates)
    for rel, content in [(REFRESH, REFRESH_SOURCE), (REQUIREMENTS, REQ)]:
        if (ROOT/rel).exists() and read(rel) != content:
            raise SystemExit(f'Existing custom file {rel}; refusing to overwrite it.')
        stage_text(rel, content, updates)

    # Keep the actual website source authoritative. Archive divergent duplicate
    # files outside the repository before deleting; do not silently discard edits.
    duplicates = []
    if (ROOT/DUPLICATE).is_dir():
        diffs = differences(ROOT/BASE, ROOT/DUPLICATE)
        duplicates.append((DUPLICATE, diffs))
    if (ROOT/DUPLICATE_PAGE).is_file():
        diff = [] if (ROOT/PAGE).read_bytes() == (ROOT/DUPLICATE_PAGE).read_bytes() else [str(DUPLICATE_PAGE)]
        duplicates.append((DUPLICATE_PAGE, diff))

    # Build successfully before touching any repository files.
    print('Regenerating snapshot from the authoritative dashboard source...', flush=True)
    ns = {'__name__': 'migration_build', '__file__': str(ROOT/REFRESH)}
    exec(compile(REFRESH_SOURCE, str(REFRESH), 'exec'), ns)
    try:
        snapshot = ns['build_snapshot'](ROOT/BASE)
    except Exception as exc:
        raise SystemExit('Snapshot build failed; no changes made. If packages are missing, '
                         'install numpy pandas scipy statsmodels scikit-learn matplotlib openpyxl plotly. '
                         f'\n{exc}') from exc

    if any(diff for _, diff in duplicates):
        backup = Path(tempfile.mkdtemp(prefix=ROOT.name+'-dashboard-duplicate-', dir=ROOT.parent))
        for path, diff in duplicates:
            if not diff:
                continue
            dest = backup/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            if (ROOT/path).is_dir():
                shutil.copytree(ROOT/path, dest)
            else:
                shutil.copy2(ROOT/path, dest)
            print(f'Divergent files in {path}:')
            for k in diff:
                print('  '+k)
        print(f'Divergent duplicate content saved outside repository: {backup}')
        print('The root public/ copy remains authoritative; review backup for any duplicate-only edits.')

    for rel, content in updates.items():
        target = ROOT/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    target = ROOT/BASE/'snapshot.json'
    fd, name = tempfile.mkstemp(prefix='.snapshot-', suffix='.tmp', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as f: f.write(snapshot)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    for path, _ in duplicates:
        target = ROOT/path
        if target.is_dir(): shutil.rmtree(target)
        else: target.unlink()
        # Only remove now-empty duplicate directories, never normal src/.
        parent = target.parent
        while parent != ROOT/'src' and parent != ROOT:
            try: parent.rmdir()
            except OSError: break
            parent = parent.parent
    print('Migration complete. Only public/indiana-economy-dashboard/ is authoritative.')
    print('npm run dev and npm run build now regenerate the snapshot automatically.')
    print('For an already-running dev server: npm run dashboard:refresh, then refresh the browser.')
    print('No Git commit or deployment performed.')


if __name__ == '__main__':
    main()
