#!/usr/bin/env sh
set -eu

# This destructive cleanup is confined to a newly named, disposable smoke project.
COMPOSE_PROJECT_NAME="aadhaar-smoke-$(date +%s)-$$"
export COMPOSE_PROJECT_NAME

ENV_FILE="${ENV_FILE:-.env.production}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

cleanup() {
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" down -v --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config >/dev/null
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build db redis minio minio_init api worker frontend

i=0
while [ "$i" -lt 30 ]; do
  if docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T api       curl -fsS http://localhost:8000/health/ready >/tmp/readiness.json 2>/dev/null; then
    cat /tmp/readiness.json
    echo

    docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T api python - <<'PY'
import os
import time
import uuid

import httpx

base = "http://localhost:8000"
tenant_name = f"smoke-{uuid.uuid4().hex[:12]}"
admin_key = os.environ["PLATFORM_ADMIN_KEY"]

with httpx.Client(timeout=20.0, follow_redirects=False) as client:
    tenant = client.post(
        f"{base}/api/v1/tenants",
        headers={"X-Admin-Key": admin_key},
        json={"name": tenant_name},
    )
    tenant.raise_for_status()
    api_key = tenant.json()["api_key"]

    login = client.post(
        f"{base}/api/v1/auth/browser-login",
        data={"username": tenant_name, "password": api_key},
    )
    login.raise_for_status()

    set_cookie_headers = login.headers.get_list("set-cookie")
    assert any("id_access=" in h and "HttpOnly" in h and "Secure" in h for h in set_cookie_headers)
    assert any("id_refresh=" in h and "HttpOnly" in h and "Secure" in h for h in set_cookie_headers)
    assert any("id_csrf=" in h and "Secure" in h for h in set_cookie_headers)

    access = login.cookies.get("id_access")
    refresh = login.cookies.get("id_refresh")
    csrf = login.cookies.get("id_csrf")
    assert access and refresh and csrf

    cookie_header = f"id_access={access}; id_refresh={refresh}; id_csrf={csrf}"
    summary = client.get(
        f"{base}/api/v1/reports/summary?days=1",
        headers={"Cookie": cookie_header},
    )
    summary.raise_for_status()

    verification = client.post(
        f"{base}/api/v1/verify",
        headers={
            "Cookie": cookie_header,
            "X-CSRF-Token": csrf,
        },
        data={
            "reference_id": f"SMOKE-{uuid.uuid4().hex}",
            "consent_obtained": "true",
            "consent_version": "smoke-v1",
            "purpose": "CI_SMOKE_TEST",
        },
        files={
            "file": (
                "invalid-offline-ekyc.xml",
                b"<OfflinePaperlessKyc referenceId='123420260101000000000'></OfflinePaperlessKyc>",
                "application/xml",
            )
        },
    )
    verification.raise_for_status()
    request_id = verification.json()["request_id"]

    terminal = None
    for _ in range(30):
        status_response = client.get(
            f"{base}/api/v1/verify/{request_id}/status",
            headers={"Cookie": cookie_header},
        )
        status_response.raise_for_status()
        payload = status_response.json()
        if payload["status"] in {"COMPLETED", "FAILED"}:
            terminal = payload
            break
        time.sleep(1)

    assert terminal is not None, "verification worker never reached a terminal state"
    assert terminal["status"] == "FAILED", terminal
    assert terminal.get("verification_outcome") in {"INVALID_SIGNATURE", "ERROR", "INCONCLUSIVE"}, terminal

print("Auth + CSRF + storage + queue + worker smoke path passed.")
PY

    echo "Production smoke test passed."
    exit 0
  fi
  i=$((i + 1))
  sleep 5
done

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" logs --tail=200 api worker
echo "Production smoke test failed." >&2
exit 1
