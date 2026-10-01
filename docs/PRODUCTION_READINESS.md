# Production Readiness

This document defines the engineering release boundary for the Aadhaar Identity Verification & Trust Gateway.

## Release gates

A release is engineering-ready only when all of the following are green:

1. backend installation and Python compilation;
2. critical static lint checks;
3. high-severity Bandit scan;
4. V2 security/regression tests;
5. Next.js production build;
6. production Docker Compose validation;
7. full-stack smoke test with PostgreSQL, Redis, MinIO, API, worker and frontend;
8. /health/ready reports database, Redis and storage as healthy;
9. production secrets pass startup validation;
10. TLS ingress is configured through Caddy;
11. application metrics are available to Prometheus;
12. Grafana is provisioned against Prometheus;
13. database backups are created and retained;
14. the Aadhaar source-document deletion policy remains enabled unless a documented deployment policy says otherwise.

## Production deployment

Generate a production environment:

```bash
python scripts/generate_production_env.py \
  --domain identity.example.com \
  --email security@example.com
```

Start the hardened stack:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Only Caddy is internet-facing. PostgreSQL, Redis, MinIO and application containers remain private. Grafana and Prometheus bind to localhost by default for secure administrative access.

## TLS

Caddy terminates TLS and obtains/renews certificates for DOMAIN automatically when DNS points to the deployment host and ports 80/443 are reachable.

## Secrets

Never commit .env.production.

The generator creates random secrets for PostgreSQL, Redis, MinIO, application encryption, JWT signing, platform administration and Grafana administration.

For larger deployments, inject these values from a cloud secret manager or Vault.

## Storage

The production MinIO bootstrap creates a private bucket, a dedicated application user and a bucket-scoped policy. The API does not use the MinIO root account.

## Monitoring

Prometheus scrapes http://api:8000/internal/metrics. The endpoint is not routed through the public Caddy configuration.

Grafana is pre-provisioned with Prometheus as its default data source.

## Backups

The production stack creates one PostgreSQL custom-format dump every 24 hours and removes backups older than BACKUP_RETENTION_DAYS.

## Aadhaar Offline e-KYC

Offline e-KYC XML/ZIP verification is implemented and cryptographically validates the configured trust material.

Before external deployment, independently establish the provenance of the configured UIDAI public certificate and operate certificate rotation as a controlled production process.

## Aadhaar App / OVSE readiness

The application now has an explicit production configuration contract for the technical details UIDAI requests during OVSE onboarding:

- organisation display name;
- registered domain;
- HTTPS callback URL;
- public signing certificate;
- optional Android/iOS application ID;
- integration pathway.

The code does not invent unpublished UIDAI callback or QR-generation semantics. After registration, implement the exact UIDAI-supplied contract behind this boundary without redesigning the verification engine.

## Authorised biometric authentication

The provider adapter supports:

- HTTPS-only endpoints;
- bearer-token credentials where used;
- configurable provider CA;
- mTLS client certificate and private key;
- timeout control;
- redirect blocking;
- strict SUCCESS/FAILURE validation;
- mandatory transaction reference on successful authentication.

Raw provider payload is transient and is not persisted by the adapter.

## Release command

```bash
sh scripts/production_smoke_test.sh
```

Do not promote a release while this smoke test or production-readiness CI is red.
