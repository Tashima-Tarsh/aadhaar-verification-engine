#!/usr/bin/env python3
"""Install/start the real single-user application without Docker or Node at runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def write_private(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(content)


def prepare_environment(root=ROOT, data_dir=None):
    root = Path(root).resolve()
    data = Path(data_dir).resolve() if data_dir else root / '.local-data'
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = data / 'settings.env'
    if not path.exists():
        values = {
            'ENVIRONMENT': 'local', 'RUNTIME_MODE': 'single',
            'DATABASE_URL': 'sqlite+aiosqlite:///' + (data / 'verification.sqlite3').as_posix(),
            'LOCAL_DATA_DIR': str(data), 'LOCAL_UI_DIR': str(root / 'frontend' / 'out'),
            'REDIS_URL': 'redis://unused:6379/0',
            'STORAGE_ACCESS_KEY': 'unused-local-filesystem', 'STORAGE_SECRET_KEY': secrets.token_hex(32),
            'ENCRYPTION_KEY': secrets.token_hex(32), 'JWT_SECRET': secrets.token_hex(32),
            'PLATFORM_ADMIN_KEY': secrets.token_hex(32),
            'TRUSTED_HOSTS': '127.0.0.1,localhost', 'CORS_ORIGINS': 'http://127.0.0.1:8000',
            'UIDAI_OFFLINE_XML_CERT_PATH': str(root / 'certs' / 'uidai_offline_publickey_2026.cer'),
            'UIDAI_PUBLIC_KEY_PATH': str(root / 'certs' / 'uidai_offline_publickey_2026.cer'),
            'ALLOW_LEGACY_CUSTOM_QR': 'false', 'LIVENESS_ENABLED': 'false',
            'OVSE_ENABLED': 'false', 'BIOMETRIC_PROVIDER': 'disabled',
            'DELETE_SOURCE_AFTER_PROCESSING': 'true', 'RATE_LIMIT_PER_MINUTE': '300',
            'DOCS_ENABLED': 'true', 'LOG_LEVEL': 'WARNING',
        }
        write_private(path, ''.join(f'{key}={value}\n' for key, value in values.items()))
    values = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            values[key.strip()] = value
    required = ('ENCRYPTION_KEY', 'JWT_SECRET', 'PLATFORM_ADMIN_KEY', 'DATABASE_URL')
    if any(not values.get(k) for k in required):
        raise RuntimeError('Saved local configuration is incomplete. It was preserved; restore your backup.')
    if values.get('RUNTIME_MODE') != 'single':
        raise RuntimeError('Saved configuration is not a single-user installation.')
    # Paths may change when the entire installation is moved, but encryption keys never change.
    values['LOCAL_DATA_DIR'] = str(data)
    values['DATABASE_URL'] = 'sqlite+aiosqlite:///' + (data / 'verification.sqlite3').as_posix()
    values['LOCAL_UI_DIR'] = str(root / 'frontend' / 'out')
    values['UIDAI_OFFLINE_XML_CERT_PATH'] = str(root / 'certs' / 'uidai_offline_publickey_2026.cer')
    values['UIDAI_PUBLIC_KEY_PATH'] = values['UIDAI_OFFLINE_XML_CERT_PATH']
    values['AADHAAR_ENV_FILE'] = str(path)
    return values


def install_runtime():
    runtime = ROOT / '.runtime'
    executable = runtime / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    lock = ROOT / 'requirements-local.lock'
    digest = hashlib.sha256(lock.read_bytes()).hexdigest()
    marker = runtime / 'requirements.sha256'
    if not executable.exists():
        print('Creating the local Python runtime (one-time setup)...', flush=True)
        subprocess.run([sys.executable, '-m', 'venv', str(runtime)], check=True)
    if not marker.exists() or marker.read_text() != digest:
        subprocess.run([str(executable), '-m', 'pip', 'install', '--no-cache-dir',
                        '-r', str(lock)], check=True)
        marker.write_text(digest)
    return executable


def ensure_ui():
    if (ROOT / 'frontend/out/login/index.html').is_file():
        return
    npm = shutil.which('npm')
    if not npm:
        raise RuntimeError('This source checkout has no built interface. Use the single-user ZIP package, '
                           'or install Node.js 22 and run this launcher again for a one-time build.')
    subprocess.run([npm, 'ci'], cwd=ROOT / 'frontend', check=True)
    subprocess.run([npm, 'run', 'build:local'], cwd=ROOT / 'frontend', check=True)


def open_when_ready(port):
    for _ in range(60):
        try:
            with urlopen(f'http://127.0.0.1:{port}/health/ready', timeout=2) as response:
                if response.status == 200:
                    webbrowser.open(f'http://127.0.0.1:{port}/login/')
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--data-dir', type=Path, help='Keep all local data and keys in this folder')
    parser.add_argument('--runtime', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        raise RuntimeError('Python 3.11 or newer is required.')
    if not 1024 <= args.port <= 65535:
        raise RuntimeError('Choose a local port between 1024 and 65535.')
    os.chdir(ROOT)
    if not args.runtime:
        ensure_ui()
        executable = install_runtime()
        result = subprocess.run([str(executable), str(Path(__file__).resolve()), '--runtime', *sys.argv[1:]])
        raise SystemExit(result.returncode)
    values = prepare_environment(data_dir=args.data_dir)
    values['CORS_ORIGINS'] = f'http://127.0.0.1:{args.port},http://localhost:{args.port}'
    os.environ.update(values)
    os.environ['PYTHONPATH'] = str(ROOT)
    sys.path.insert(0, str(ROOT))
    from src.main import app
    import uvicorn
    print(f'\nAadhaar single-user application\nLogin: http://127.0.0.1:{args.port}/login/\n'
          f'Data: {values["LOCAL_DATA_DIR"]}\nStop: Ctrl+C (your login and history are preserved)\n', flush=True)
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(args.port,), daemon=True).start()
    uvicorn.run(app, host='127.0.0.1', port=args.port, workers=1, proxy_headers=False, log_level='warning')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f'Startup failed: {exc}', file=sys.stderr)
        sys.exit(1)
