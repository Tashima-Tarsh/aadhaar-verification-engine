param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

function New-Secret {
    return ([guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N"))
}

Write-Host ""
Write-Host "Aadhaar Identity Verification - Local Launcher" -ForegroundColor Cyan
Write-Host "------------------------------------------------" -ForegroundColor Cyan

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is not installed or is not available in PATH. Install/start Docker Desktop first."
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is installed but the Docker engine is not running."
}

$postgresPassword = New-Secret
$redisPassword = New-Secret
$minioRootUser = "minio_" + ([guid]::NewGuid().ToString("N").Substring(0, 12))
$minioRootPassword = New-Secret
$encryptionKey = New-Secret
$jwtSecret = New-Secret
$platformAdminKey = New-Secret
$n8nPassword = New-Secret
$n8nEncryptionKey = New-Secret

$envPath = Join-Path (Get-Location) ".env"
if (Test-Path $envPath) {
    $backup = ".env.backup." + (Get-Date -Format "yyyyMMddHHmmss")
    Copy-Item $envPath $backup
    Write-Host "Existing .env backed up to $backup" -ForegroundColor Yellow
}

$envContent = @"
POSTGRES_USER=aadhaar_app
POSTGRES_PASSWORD=$postgresPassword
REDIS_PASSWORD=$redisPassword
MINIO_ROOT_USER=$minioRootUser
MINIO_ROOT_PASSWORD=$minioRootPassword
STORAGE_BUCKET=aadhaar-platform
API_BIND=127.0.0.1
FRONTEND_BIND=127.0.0.1
API_WORKERS=2
N8N_USER=admin
N8N_PASSWORD=$n8nPassword
N8N_ENCRYPTION_KEY=$n8nEncryptionKey

DATABASE_URL=postgresql+asyncpg://aadhaar_app:$postgresPassword@db:5432/aadhaar_platform
REDIS_URL=redis://:$redisPassword@redis:6379/0
CELERY_CONCURRENCY=4

STORAGE_ENDPOINT=http://minio:9000
STORAGE_ACCESS_KEY=$minioRootUser
STORAGE_SECRET_KEY=$minioRootPassword
STORAGE_BUCKET=aadhaar-platform

UIDAI_PUBLIC_KEY_PATH=certs/uidai_offline_publickey_2026.cer
UIDAI_OFFLINE_XML_CERT_PATH=certs/uidai_offline_publickey_2026.cer

ENCRYPTION_KEY=$encryptionKey
JWT_SECRET=$jwtSecret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=1
PLATFORM_ADMIN_KEY=$platformAdminKey

ENVIRONMENT=development
API_PREFIX=/api/v1
APP_VERSION=3.0.0
DOCS_ENABLED=true
RATE_LIMIT_PER_MINUTE=120
MAX_SINGLE_UPLOAD_MB=20
MAX_BULK_UPLOAD_MB=250
MAX_BULK_FILES=100
MAX_OFFLINE_XML_BYTES=5242880
MAX_ZIP_EXPANSION_RATIO=25
DELETE_SOURCE_AFTER_PROCESSING=true
WEBHOOK_RETRY_COUNT=3
CORS_ORIGINS=http://127.0.0.1:3000,http://localhost:3000
TRUSTED_HOSTS=127.0.0.1,localhost,api

ALLOW_LEGACY_CUSTOM_QR=false
LIVENESS_ENABLED=false

OVSE_ENABLED=false
OVSE_INTEGRATION_PATHWAY=cross-device

BIOMETRIC_PROVIDER=disabled
BIOMETRIC_PROVIDER_TIMEOUT_SECONDS=20

LOG_LEVEL=INFO
"@

Set-Content -Path $envPath -Value $envContent -Encoding UTF8

Write-Host ""
Write-Host "Building and starting local stack..." -ForegroundColor Cyan
docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
    throw "docker compose up failed. Run: docker compose logs --tail=200"
}

Write-Host ""
Write-Host "Waiting for API readiness..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health/ready" -Method Get -TimeoutSec 5
        if ($health.status -eq "ready") {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}

if (-not $ready) {
    Write-Host ""
    docker compose ps
    throw "API did not become ready. Run: docker compose logs --tail=200 api worker frontend"
}

$tenantName = "Local-Test-" + (Get-Date -Format "yyyyMMddHHmmss")
$tenantBody = @{ name = $tenantName } | ConvertTo-Json -Compress
$params = @{
    Uri = "http://127.0.0.1:8000/api/v1/tenants"
    Method = "Post"
    Headers = @{ "X-Admin-Key" = $platformAdminKey }
    ContentType = "application/json"
    Body = $tenantBody
}
$tenant = Invoke-RestMethod @params

Write-Host ""
Write-Host "LOCAL STACK IS READY" -ForegroundColor Green
Write-Host "--------------------" -ForegroundColor Green
Write-Host "Login URL:        http://127.0.0.1:3000/login"
Write-Host "Verification URL: http://127.0.0.1:3000/upload"
Write-Host "API Docs:         http://127.0.0.1:8000/api/docs"
Write-Host "API Readiness:    http://127.0.0.1:8000/health/ready"
Write-Host ""
Write-Host "Tenant name:      $($tenant.name)" -ForegroundColor Yellow
Write-Host "Tenant API key:   $($tenant.api_key)" -ForegroundColor Yellow
Write-Host ""
Write-Host "Use the tenant name + API key on the Login page." -ForegroundColor Cyan
Write-Host "Do not share your Aadhaar Offline e-KYC ZIP or Share Code." -ForegroundColor Cyan

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:3000/login"
}
