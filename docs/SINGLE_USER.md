# Single-user local installation (no Docker)

Use this installation for one operator on one computer. It runs the real FastAPI
application, the real signature verifier, a persistent SQLite database, encrypted
local files, and a durable local worker. The packaged browser interface is a
production build that calls the real local API. There are no seeded verification
records, demo accounts, simulated decisions, or external databases.

## Windows: run the download

1. Install Python 3.11 or newer if it is not already installed.
2. Extract **Aadhaar-Single-User.zip** completely into a folder you can write to.
3. Double-click **Start-Windows.cmd**. The first launch installs the pinned Python
   packages into `.runtime`; an internet connection is needed for this install.
4. Open **http://127.0.0.1:8000/login/** after startup. The launcher opens it
   automatically unless `--no-browser` is used.
5. Copy the **Login name** and **API key** printed in the terminal into the login
   form. Your private credentials are saved in `.local-data/operator.json`.
6. Upload your own UIDAI-signed Paperless Offline e-KYC ZIP or XML. ZIP uploads
   require the correct Share Code. Record consent and submit the file.

The address works on the computer running the application. It does not start a
server merely by opening the URL. Keep the terminal open while using the app.
Stop with Ctrl+C; restart by double-clicking the same launcher. Keys, login and
history are preserved. Pending/interrupted jobs resume after restart.

Alternatively, from the extracted folder:

```powershell
py -3 scripts/start_local.py
```

macOS/Linux:

```sh
python3 scripts/start_local.py
```

If port 8000 is occupied, use `--port 8001` and open the printed address.
`--data-dir PATH` puts the database, encrypted documents and private keys in a
chosen folder. Only one app instance may open that data folder at a time.

## Disk use and data

The measured Python dependency installation on Linux/Python 3.11 is approximately
90 MB. The packaged interface is about 1.5 MB. Windows installation size can vary;
Python itself and your growing verification history are additional. The package
does not install Docker, PostgreSQL, Redis, MinIO, Node.js, OCR or ML model weights.
There is no runtime download after the initial dependency install.

Uploads are encrypted before they are written to disk and deleted after
processing. Personal result fields (name, masked Aadhaar, date of birth, gender
and address) are encrypted in SQLite and decrypted by the application for the
logged-in operator. The encryption key lives in `.local-data/settings.env`.
Keep this folder private. Back up the entire `.local-data` folder while the app is
stopped: copying only the SQLite file is insufficient, because keys are required
to read encrypted records. Do not delete this folder when updating the code.

## Supported verification

Supported now: digitally signed Paperless Offline e-KYC XML and password-protected
ZIP, single and batch submission, signature rejection, processing status, result
lookup, dashboard, CSV reporting, login, CSRF protection, refresh-token replay
protection, encrypted persistence and interrupted-job recovery.

Aadhaar App/OpenID4VP, Aadhaar card QR/PDF scanning and live biometric authentication
are not implemented end to end in this installation. The application rejects
unsupported uploads and does not manufacture an authenticated identity result.
The local ZIP/XML verifier uses the repository's UIDAI offline public certificate.
A signature-verified credential is not a live biometric identity check.

## Verification evidence

The change passes 68 backend tests. The single-user integration test
uses real HTTP, SQLite, encrypted disk storage and the actual processing worker.
It generates an isolated test signing key (never installed into the delivered
trust store) to check valid XML/ZIP, altered signatures, wrong Share Code, consent,
CSRF, cross-tenant access, token replay, batch results, reports, deletion, encrypted
fields, persistence and recovery after restart. A fresh real UIDAI-issued positive
document has not been supplied for acceptance testing. A Chromium browser check also
passed login, navigation, real upload rejection, bulk result lookup and CSV download.
The frontend production dependency audit reported zero vulnerabilities at build time.

## Source checkout

The downloadable ZIP includes the already built interface. When running from a
Git clone instead, Node.js 22 is required once to build it (`npm ci` and
`npm run build:local` in `frontend`). The launcher performs this build if the
export is absent. Node.js is not used when running the built application.

Developer checks:

```sh
python -m pip install -r requirements-local.lock
python scripts/smoke_single.py
python scripts/package_single.py
```

The existing distributed deployment remains available separately. A production
build alone is not a claim of production certification or completion of the
external Aadhaar App/biometric integrations.
