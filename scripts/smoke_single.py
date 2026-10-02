#!/usr/bin/env python3
"""Exercise real HTTP + SQLite + files + worker with an isolated test signing key.

No production certificate is replaced. Test identity fixtures are generated only in
an automatically removed temporary directory. No mock queue, storage, or results.
"""
import base64
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
import uuid
from cryptography.fernet import Fernet
import time

import httpx
import lxml.etree as etree
import pyzipper
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

ROOT = Path(__file__).resolve().parents[1]
DS = 'http://www.w3.org/2000/09/xmldsig#'


def signed_xml(key):
    root = etree.Element('OfflinePaperlessKyc', referenceId='123420261002000000000')
    uid = etree.SubElement(root, 'UidData')
    etree.SubElement(uid, 'Poi', name='ISOLATED TEST PERSON', dob='01-01-1990', gender='M')
    etree.SubElement(uid, 'Poa', house='TEST HOUSE', loc='Test City', state='Delhi', pc='110001')
    digest = base64.b64encode(hashlib.sha256(etree.tostring(root, method='c14n')).digest()).decode()
    signature = etree.SubElement(root, '{%s}Signature' % DS, nsmap={None: DS})
    info = etree.SubElement(signature, '{%s}SignedInfo' % DS)
    etree.SubElement(info, '{%s}CanonicalizationMethod' % DS,
                     Algorithm='http://www.w3.org/TR/2001/REC-xml-c14n-20010315')
    etree.SubElement(info, '{%s}SignatureMethod' % DS,
                     Algorithm='http://www.w3.org/2001/04/xmldsig-more#rsa-sha256')
    reference = etree.SubElement(info, '{%s}Reference' % DS, URI='')
    transforms = etree.SubElement(reference, '{%s}Transforms' % DS)
    etree.SubElement(transforms, '{%s}Transform' % DS, Algorithm=DS + 'enveloped-signature')
    etree.SubElement(reference, '{%s}DigestMethod' % DS, Algorithm='http://www.w3.org/2001/04/xmlenc#sha256')
    etree.SubElement(reference, '{%s}DigestValue' % DS).text = digest
    value = key.sign(etree.tostring(info, method='c14n'), padding.PKCS1v15(), hashes.SHA256())
    etree.SubElement(signature, '{%s}SignatureValue' % DS).text = base64.b64encode(value).decode()
    return etree.tostring(root)


def main():
    with tempfile.TemporaryDirectory(prefix='aadhaar-single-test-') as temporary:
        folder = Path(temporary)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        trust = folder / 'test-public-key.pem'
        trust.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                       serialization.PublicFormat.SubjectPublicKeyInfo))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        database = folder / 'verification.sqlite3'
        env = dict(os.environ)
        env.update({
            'ENVIRONMENT': 'local', 'RUNTIME_MODE': 'single',
            'DATABASE_URL': 'sqlite+aiosqlite:///' + database.as_posix(),
            'REDIS_URL': 'redis://unused:6379', 'STORAGE_ACCESS_KEY': 'unused',
            'STORAGE_SECRET_KEY': 'test' * 16, 'LOCAL_DATA_DIR': str(folder),
            'LOCAL_UI_DIR': str(ROOT / 'frontend/out'),
            'ENCRYPTION_KEY': os.urandom(32).hex(), 'JWT_SECRET': os.urandom(32).hex(),
            'PLATFORM_ADMIN_KEY': os.urandom(32).hex(),
            'UIDAI_OFFLINE_XML_CERT_PATH': str(trust), 'UIDAI_PUBLIC_KEY_PATH': str(trust),
            'TRUSTED_HOSTS': '127.0.0.1,localhost', 'ALLOW_LEGACY_CUSTOM_QR': 'false',
            'LIVENESS_ENABLED': 'false', 'OVSE_ENABLED': 'false', 'BIOMETRIC_PROVIDER': 'disabled',
            'DELETE_SOURCE_AFTER_PROCESSING': 'true', 'RATE_LIMIT_PER_MINUTE': '5000',
            'LOG_LEVEL': 'WARNING', 'AADHAAR_ENV_FILE': str(folder / 'absent.env'),
        })
        base = f'http://127.0.0.1:{port}'

        @contextmanager
        def server():
            with (folder / 'server.log').open('a') as log:
                process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'src.main:app',
                    '--host', '127.0.0.1', '--port', str(port), '--no-proxy-headers', '--log-level', 'warning'],
                    cwd=ROOT, env=env, stdout=log, stderr=log)
                try:
                    for _ in range(100):
                        if process.poll() is not None:
                            raise AssertionError('Single-user server exited during startup')
                        try:
                            if httpx.get(base + '/health/ready', timeout=1, trust_env=False).status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(0.1)
                    else:
                        raise AssertionError('Readiness timed out')
                    yield
                finally:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()

        def terminal(client, request_id, headers):
            for _ in range(100):
                response = client.get(f'/api/v1/verify/{request_id}/status', headers=headers)
                assert response.status_code == 200, response.text
                if response.json()['status'] in {'COMPLETED', 'FAILED'}:
                    return response.json()
                time.sleep(0.1)
            raise AssertionError('Local worker did not finish')

        with server(), httpx.Client(base_url=base, timeout=10, trust_env=False) as client:
            assert client.get('/login/').status_code == 200
            assert client.get('/api/v1/reports/summary').status_code == 401
            credentials = json.loads((folder / 'operator.json').read_text())
            auth = {'X-API-Key': credentials['api_key']}
            login_data = {'username': credentials['name'], 'password': credentials['api_key']}
            assert client.post('/api/v1/auth/browser-login', data=login_data).status_code == 200
            assert client.post('/api/v1/verify', data={'reference_id': 'csrf'}).status_code == 403
            csrf = {'X-CSRF-Token': client.cookies.get('id_csrf')}
            xml = signed_xml(key)
            form = {'reference_id': 'signed-xml', 'consent_obtained': 'true', 'purpose': 'SELF_TEST'}
            submitted = client.post('/api/v1/verify', data=form, headers=csrf,
                                    files={'file': ('signed.xml', xml, 'application/xml')})
            assert submitted.status_code == 202, submitted.text
            request_id = submitted.json()['request_id']
            result = terminal(client, request_id, auth)
            assert result['verification_outcome'] == 'CREDENTIAL_VERIFIED', result
            assert result['name'] == 'ISOLATED TEST PERSON'
            assert result['masked_aadhaar'] == 'XXXX XXXX 1234'
            repeated = client.post('/api/v1/verify', data=form, headers=auth,
                                    files={'file': ('signed.xml', xml, 'application/xml')})
            assert repeated.json()['request_id'] == request_id
            tampered = client.post('/api/v1/verify', headers=auth,
                data={**form, 'reference_id': 'tampered'},
                files={'file': ('tampered.xml', xml.replace(b'TEST HOUSE', b'EVIL HOUSE'), 'application/xml')})
            bad = terminal(client, tampered.json()['request_id'], auth)
            assert bad['verification_outcome'] == 'INVALID_SIGNATURE', bad
            archive = io.BytesIO()
            with pyzipper.AESZipFile(archive, 'w', compression=pyzipper.ZIP_DEFLATED,
                                    encryption=pyzipper.WZ_AES) as zipped:
                zipped.setpassword(b'1234')
                zipped.writestr('offline.xml', xml)
            zipped_request = client.post('/api/v1/verify', headers=auth,
                data={**form, 'reference_id': 'signed-zip', 'password': '1234'},
                files={'file': ('offline.zip', archive.getvalue(), 'application/zip')})
            assert terminal(client, zipped_request.json()['request_id'], auth)['verification_outcome'] == 'CREDENTIAL_VERIFIED'
            wrong = client.post('/api/v1/verify', headers=auth,
                data={**form, 'reference_id': 'wrong-password', 'password': 'wrong'},
                files={'file': ('offline.zip', archive.getvalue(), 'application/zip')})
            assert terminal(client, wrong.json()['request_id'], auth)['status'] == 'FAILED'
            batch = client.post('/api/v1/batch', headers=auth,
                data={'consent_obtained': 'true'}, files=[
                    ('files', ('one.xml', xml, 'application/xml')),
                    ('files', ('two.xml', b'<OfflinePaperlessKyc/>', 'application/xml'))])
            assert batch.status_code == 202, batch.text
            job_id = batch.json()['job_id']
            for _ in range(100):
                job = client.get(f'/api/v1/batch/{job_id}/status', headers=auth).json()
                if job['status'] in {'COMPLETED', 'FAILED', 'PARTIAL'}:
                    break
                time.sleep(0.1)
            assert job['status'] == 'PARTIAL', job
            rows = client.get(f'/api/v1/batch/{job_id}/results', headers=auth)
            assert rows.status_code == 200 and len(rows.json()['results']) == 2, rows.text
            other = client.post('/api/v1/tenants', headers={'X-Admin-Key': env['PLATFORM_ADMIN_KEY']},
                                json={'name': 'Other-Tenant'}).json()
            # Clear browser cookies so no owner session can act as an auth fallback.
            client.cookies.clear()
            assert client.get(f'/api/v1/verify/{request_id}/status',
                              headers={'X-API-Key': other['api_key']}).status_code == 404
            refresh = client.post('/api/v1/auth/token', data=login_data).json()['refresh_token']
            rotated = client.post('/api/v1/auth/refresh', json={'refresh_token': refresh})
            assert rotated.status_code == 200
            assert client.post('/api/v1/auth/refresh', json={'refresh_token': refresh}).status_code == 401
            report = client.get('/api/v1/reports/summary', headers=auth).json()
            assert report['completed'] == 3 and report['failed'] == 3, report
            assert client.get('/api/v1/reports/export/csv', headers=auth).status_code == 200
            # Wait for post-decision cleanup, then inspect actual persisted disk state.
            for _ in range(50):
                if not list((folder / 'objects').glob('*.enc')):
                    break
                time.sleep(0.1)
            assert not list((folder / 'objects').glob('*.enc')), 'Source files were retained'
            with closing(sqlite3.connect(database)) as db, db:
                raw_name = db.execute('select full_name from verification_results where full_name is not null').fetchone()[0]
                assert 'ISOLATED TEST PERSON' not in raw_name and raw_name.startswith('gAAAA')
                assert db.execute("select count(*) from local_jobs where state!='DONE'").fetchone()[0] == 0
            saved_credentials = (folder / 'operator.json').read_bytes()
            summary_before_restart = report
        # Reproduce a crash with a committed RUNNING job and encrypted source still on disk.
        recovery_id = uuid.uuid4()
        recovery_key = recovery_id.hex + '.enc'
        fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(env['ENCRYPTION_KEY'].encode()).digest()))
        (folder / 'objects' / recovery_key).write_bytes(b'IDVENC1:' + fernet.encrypt(xml))
        with closing(sqlite3.connect(database)) as db, db:
            tenant_id = db.execute('select id from tenants where name=?', (credentials['name'],)).fetchone()[0]
            db.execute("""insert into verification_requests
                (id, tenant_id, reference_id, source_type, status, purpose, consent_obtained,
                 created_at, document_storage_key)
                values (?, ?, 'recovered-work', 'OFFLINE_EKYC_XML', 'PROCESSING', 'SELF_TEST', 1, ?, ?)""",
                (recovery_id.hex, tenant_id, datetime.utcnow().isoformat(' '), recovery_key))
            payload = {'request_id': str(recovery_id), 'tenant_id': str(uuid.UUID(tenant_id)),
                       'reference_id': 'recovered-work', 'storage_key': recovery_key,
                       'source_type': 'OFFLINE_EKYC_XML', 'password_encrypted': None}
            db.execute("insert into local_jobs (request_id,payload_json,state,attempts,available_at) values (?,?, 'RUNNING',1,?)",
                       (recovery_id.hex, json.dumps(payload), datetime.utcnow().isoformat(' ')))
        with server(), httpx.Client(base_url=base, timeout=10, trust_env=False) as client:
            assert (folder / 'operator.json').read_bytes() == saved_credentials
            assert client.post('/api/v1/auth/token', data=login_data).status_code == 200
            recovered = terminal(client, str(recovery_id), auth)
            assert recovered['verification_outcome'] == 'CREDENTIAL_VERIFIED', recovered
            after = client.get('/api/v1/reports/summary', headers=auth).json()
            assert after['completed'] == summary_before_restart['completed'] + 1
            assert after['failed'] == summary_before_restart['failed']
            assert client.post('/api/v1/auth/refresh', json={'refresh_token': refresh}).status_code == 401
            assert client.get(f'/api/v1/verify/{request_id}/status', headers=auth).json()['name'] == 'ISOLATED TEST PERSON'
        print('PASS: real single-user HTTP, login, CSRF, signed XML/ZIP, tamper rejection, wrong password, '
              'idempotency, batch processing/results, tenant isolation, refresh replay protection, '
              'reports/CSV, encrypted result fields, source deletion, restart persistence, and recovery of an interrupted job.')


if __name__ == '__main__':
    main()
