#!/usr/bin/env python3
"""Run a real end-to-end Aadhaar Offline e-KYC verification against a deployment.

The script prints only a minimal trust summary by default. Use --show-details only
when running in a private terminal and you intentionally want the complete response.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True, help="Path to Aadhaar Offline e-KYC ZIP/XML")
    parser.add_argument("--share-code", default="", help="Offline e-KYC Share Code for ZIP files")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--env-file", default=".env.production")
    parser.add_argument("--show-details", action="store_true")
    parser.add_argument("--insecure", action="store_true", help="Disable TLS verification for local testing only")
    args = parser.parse_args()

    source = Path(args.file)
    if not source.is_file():
        raise SystemExit(f"File not found: {source}")

    env = dotenv_values(args.env_file)
    admin_key = env.get("PLATFORM_ADMIN_KEY")
    if not admin_key:
        raise SystemExit(f"PLATFORM_ADMIN_KEY is missing from {args.env_file}")

    verify_tls = not args.insecure
    base = args.base_url.rstrip("/")
    tenant_name = f"e2e-self-test-{int(time.time())}"

    with httpx.Client(timeout=30.0, verify=verify_tls, follow_redirects=False) as client:
        tenant = client.post(
            f"{base}/api/v1/tenants",
            headers={"X-Admin-Key": admin_key},
            json={"name": tenant_name},
        )
        tenant.raise_for_status()
        tenant_payload = tenant.json()
        api_key = tenant_payload["api_key"]

        data = {
            "reference_id": f"SELF-TEST-{int(time.time())}",
            "consent_obtained": "true",
            "consent_version": "identity-self-test-v1",
            "purpose": "SELF_TEST",
        }
        if args.share_code:
            data["password"] = args.share_code

        with source.open("rb") as handle:
            submission = client.post(
                f"{base}/api/v1/verify",
                headers={"X-API-Key": api_key},
                data=data,
                files={"file": (source.name, handle)},
            )
        submission.raise_for_status()
        submitted = submission.json()
        request_id = submitted["request_id"]

        result = submitted
        for _ in range(60):
            if result.get("status") in {"COMPLETED", "FAILED"}:
                break
            time.sleep(2)
            response = client.get(
                f"{base}/api/v1/verify/{request_id}/status",
                headers={"X-API-Key": api_key},
            )
            response.raise_for_status()
            result = response.json()

    if args.show_details:
        print(json.dumps(result, indent=2, default=str))
    else:
        summary = {
            "request_id": result.get("request_id"),
            "status": result.get("status"),
            "verification_outcome": result.get("verification_outcome"),
            "credential_signature_valid": result.get("credential_signature_valid"),
            "masked_aadhaar": result.get("masked_aadhaar"),
            "error_code": result.get("error_code"),
        }
        print(json.dumps(summary, indent=2, default=str))

    if result.get("verification_outcome") != "CREDENTIAL_VERIFIED":
        sys.exit(1)


if __name__ == "__main__":
    main()
