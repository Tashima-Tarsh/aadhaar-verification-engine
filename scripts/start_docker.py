#!/usr/bin/env python3
"""Start the real local Docker stack; preserve secrets, volumes, and operator login."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / '.env'
CREDENTIAL_PATH = ROOT / 'secrets' / 'local-operator.json'
LOGIN_URL = 'http://127.0.0.1:3000/login'
API_URL = 'http://127.0.0.1:8000'


def new_environment():
    token = lambda: secrets.token_hex(32)
    postgres, redis, storage = token(), token(), token()
    return {
        'ENVIRONMENT': 'local',
        'POSTGRES_USER': 'aadhaar_app', 'POSTGRES_PASSWORD': postgres,
        'REDIS_PASSWORD': redis, 'MINIO_ROOT_USER': 'aadhaar_local',
        'MINIO_ROOT_PASSWORD': storage, 'STORAGE_ACCESS_KEY': 'aadhaar_local',
        'STORAGE_SECRET_KEY': storage, 'STORAGE_BUCKET': 'aadhaar-platform',
        'DATABASE_URL': f'postgresql+asyncpg://aadhaar_app:{postgres}@db:5432/aadhaar_platform',
        'REDIS_URL': f'redis://:{redis}@redis:6379/0',
        'STORAGE_ENDPOINT': 'http://minio:9000',
        'ENCRYPTION_KEY': token(), 'JWT_SECRET': token(), 'PLATFORM_ADMIN_KEY': token(),
        'API_BIND': '127.0.0.1', 'FRONTEND_BIND': '127.0.0.1',
        'API_WORKERS': '2', 'CELERY_CONCURRENCY': '2',
        'DOCS_ENABLED': 'true', 'RATE_LIMIT_PER_MINUTE': '120',
        'CORS_ORIGINS': 'http://127.0.0.1:3000,http://localhost:3000',
        'TRUSTED_HOSTS': '127.0.0.1,localhost,api',
        'UIDAI_OFFLINE_XML_CERT_PATH': 'certs/uidai_offline_publickey_2026.cer',
        'UIDAI_PUBLIC_KEY_PATH': 'certs/uidai_offline_publickey_2026.cer',
        'DELETE_SOURCE_AFTER_PROCESSING': 'true',
        'ALLOW_LEGACY_CUSTOM_QR': 'false', 'LIVENESS_ENABLED': 'false',
        'OVSE_ENABLED': 'false', 'BIOMETRIC_PROVIDER': 'disabled',
        'N8N_USER': 'admin', 'N8N_PASSWORD': token(), 'N8N_ENCRYPTION_KEY': token(),
    }


def write_private(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive create prevents accidental key rotation and credentials overwrite.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(content)


def prepare_environment(path=ENV_PATH):
    if not path.exists():
        values = new_environment()
        write_private(path, ''.join(f'{key}={value}\n' for key, value in values.items()))
    values = {}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('\"\'')
    required = ('POSTGRES_PASSWORD', 'REDIS_PASSWORD', 'MINIO_ROOT_PASSWORD',
                'DATABASE_URL', 'REDIS_URL', 'STORAGE_ACCESS_KEY', 'STORAGE_SECRET_KEY',
                'ENCRYPTION_KEY', 'JWT_SECRET', 'PLATFORM_ADMIN_KEY')
    missing = [key for key in required if not values.get(key)]
    if missing:
        raise RuntimeError('Existing .env is incomplete: ' + ', '.join(missing) +
                           '. It was preserved; repair it before starting.')
    if values.get('ENVIRONMENT') not in {'local', 'development'}:
        raise RuntimeError('The local launcher requires ENVIRONMENT=local or development. '
                           'Use the production Compose file for an HTTPS deployment.')
    for key in ('API_BIND', 'FRONTEND_BIND'):
        if values.get(key, '127.0.0.1') != '127.0.0.1':
            raise RuntimeError(f'{key} must be 127.0.0.1 for a local HTTP installation.')
    return values


def compose(*args, capture=False):
    return subprocess.run(
        ['docker', 'compose', '--env-file', str(ENV_PATH), '-f', str(ROOT / 'docker-compose.yml'), *args],
        cwd=ROOT, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    )


def request_json(path, data=None, headers=None, form=False):
    headers = dict(headers or {})
    body = None
    if data is not None:
        body = urlencode(data).encode() if form else json.dumps(data).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    with urlopen(Request(API_URL + path, data=body, headers=headers), timeout=15) as response:
        return json.load(response)


def wait_for_stack(timeout=180):
    deadline = time.monotonic() + timeout
    last_error = 'services have not responded'
    while time.monotonic() < deadline:
        try:
            ready = request_json('/health/ready')
            if ready.get('status') != 'ready':
                raise RuntimeError('API dependencies are not ready')
            with urlopen(LOGIN_URL, timeout=10) as response:
                if response.status != 200 or 'Identity Operator Login' not in response.read().decode():
                    raise RuntimeError('Login page is not ready')
            compose('exec', '-T', 'api', 'celery', '-A', 'src.workers.tasks', 'inspect',
                    'ping', '--timeout', '5', capture=True)
            return
        except (HTTPError, URLError, TimeoutError, RuntimeError, subprocess.CalledProcessError) as exc:
            last_error = str(exc)
            time.sleep(2)
    raise RuntimeError(f'Stack did not become ready: {last_error}')


def operator_credentials(values, path=CREDENTIAL_PATH):
    if path.exists():
        credential = json.loads(path.read_text(encoding='utf-8'))
    else:
        tenant = request_json('/api/v1/tenants', {'name': 'Local-Operator-' + secrets.token_hex(4)},
                              {'X-Admin-Key': values['PLATFORM_ADMIN_KEY']})
        credential = {'name': tenant['name'], 'api_key': tenant['api_key']}
        write_private(path, json.dumps(credential, indent=2) + '\n')
    # A stale key is a visible error; never silently create replacement tenants.
    request_json('/api/v1/auth/token', {'username': credential['name'],
                                       'password': credential['api_key']}, form=True)
    return credential


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--no-build', action='store_true', help='Reuse already built images')
    parser.add_argument('--stop', action='store_true', help='Stop services; preserve all volumes and keys')
    args = parser.parse_args()
    if not shutil.which('docker'):
        raise RuntimeError('Install Docker Desktop and start its Linux container engine first.')
    subprocess.run(['docker', 'info'], check=True, stdout=subprocess.DEVNULL)
    if args.stop:
        if not ENV_PATH.exists():
            raise RuntimeError('No local installation exists in this checkout.')
        compose('stop')
        return
    values = prepare_environment()
    compose('config', '--quiet')
    args_up = ['up', '-d']
    if not args.no_build:
        args_up.append('--build')
    compose(*args_up)
    print('Waiting for the API, database, storage, worker, and login page...', flush=True)
    wait_for_stack()
    credential = operator_credentials(values)
    print(f'\nLogin: {LOGIN_URL}\nTenant: {credential["name"]}\nAPI key: {credential["api_key"]}')
    print('Credentials are preserved in secrets/local-operator.json.\n'
          'Upload your own signed Offline e-KYC ZIP/XML and enter its Share Code.\n'
          'Stop safely: python scripts/start_local.py --stop')
    if not args.no_browser:
        webbrowser.open(LOGIN_URL)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'Local startup failed: {exc}\nInspect: docker compose logs --tail=100 api worker frontend',
              file=sys.stderr)
        sys.exit(1)
