import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.v1.dependencies.auth import get_current_tenant
from src.api.v1.schemas.verify import ReportSummarySchema
from src.core.database import get_db
from src.db.models import Tenant, VerificationRequest, VerificationResult

router = APIRouter()


@router.get("/reports/summary", response_model=ReportSummarySchema)
async def get_summary(
    days: int = Query(30, ge=1, le=365),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    row = (
        await db.execute(
            select(
                func.count(VerificationRequest.id).label("total"),
                func.sum(case((VerificationRequest.status == "COMPLETED", 1), else_=0)).label("completed"),
                func.sum(case((VerificationRequest.status == "FAILED", 1), else_=0)).label("failed"),
            ).where(
                VerificationRequest.tenant_id == tenant.id,
                VerificationRequest.created_at >= since,
            )
        )
    ).one()

    risk_rows = await db.execute(
        select(VerificationResult.risk_score, func.count(VerificationResult.id))
        .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
        .where(VerificationRequest.tenant_id == tenant.id, VerificationRequest.created_at >= since)
        .group_by(VerificationResult.risk_score)
    )
    avg_ms = await db.scalar(
        select(func.avg(VerificationResult.processing_time_ms))
        .join(VerificationRequest, VerificationResult.request_id == VerificationRequest.id)
        .where(VerificationRequest.tenant_id == tenant.id, VerificationRequest.created_at >= since)
    )
    return {
        "total_verifications": int(row.total or 0),
        "completed": int(row.completed or 0),
        "failed": int(row.failed or 0),
        "risk_breakdown": {key or "UNKNOWN": count for key, count in risk_rows},
        "avg_processing_time_ms": float(avg_ms or 0.0),
        "period_days": days,
    }


@router.get("/reports/export/csv")
async def export_csv(
    days: int = Query(30, ge=1, le=365),
    tenant: Tenant = Depends(get_current_tenant),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        await db.execute(
            select(VerificationRequest, VerificationResult)
            .outerjoin(VerificationResult, VerificationResult.request_id == VerificationRequest.id)
            .where(VerificationRequest.tenant_id == tenant.id, VerificationRequest.created_at >= since)
            .order_by(VerificationRequest.created_at.desc())
        )
    ).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "request_id", "reference_id", "booking_id", "status", "credential_status", "trust_level",
        "created_at", "completed_at", "full_name", "masked_uid", "dob", "gender",
        "signature_valid", "risk_score", "processing_time_ms", "error_code",
    ])
    for req, res in rows:
        writer.writerow([
            str(req.id), req.reference_id, req.booking_id or "", req.status, req.credential_status, req.trust_level,
            req.created_at.isoformat() if req.created_at else "",
            req.completed_at.isoformat() if req.completed_at else "",
            res.full_name if res else "", res.masked_uid if res else "", res.dob if res else "",
            res.gender if res else "", res.signature_valid if res else "", res.risk_score if res else "",
            res.processing_time_ms if res else "", res.error_code if res else "",
        ])
    filename = f"hotel_identity_verifications_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
