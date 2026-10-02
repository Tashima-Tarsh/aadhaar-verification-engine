#!/usr/bin/env python3
"""Create the minimal, credential-free single-user distribution."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    required = ['Start-Windows.cmd', 'requirements-local.lock', 'scripts/start_local.py',
                'scripts/start-local.ps1', 'scripts/start-local.sh',
                'certs/uidai_offline_publickey_2026.cer', 'docs/SINGLE_USER.md']
    if not (ROOT / 'frontend/out/login/index.html').is_file():
        raise SystemExit('Build the interface first: cd frontend && npm ci && npm run build:local')
    files = [ROOT / name for name in required]
    files += sorted((ROOT / 'src').rglob('*.py'))
    files += sorted(path for path in (ROOT / 'frontend/out').rglob('*') if path.is_file())
    output = ROOT / 'dist' / 'Aadhaar-Single-User.zip'
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            relative = path.relative_to(ROOT).as_posix()
            if relative == 'docs/SINGLE_USER.md':
                relative = 'START-HERE.md'
            archive.write(path, 'Aadhaar-Single-User/' + relative)
    print(f'{output} ({output.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
