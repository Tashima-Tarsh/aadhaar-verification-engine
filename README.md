# Aadhaar Identity Verification & Trust Gateway

## Run on one computer without Docker

See [the single-user installation guide](docs/SINGLE_USER.md). The downloadable
package runs a built UI, SQLite, encrypted local storage, and a persistent worker
under one Python process. Start with `Start-Windows.cmd` or
`python scripts/start_local.py`; open `http://127.0.0.1:8000/login/` after startup.
The supported local verification path is signed Offline e-KYC ZIP/XML.

The distributed deployment described below is a separate installation option.

> **Verify the credential. Authenticate the person. Preserve the evidence.**

[![Production Readiness](https://github.com/Tashima-Tarsh/aadhaar-verification-engine/actions/workflows/production-readiness.yml/badge.svg)](https://github.com/Tashima-Tarsh/aadhaar-verification-engine/actions/workflows/production-readiness.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async_API-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Identity_Records-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Deployable-2496ED?logo=docker&logoColor=white)

A production-oriented, self-hostable identity verification platform for **consent-based Aadhaar credential verification** and **authorised identity authentication**.

The platform is designed to sit behind enterprise applications, digital onboarding flows, kiosks, visitor systems, CRMs, PMS platforms, workforce systems, service portals and custom applications as a reusable **identity trust layer**.

---

## Why this exists

Identity systems often collapse three very different events into one generic “verified” result:

```text
DOCUMENT PROCESSED
        ≠
CREDENTIAL VERIFIED
        ≠
PERSON AUTHENTICATED
```

This project keeps those trust states separate.

A document may be readable without being authentic.

A credential may be authentic without proving that the person presenting it is the credential holder.

A person should only be marked authenticated when stronger, authorised evidence supports that conclusion.

That distinction is the foundation of the architecture.

---

## Product purpose

The **Aadhaar Identity Verification & Trust Gateway** provides a reusable verification layer for organisations that need to establish Aadhaar credential authenticity and maintain a clear audit trail of how an identity decision was reached.

It can support permitted workflows such as:

- customer onboarding
- employee and contractor onboarding
- visitor management
- hospitality and travel check-in
- account registration and service activation
- assisted verification counters
- self-service kiosks
- enterprise access workflows
- vendor verification
- financial-services onboarding
- insurance and lending workflows
- digital-platform identity checks
- custom public- or private-sector service flows

The engine is deliberately **purpose-neutral**. The deploying organisation remains responsible for ensuring that its specific Aadhaar use case, consent flow and authentication model are permitted and correctly implemented.

---

## Core trust model

```text
                         IDENTITY REQUEST
                               │
                               ▼
                     Consent + Purpose
                               │
                               ▼
                      Aadhaar Credential
                               │
                               ▼
                  Cryptographic Verification
                               │
                  ┌────────────┴────────────┐
                  │                         │
               INVALID                    VALID
                  │                         │
                  ▼                         ▼
          INVALID_SIGNATURE       CREDENTIAL_VERIFIED
                                            │
                                            ▼
                              Optional Authorised Auth
                                            │
                    ┌───────────────────────┼───────────────────────┐
                    │                       │                       │
                  FACE                FINGERPRINT                IRIS
                    │                       │                       │
                    └───────────────────────┼───────────────────────┘
                                            │
                                            ▼
                                   AUA / Sub-AUA Gateway
                                            │
                                            ▼
                                  Authorised Auth Result
                                            │
                                            ▼
                                  IDENTITY_AUTHENTICATED
```

---

## What the platform does

### 1. Aadhaar Offline e-KYC verification

The primary backend trust path supports **Aadhaar Paperless Offline e-KYC ZIP/XML**.

The engine can:

- accept an Offline e-KYC package
- use the user-provided Share Code
- securely extract XML
- parse signed identity attributes
- validate XML digital signatures
- detect tampering
- reject unsigned or invalid credentials
- extract available identity fields
- derive a masked Aadhaar representation
- extract the embedded photo where available
- persist structured verification evidence
- return an explicit trust outcome

Successful parsing alone does **not** produce a verified result.

---

### 2. Explicit identity outcomes

The platform does not use one ambiguous success flag.

Typical lifecycle states include:

```text
PENDING
PROCESSING
COMPLETED
FAILED

CREDENTIAL_VERIFIED
INVALID_SIGNATURE
INCONCLUSIVE
QUEUE_ERROR

IDENTITY_AUTHENTICATED
```

This makes it possible to distinguish technical completion from identity trust.

---

### 3. Consent and purpose evidence

Each verification can record:

- tenant / requesting organisation
- verification purpose
- consent status
- consent timestamp
- consent version
- external reference ID
- credential-verification result
- authentication method
- final identity outcome

Example purposes may include:

```text
CUSTOMER_ONBOARDING
EMPLOYEE_VERIFICATION
VISITOR_ACCESS
HOTEL_CHECKIN
SERVICE_ACTIVATION
```

The core engine is not hard-wired to any one industry.

---

### 4. Privacy-first source retention

The default configuration is designed to minimise unnecessary Aadhaar document retention.

```env
DELETE_SOURCE_AFTER_PROCESSING=true
```

The platform can delete the uploaded Aadhaar source object after processing while retaining only the verification result and audit evidence required by the deployment policy.

The default design principle is:

```text
Purpose Limitation
        +
Consent Evidence
        +
Data Minimisation
        +
Masked Identity
        +
Minimal Source Retention
        +
Auditable Trust Decisions
```

---

### 5. Authorised identity authentication boundary

The platform includes an integration boundary for:

```text
FACE
FINGERPRINT
IRIS
OTP
```

It deliberately does **not** manufacture Aadhaar biometric authentication locally.

The intended architecture is:

```text
Enterprise Application
        │
        ▼
Aadhaar Identity Gateway
        │
        ▼
Authorised Authentication Provider
        │
        ▼
AUA / Sub-AUA / ASA Infrastructure
        │
        ▼
Authorised Authentication Result
```

Only a successful response from a configured authorised provider can elevate:

```text
CREDENTIAL_VERIFIED
```

to:

```text
IDENTITY_AUTHENTICATED
```

If no authorised provider has been configured:

```env
BIOMETRIC_PROVIDER=disabled
```

the system fails closed rather than pretending a biometric match occurred.

---

## Designed for multiple sectors

### Enterprise identity

- employee verification
- vendor verification
- contractor onboarding
- visitor management
- facility-access workflows

### Financial services

- customer onboarding
- lending workflows
- insurance onboarding
- identity checks within regulated KYC processes

### Travel and hospitality

- hotel and resort check-in
- guest houses
- serviced apartments
- travel-platform verification

### Digital platforms

- user registration
- account recovery
- high-trust actions
- marketplace verification
- service activation

### Physical verification

- reception desks
- kiosks
- visitor gates
- service centres
- assisted verification counters

---

## System architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                     CLIENT APPLICATIONS                     │
│                                                             │
│ Web │ Mobile │ CRM │ PMS │ HRMS │ Kiosk │ Custom Platform  │
└──────────────────────────┬──────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│            AADHAAR IDENTITY VERIFICATION GATEWAY            │
│                                                             │
│ Tenant Isolation │ Auth │ Consent │ Purpose │ Rate Limiting │
│ Idempotency │ Request Lifecycle │ Audit │ Reporting         │
└──────────────────────────┬──────────────────────────────────┘
                           │
               ┌───────────┴───────────┐
               │                       │
               ▼                       ▼
┌──────────────────────────┐  ┌───────────────────────────────┐
│ OFFLINE CREDENTIAL TRUST │  │ AUTHORISED AUTHENTICATION    │
│                          │  │                               │
│ Offline e-KYC ZIP/XML    │  │ Face                          │
│ Share Code               │  │ Fingerprint                   │
│ Secure XML Parsing       │  │ Iris                          │
│ XML Digital Signature    │  │ OTP                           │
│ UIDAI Trust Material     │  │ External AUA/Sub-AUA Gateway │
└─────────────┬────────────┘  └──────────────┬────────────────┘
              │                              │
              ▼                              ▼
    CREDENTIAL_VERIFIED           IDENTITY_AUTHENTICATED
              │                              │
              └──────────────┬───────────────┘
                             ▼
                   ┌───────────────────┐
                   │ EVIDENCE + AUDIT  │
                   │                   │
                   │ PostgreSQL        │
                   │ Verification Log  │
                   │ Trust Outcome     │
                   └───────────────────┘
```

---

## Technology stack

| Layer | Technology |
|---|---|
| API | FastAPI |
| Runtime | Python 3.11 |
| Database | PostgreSQL |
| ORM | SQLAlchemy Async |
| Migrations | Alembic |
| Task Queue | Celery |
| Queue / Session Backend | Redis |
| Object Storage | MinIO / S3-compatible |
| Secure XML Parsing | lxml |
| ZIP Processing | pyzipper / zipfile |
| Cryptography | Python `cryptography` |
| Authentication | API Key + JWT |
| Frontend | Next.js |
| Containers | Docker |
| Local Orchestration | Docker Compose |
| CI | GitHub Actions |

---

## Multi-tenant identity infrastructure

Every verification belongs to a tenant.

Database-level idempotency is enforced with:

```text
UNIQUE(tenant_id, reference_id)
```

This prevents the same tenant reference from silently creating multiple independent identity decisions.

The API creates the verification record once, and the worker processes that same request UUID.

```text
Client
  │
  ▼
POST /verify
  │
  ▼
Create VerificationRequest
  │
  ▼
Return Request UUID
  │
  ▼
Celery receives same UUID
  │
  ▼
Verification Engine
  │
  ▼
Persist Result
  │
  ▼
Client polls same UUID
```

---

## Security architecture

Production V3 adds a hardened deployment boundary around the verification path, including automatic TLS ingress, generated production secrets, internal-only data services, Prometheus/Grafana observability, database backups, production configuration validation and a full-stack smoke-test release gate.

### Platform administration

Tenant creation and API-key rotation require platform-administrator authentication.

### Tenant authentication

Server integrations can authenticate with tenant API keys.

### Browser/operator sessions

Short-lived JWT access tokens are supported for operator-facing flows.

### Refresh-token rotation

Refresh tokens include unique token identifiers and are consumed once through Redis-backed rotation.

### Rate limiting

Redis-backed request throttling is built into the API layer.

### Storage isolation

Identity documents use tenant-specific object paths.

Storage failures fail closed rather than leaving a fake successful queue state.

### Webhook controls

Webhook delivery includes:

- HTTPS enforcement
- redirect blocking
- loopback rejection
- private-network rejection
- link-local rejection
- HMAC signing support

### File-processing controls

The processing path includes configurable limits for:

- single-upload size
- batch size
- XML size
- ZIP expansion ratio
- PDF rendering complexity
- supported document types

---

## Failure philosophy

Identity infrastructure should fail closed.

```text
Unable to establish sufficient trust
               =
          Do not verify
```

Not:

```text
Data successfully extracted
               =
          Identity verified
```

Examples:

| Condition | Outcome |
|---|---|
| Invalid signature | Not verified |
| Unsigned credential | Not verified |
| Storage failure | Request rejected / failed |
| Queue dispatch failure | Failed |
| Unsupported trust path | Failed |
| Biometric provider disabled | No biometric claim |
| Duplicate tenant reference | Idempotent response |

---

## QR verification policy

Legacy QR/image-processing components exist in the repository, but they are **not treated as the authoritative production trust path by default**.

```env
ALLOW_LEGACY_CUSTOM_QR=false
```

The architecture intentionally distinguishes:

```text
QR decoding
    ≠
Authoritative credential verification
```

Production QR-based Aadhaar verification should be integrated through the applicable approved verification mechanism rather than silently promoting a custom decoder to a trusted authority.

---

## Batch verification

Default batch limit:

```env
MAX_BULK_FILES=100
```

Every item keeps its own:

- request UUID
- processing state
- verification outcome
- audit record

Bulk counters are recomputed from persisted request state so worker retries do not silently double-count completed items.

---

## API surface

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/token` | Create authenticated tenant session |
| POST | `/api/v1/auth/refresh` | Rotate refresh session |
| POST | `/api/v1/tenants` | Platform-admin tenant provisioning |
| POST | `/api/v1/tenants/{id}/regenerate-key` | Rotate tenant API key |
| POST | `/api/v1/verify` | Submit Aadhaar credential |
| GET | `/api/v1/verify/{id}/status` | Poll verification state |
| GET | `/api/v1/verify/{id}/result` | Retrieve final result |
| POST | `/api/v1/batch` | Submit multiple credentials |
| GET | `/api/v1/batch/{id}/status` | Batch progress |
| GET | `/api/v1/batch/{id}/results` | Batch results |
| POST | `/api/v1/biometric/authenticate` | Authorised authentication gateway |
| GET | `/api/v1/reports/summary` | Verification analytics |
| GET | `/api/v1/reports/export/csv` | Tenant-scoped CSV export |
| GET | `/health` | Service liveness |
| GET | `/health/ready` | Dependency readiness |

---

## Market position

The identity market already includes mature KYC platforms providing combinations of OCR, PAN, DigiLocker, CKYC, AML, KYB, face matching, liveness and fraud tooling.

This project is intentionally positioned differently.

### Category

**Identity Verification Infrastructure**

### Product

**Aadhaar Identity Verification & Trust Gateway**

### Long-term category

**Identity Trust Platform**

The goal is not to recreate every feature of a generic hosted KYC suite.

The differentiating architecture is the combination of:

- self-hostable deployment
- cryptographic credential trust before identity approval
- explicit separation of processing, verification and authentication
- privacy-oriented source retention
- multi-tenant verification infrastructure
- purpose-neutral core
- fail-closed trust decisions
- authorised biometric-provider boundary
- integration-first API design

The gateway can sit behind:

```text
CRM
PMS
HRMS
LOS
Mobile App
Web Portal
Kiosk
Visitor System
Custom Enterprise Application
```

without forcing those systems to become the identity-verification engine themselves.

---

## What makes this architecture distinct

### Self-hostable

The platform can run inside infrastructure controlled by the deploying organisation.

### Cryptographic trust before approval

Structured data extraction alone does not establish authenticity.

### Explicit trust levels

```text
PROCESSED
CREDENTIAL_VERIFIED
IDENTITY_AUTHENTICATED
```

are separate states.

### Privacy-oriented retention

Source Aadhaar credentials can be deleted after processing.

### Purpose-neutral core

The engine is not coupled to one industry or onboarding workflow.

### Multi-tenant

A single deployment can support multiple applications or organisations while preserving tenant-level request boundaries.

### No fake biometric trust

Local image comparison is not represented as equivalent to authorised Aadhaar biometric authentication.

### Integration-first

The product is designed as infrastructure that can be embedded into larger systems instead of replacing them.

---

## Current product status

The repository is best described as a:

> **Production-oriented Aadhaar identity verification engine and integration platform.**

### Implemented

```text
✓ FastAPI verification API
✓ Multi-tenant architecture
✓ Signed Offline e-KYC verification
✓ Consent evidence
✓ Explicit trust outcomes
✓ PostgreSQL persistence
✓ Redis / Celery processing
✓ Batch verification
✓ Idempotent request lifecycle
✓ Audit trail
✓ Source deletion policy
✓ Webhook security controls
✓ Protected tenant administration
✓ JWT session handling
✓ Rate limiting
✓ Operator frontend
✓ Docker deployment
✓ Alembic migrations
✓ GitHub CI
✓ Authorised biometric integration boundary
```

### Aadhaar ecosystem activation

The repository is engineered so external Aadhaar trust integrations are activation steps rather than architectural rewrites.

**Aadhaar App / OVSE:** production configuration now includes organisation name, registered domain, HTTPS callback URL, public signing certificate, optional application ID and integration pathway. After UIDAI registration, the approved callback/QR contract can be connected behind this boundary.

**Authorised Aadhaar authentication:** the provider adapter supports HTTPS, private CA trust, optional bearer credentials, mTLS client certificate/key, timeouts, redirect blocking and strict provider-result validation. Activation requires the authorised provider's endpoint, certificate/credential material and exact transaction contract.

No source-code change should be required for ordinary secret/domain rotation; provider-specific mapping is isolated to the integration adapter.

---

## Production status

| Component | Status |
|---|---|
| Backend installation | ✅ Passing |
| Python compilation | ✅ Passing |
| V2 security/regression tests | ✅ Passing |
| Next.js production build | ✅ Passing |
| Docker Compose validation | ✅ Passing |
| Offline ZIP/XML verification architecture | ✅ Implemented |
| Consent-bound verification flow | ✅ Implemented |
| Multi-tenant API | ✅ Implemented |
| Batch verification | ✅ Implemented |
| Source deletion after processing | ✅ Default enabled |
| Aadhaar Offline ZIP/XML trust path | ✅ Implemented |
| Aadhaar App / OVSE deployment contract | ✅ Production configuration boundary implemented |
| Authorised biometric provider adapter | ✅ HTTPS + mTLS-capable, fail-closed |
| Automatic TLS ingress | ✅ Caddy production profile |
| Production secret generation/validation | ✅ Implemented |
| Prometheus + Grafana observability | ✅ Implemented |
| PostgreSQL backup retention | ✅ Implemented |
| Full-stack production smoke test | ✅ CI release gate |
| UIDAI OVSE registration credentials | 🔐 Activated per deploying registered entity |
| AUA/Sub-AUA provider credentials | 🔐 Activated per authorised provider agreement |

---

## Commercial maturity roadmap

### Stage 1 — Identity engine

Current platform focus:

```text
Credential Verification
Consent
Trust Levels
Audit
Multi-Tenancy
API
Operator Interface
```

### Stage 2 — Enterprise production

Typical next controls:

```text
Secret Manager / KMS
Managed PostgreSQL
PITR Backups
Managed Redis
Object Lifecycle Policies
Central Monitoring
SIEM
WAF
Penetration Testing
Disaster Recovery
Security Certifications
```

### Stage 3 — Authorised identity authentication

```text
AUA / Sub-AUA Integration
Face RD
Fingerprint RD
Iris RD
Provider Failover
Transaction Reconciliation
```

### Stage 4 — Broader identity trust platform

Potential expansion:

```text
PAN
Passport
Driving Licence
Voter ID
DigiLocker
CKYC
KYB
Document Fraud Analysis
Face Comparison
Consent Orchestration
Identity Policy Engine
```

---

## Quick start

### 1. Clone

```bash
git clone https://github.com/Tashima-Tarsh/aadhaar-verification-engine.git
cd aadhaar-verification-engine
```

### 2. Generate production configuration

For an internet-facing production deployment:

```bash
python scripts/generate_production_env.py \
  --domain identity.example.com \
  --email security@example.com
```

For development only, `.env.example` remains available.

The production generator creates strong random secrets for:

```env
POSTGRES_PASSWORD=
REDIS_PASSWORD=

MINIO_ROOT_USER=
MINIO_ROOT_PASSWORD=

DATABASE_URL=
REDIS_URL=

STORAGE_ACCESS_KEY=
STORAGE_SECRET_KEY=

ENCRYPTION_KEY=
JWT_SECRET=
PLATFORM_ADMIN_KEY=

CORS_ORIGINS=
TRUSTED_HOSTS=
```

### 3. Start the hardened production stack

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Only the TLS reverse proxy is internet-facing. PostgreSQL, Redis, MinIO, API/worker internals and monitoring traffic remain on private Docker networks.

The API container applies:

```bash
alembic upgrade head
```

before application startup.

---

## Production release gate

Before promoting a release, run:

```bash
sh scripts/production_smoke_test.sh
```

The GitHub `production-readiness` workflow additionally enforces backend compilation, critical lint, Bandit security scanning, V2 regression tests, frontend production build, production Compose validation and the full-stack smoke test.

See [Production Readiness](docs/PRODUCTION_READINESS.md).

---

## Recommended secure defaults

Keep these defaults unless the corresponding trust path has been deliberately enabled and validated:

```env
DELETE_SOURCE_AFTER_PROCESSING=true
ALLOW_LEGACY_CUSTOM_QR=false
LIVENESS_ENABLED=false
BIOMETRIC_PROVIDER=disabled
```

Production secrets should come from a secret-management system rather than source control.

---

## Verification example

Submit an Offline e-KYC package:

```bash
curl -X POST http://localhost:8000/api/v1/verify \
  -H "X-API-Key: <tenant-api-key>" \
  -F "file=@offline-ekyc.zip" \
  -F "reference_id=IDENTITY-2026-000001" \
  -F "password=<share-code>" \
  -F "consent_obtained=true" \
  -F "consent_version=identity-verification-v1" \
  -F "purpose=CUSTOMER_ONBOARDING"
```

Initial response:

```json
{
  "request_id": "uuid",
  "reference_id": "IDENTITY-2026-000001",
  "status": "PENDING",
  "verification_outcome": null
}
```

A successful credential result may produce:

```json
{
  "status": "COMPLETED",
  "verification_outcome": "CREDENTIAL_VERIFIED",
  "credential_signature_valid": true,
  "masked_aadhaar": "XXXX XXXX 1234"
}
```

After a successful authorised authentication:

```json
{
  "verification_outcome": "IDENTITY_AUTHENTICATED",
  "biometric_mode": "FACE",
  "biometric_result": "SUCCESS"
}
```

---

## Repository structure

```text
src/
├── api/
│   └── v1/
│       ├── dependencies/
│       ├── routes/
│       │   ├── auth.py
│       │   ├── batch.py
│       │   ├── biometric.py
│       │   ├── health.py
│       │   ├── reports.py
│       │   └── verify.py
│       └── schemas/
├── config/
├── core/
├── db/
├── engines/
├── services/
├── utils/
└── workers/

frontend/
alembic/
docker/
tests/
docs/
```

---

## Documentation

Additional technical documentation is available under `docs/`.

Useful starting points include:

- [System Explanation](docs/SYSTEM_EXPLANATION.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [CRM Integration Guide](docs/CRM_INTEGRATION_GUIDE.md)
- [Project Structure](docs/PROJECT_STRUCTURE.md)
- [Testing Strategy](docs/TESTING_STRATEGY.md)
- [Audit Report](docs/AUDIT_REPORT.md)
- [Technical / Interface Design](docs/tdd_idd.md)

> Some historical documents may describe the pre-V2 architecture. The current `master` branch and this README should be treated as the primary reference for the V2 trust model.

---

## Product vision

The long-term objective is larger than “verify Aadhaar.”

It is to create an infrastructure layer that can answer:

- what identity evidence was presented
- whether that evidence was authentic
- what level of trust was established
- what consent supported the decision
- what data should be retained
- which system or authority produced the final trust signal

The architecture can eventually support identities such as:

```text
Citizen
Customer
Guest
Employee
Vendor
Contractor
Visitor
Subscriber
Borrower
Policyholder
Platform User
```

without changing the core trust model.

---

## Core principle

> **Extraction is not verification. Verification is not authentication. Every increase in identity trust must be supported by stronger evidence.**

---

## Project status

**Version:** 3.0  
**Category:** Identity Verification Infrastructure  
**Primary Credential:** Aadhaar  
**Deployment Model:** Self-hosted / private infrastructure with hardened TLS production profile  
**Primary Trust Path:** Cryptographically signed Offline e-KYC  
**Authentication Extension:** Authorised provider integration  
**Source Retention:** Delete-after-processing available by default  
**Architecture:** Multi-tenant / API-first / asynchronous  
**Primary Branch:** `master`

---

# Aadhaar Identity Verification & Trust Gateway

## Run on one computer without Docker

See [the single-user installation guide](docs/SINGLE_USER.md). The downloadable
package runs a built UI, SQLite, encrypted local storage, and a persistent worker
under one Python process. Start with `Start-Windows.cmd` or
`python scripts/start_local.py`; open `http://127.0.0.1:8000/login/` after startup.
The supported local verification path is signed Offline e-KYC ZIP/XML.

The distributed deployment described below is a separate installation option.

**Identity infrastructure built around cryptographic evidence, consent, privacy and explicit trust levels.**
