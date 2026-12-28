import uuid
from base64 import b64decode
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    get_current_session_and_user,
    get_current_user,
    require_job_runtime,
    require_provider_runtime,
)
from app.api.v1.routers.ai import owned
from app.core.rate_limit import get_client_ip
from app.db.session import get_db
from app.models import Finding, ImportBatch, Project, RemediationTask, Report, User, UserSession
from app.models.enums import (
    Confidence,
    FindingStatus,
    ProjectStatus,
    ReportType,
    Severity,
    UserRole,
)
from app.schemas.ai_recommendation import Recommendation
from app.schemas.import_batch import (
    BatchDetail,
    BatchSummary,
    FindingDecision,
    FindingGroup,
    FindingHistoryEvent,
    ImportedFinding,
    ImportedFindingDetail,
    ImportedFindingPage,
    StoredObservation,
)
from app.schemas.projects import (
    PaginatedProjectsResponse,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
    ScanConfigResponse,
    ScanConfigUpdate,
    ScopeResponse,
    ScopeUpdate,
    ScopeValidationResponse,
)
from app.security import (
    get_owned_project,
    get_readable_project,
    get_writable_project,
)
from app.security.project_access import require_project_head
from app.services import (
    ai_consent,
    ai_recommendations,
    finding_history,
    import_batch,
    remediation,
    report_jobs,
    retest,
)
from app.services.audit import AuditService
from app.services.configuration_import import parse_lynis
from app.services.evidence import safe_preview
from app.services.inventory_import import parse_inventory
from app.services.nuclei_import import DocumentTooLarge, NucleiReader
from app.services.projects import ProjectService
from app.services.report_exports import MEDIA
from app.services.report_import import (
    MAX_BYTES,
    DependencyPreview,
    ImportPreview,
    InvalidReport,
    NucleiPreview,
)
from app.services.zap_import import parse_json_preview

router = APIRouter(prefix="/projects", tags=["projects"])


class ScopeValidateOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_private: bool = False
    expected_revision: int | None = Field(default=None, ge=1)


def get_project_service() -> ProjectService:
    """Provide ProjectService instance (overridable in tests)."""
    return ProjectService()


@router.get("", response_model=PaginatedProjectsResponse)
async def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    environment: str | None = Query(default=None),
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    search: str | None = Query(default=None),
) -> PaginatedProjectsResponse:
    accessible_user_id = None if current_user.role == UserRole.HEAD else current_user.id
    items, total = await service.list_projects(
        db,
        page=page,
        page_size=page_size,
        environment=environment,
        status_filter=status_filter,
        search=search,
        accessible_user_id=accessible_user_id,
    )
    return PaginatedProjectsResponse(
        items=[ProjectResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project = await service.create_project(
        db,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
) -> ProjectResponse:
    project, _ = project_and_user
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ProjectUpdate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project, current_user = project_and_user
    updated = await service.update_project(
        db,
        project_id=project.id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(updated)


@router.delete("/{project_id}", response_model=ProjectResponse)
async def archive_project(
    project_and_user: Annotated[tuple[Project, User], Depends(get_owned_project)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectResponse:
    project, current_user = project_and_user
    archived = await service.archive_project(
        db,
        project_id=project.id,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ProjectResponse.model_validate(archived)


@router.get("/{project_id}/scope", response_model=ScopeResponse)
async def get_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    project, _ = project_and_user
    scope = await service.get_scope(db, project.id)
    return ScopeResponse.model_validate(scope)


@router.put("/{project_id}/scope", response_model=ScopeResponse)
async def update_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ScopeUpdate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScopeResponse:
    project, current_user = project_and_user
    scope = await service.update_scope(
        db,
        project_id=project.id,
        payload=payload,
        actor=current_user,
        client_ip=get_client_ip(request),
    )
    return ScopeResponse.model_validate(scope)


@router.post(
    "/{project_id}/scope/validate",
    dependencies=[Depends(require_job_runtime)], response_model=ScopeValidationResponse,
)
async def validate_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeValidationResponse:
    project, current_user = project_and_user
    allow_private = options.allow_private if options is not None else False
    return await service.validate_scope(
        db,
        project_id=project.id,
        allow_private=allow_private,
        actor=current_user,
        client_ip=get_client_ip(request),
    )


@router.post(
    "/{project_id}/scope/approve",
    dependencies=[Depends(require_job_runtime)], response_model=ScopeResponse,
)
async def approve_project_scope(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    request: Request,
    head_user: Annotated[User, Depends(require_project_head)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    options: Annotated[ScopeValidateOptions | None, Body()] = None,
) -> ScopeResponse:
    project, _ = project_and_user
    allow_private = options.allow_private if options is not None else False
    scope = await service.approve_scope(
        db,
        project_id=project.id,
        allow_private=allow_private,
        actor=head_user,
        client_ip=get_client_ip(request),
        expected_revision=options.expected_revision if options else None,
    )
    return ScopeResponse.model_validate(scope)


@router.get("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def get_project_scan_config(
    project_and_user: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ScanConfigResponse:
    project, _ = project_and_user
    return await service.get_scan_config(db, project.id)


@router.put("/{project_id}/scan-config", response_model=ScanConfigResponse)
async def update_project_scan_config(
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    payload: ScanConfigUpdate,
    request: Request,
    head_user: Annotated[User, Depends(require_project_head)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    expected_updated_at: Annotated[AwareDatetime | None, Query()] = None,
) -> ScanConfigResponse:
    project, _ = project_and_user
    return await service.update_scan_config(
        db,
        project_id=project.id,
        payload=payload,
        expected_updated_at=expected_updated_at,
        actor=head_user,
        client_ip=get_client_ip(request),
    )


@router.post("/{project_id}/report-imports/preview")
async def preview_report_import(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
) -> DependencyPreview | NucleiPreview | ImportPreview:
    """Preview offline report bytes without creating a report, finding or job."""
    preview = await _validated_report(request, project_and_user)
    existing = await import_batch.existing_batch_id(db, preview)
    response.headers["X-Aegis-Import"] = "existing" if existing is not None else "new"
    return preview


async def _validated_report(
    request: Request, project_and_user: tuple[Project, User],
) -> DependencyPreview | NucleiPreview | ImportPreview:
    try:
        return safe_preview(await _parse_report(request, project_and_user))
    except InvalidReport as exc:
        raise HTTPException(422, str(exc)) from None


async def _parse_report(
    request: Request, project_and_user: tuple[Project, User],
) -> DependencyPreview | NucleiPreview | ImportPreview:
    project, user = project_and_user
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    supported = {
        "application/json", "application/xml", "application/x-ndjson",
        "application/jsonl", "text/plain",
    }
    if media_type not in supported or "content-encoding" in request.headers:
        raise HTTPException(415, "Expected uncompressed JSON, XML, JSON Lines or Lynis text")
    if request.query_params:
        raise HTTPException(422, "Import options are not supported")
    if media_type == "application/jsonl":
        try:
            reader = NucleiReader(project_id=project.id, actor_id=user.id, project_url=project.url)
            async for chunk in request.stream():
                reader.feed(chunk)
            return reader.finish()
        except DocumentTooLarge as exc:
            raise HTTPException(413, str(exc)) from None
        except InvalidReport as exc:
            raise HTTPException(422, str(exc)) from None
    # Stream even when Content-Length is absent or incorrect.
    document = bytearray()
    async for chunk in request.stream():
        if len(chunk) > MAX_BYTES - len(document):
            raise HTTPException(413, "Report exceeds the byte limit")
        document.extend(chunk)
    try:
        as_of = datetime.now(UTC).date()
        if media_type == "text/plain":
            return parse_lynis(
                bytes(document), project_id=project.id, actor_id=user.id, as_of=as_of,
            )
        if media_type == "application/json":
            return parse_json_preview(
                bytes(document), project_id=project.id, actor_id=user.id, project_url=project.url,
                as_of=as_of,
            )
        return parse_inventory(
            bytes(document),
            source="nmap_xml" if media_type == "application/xml" else "httpx_jsonl",
            project_id=project.id, actor_id=user.id, project_url=project.url,
        )
    except InvalidReport as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/{project_id}/report-imports")
async def import_report(
    request: Request,
    response: Response,
    project_and_user: Annotated[tuple[Project, User], Depends(get_writable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchDetail:
    preview = await _validated_report(request, project_and_user)
    batch, created = await import_batch.store_import(db, preview, project_and_user[1])
    response.headers["X-Aegis-Import"] = "created" if created else "replayed"
    return batch


@router.get("/{project_id}/report-imports")
async def list_imports(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[BatchSummary]:
    rows = await db.scalars(
        select(ImportBatch).where(ImportBatch.project_id == access[0].id)
        .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc()).offset(offset).limit(limit)
    )
    return [BatchSummary.model_validate(row) for row in rows]


@router.get("/{project_id}/report-imports/{batch_id}")
async def import_detail(
    batch_id: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchDetail:
    return await import_batch.get_batch(db, access[0].id, batch_id)


@router.get("/{project_id}/findings")
async def imported_findings(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    view: Literal["list", "page"] = "list",
    severity: Severity | None = None,
    review_status: Annotated[FindingStatus | None, Query(alias="status")] = None,
    confidence: Confidence | None = None,
    source: Annotated[str | None, Query(max_length=64)] = None,
    q: Annotated[str, Query(max_length=256)] = "",
) -> list[ImportedFinding] | ImportedFindingPage:
    if view == "page":
        return await import_batch.finding_page(
            db, access[0].id, offset, limit, severity=severity, status=review_status,
            confidence=confidence, source=source, q=q,
        )
    return await import_batch.list_findings(db, access[0].id, offset, limit)


@router.get("/{project_id}/findings/{finding_id}")
async def imported_finding_detail(
    finding_id: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ImportedFindingDetail:
    return await import_batch.get_finding(db, access[0].id, finding_id)


@router.get("/{project_id}/finding-groups")
async def imported_finding_groups(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[FindingGroup]:
    return await import_batch.finding_groups(db, access[0].id, offset, limit)


@router.get("/{project_id}/evidence/{evidence_ref}")
async def evidence_detail(
    evidence_ref: uuid.UUID,
    request: Request,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> StoredObservation:
    if request.query_params:
        raise HTTPException(422, "Evidence options are not supported")
    return await import_batch.read_evidence(db, access[0].id, evidence_ref)


@router.delete("/{project_id}/evidence/{evidence_ref}", status_code=204)
async def delete_evidence(
    evidence_ref: uuid.UUID,
    request: Request,
    access: Annotated[tuple[Project, User], Depends(get_owned_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    if request.query_params:
        raise HTTPException(422, "Evidence options are not supported")
    await import_batch.delete_evidence(db, access[0].id, evidence_ref, access[1])
    return Response(status_code=204)


@router.patch("/{project_id}/findings/{finding_id}/status")
async def review_imported_finding(
    finding_id: uuid.UUID,
    decision: FindingDecision,
    access: Annotated[tuple[Project, User], Depends(get_owned_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FindingHistoryEvent:
    return await finding_history.decide(db, access[0].id, finding_id, access[1], decision)


@router.get("/{project_id}/findings/{finding_id}/history")
async def imported_finding_history(
    finding_id: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[FindingHistoryEvent]:
    return await finding_history.history(db, access[0].id, finding_id, after, limit)


@router.post("/{project_id}/findings/{finding_id}/ai/preview")
async def preview_analysis(
    project_id: uuid.UUID,
    finding_id: uuid.UUID,
    user: Annotated[User, Depends(require_project_head)],
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    auth: Annotated[tuple[UserSession, User], Depends(get_current_session_and_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ai_consent.Preview:
    preview, _ = await ai_consent.prepare(
        db, user.id, auth[0].id, access[0], finding_id, await owned(db, user)
    )
    return preview


@router.post(
    "/{project_id}/findings/{finding_id}/ai/analyze",
    dependencies=[Depends(require_provider_runtime)],
)
async def analyze_import(
    finding_id: uuid.UUID,
    decision: ai_consent.Decision,
    user: Annotated[User, Depends(require_project_head)],
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    auth: Annotated[tuple[UserSession, User], Depends(get_current_session_and_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Recommendation:
    try:
        preview, adapter = await ai_consent.prepare(
            db, user.id, auth[0].id, access[0], finding_id, await owned(db, user, write=True),
            decision,
        )
    except HTTPException:
        await AuditService.event(
            db, user.id, "ai.consent.denied", finding_id, access[0].id, failed=True
        )
        await db.commit()
        raise
    # Persist the accepted decision before releasing locks or sending anything.
    await AuditService.event(db, user.id, "ai.consent.granted", finding_id, access[0].id)
    await db.commit()
    return await ai_recommendations.analyze(
        db, user.id, auth[0].id, access[0].id, finding_id, preview, adapter
    )


@router.get("/{project_id}/findings/{finding_id}/ai/recommendation")
async def latest_recommendation(
    finding_id: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Recommendation | None:
    return await ai_recommendations.current(db, access[1], access[0], finding_id)


@router.post("/{project_id}/findings/{finding_id}/ai/recommendation/{recommendation_id}/reject")
async def reject_recommendation(
    finding_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    user: Annotated[User, Depends(require_project_head)],
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Recommendation | None:
    return await ai_recommendations.current(db, user, access[0], finding_id, recommendation_id)


@router.post("/{project_id}/findings/{finding_id}/ai/recommendation/{recommendation_id}/approve")
async def approve_recommendation(
    finding_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    user: Annotated[User, Depends(require_project_head)],
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Recommendation | None:
    return await ai_recommendations.current(
        db, user, access[0], finding_id, recommendation_id, approve=True
    )


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: ReportType
    request_key: uuid.UUID


class ExportStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    request_key: uuid.UUID
    created_at: datetime
    updated_at: datetime
    type: ReportType
    status: str
    progress: int
    formats: list[str]
    expires_at: datetime


@router.get("/{project_id}/reports")
async def list_exports(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> list[ExportStatus]:
    rows = await db.scalars(
        select(Report)
        .where(
            Report.project_id == access[0].id,
            Report.request_key.is_not(None),
            Report.expires_at > datetime.now(UTC),
        )
        .order_by(Report.created_at.desc(), Report.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [ExportStatus.model_validate(row) for row in rows]


@router.get("/{project_id}/reports/summary")
async def report_summary(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, int | uuid.UUID]:
    project = access[0].id
    now = datetime.now(UTC)
    tasks = (
        select(func.count())
        .select_from(RemediationTask)
        .join(Finding, Finding.id == RemediationTask.finding_id)
        .where(Finding.project_id == project, RemediationTask.revision > 0)
    )
    metrics = await db.execute(
        select(
            select(func.count())
            .select_from(ImportBatch)
            .where(ImportBatch.project_id == project, ImportBatch.synthetic.is_(True))
            .scalar_subquery()
            .label("imports"),
            tasks.where(RemediationTask.status == "awaiting_review")
            .scalar_subquery()
            .label("review"),
            tasks.where(RemediationTask.status != "approved", RemediationTask.due_date < now.date())
            .scalar_subquery()
            .label("overdue"),
            select(func.count())
            .select_from(Report)
            .where(
                Report.project_id == project,
                Report.request_key.is_not(None),
                Report.expires_at > now,
                Report.status == "ready",
            )
            .scalar_subquery()
            .label("ready"),
        )
    )
    return {"project_id": project, **dict(metrics.mappings().one())}


@router.post("/{project_id}/reports", status_code=202)
async def request_export(
    body: ExportRequest,
    access: Annotated[tuple[Project, User], Depends(get_writable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ExportStatus:
    row = await report_jobs.enqueue(db, *access, body.request_key, body.type)
    return ExportStatus.model_validate(row)


async def _export(
    report_id: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Report:
    row = await db.scalar(
        select(Report).where(
            Report.id == report_id,
            Report.project_id == access[0].id,
            Report.request_key.is_not(None),
        )
    )
    if not row or not row.expires_at:
        raise HTTPException(404, "Export unavailable")
    if row.expires_at <= datetime.now(UTC):
        raise HTTPException(410, "Export expired")
    return row


@router.get("/{project_id}/reports/{report_id}")
async def export_status(row: Annotated[Report, Depends(_export)]) -> ExportStatus:
    return ExportStatus.model_validate(row)


@router.get("/{project_id}/reports/{report_id}/download")
async def download_export(
    row: Annotated[Report, Depends(_export)],
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: Literal["html", "pdf", "json", "sarif"],
) -> Response:
    if row.status != "ready":
        raise HTTPException(409, "Export is not ready")
    data = await db.scalar(
        select(Report.artifacts[format].astext).where(
            Report.id == row.id, Report.expires_at > datetime.now(UTC)
        )
    )
    if not data:
        raise HTTPException(410, "Export unavailable")
    content = b64decode(data, validate=True)
    await AuditService.event(db, actor.id, "report.download", row.id, row.project_id)
    await db.commit()
    return Response(
        content,
        media_type=MEDIA[format],
        headers={
            "Content-Disposition": f'attachment; filename="{row.id}.{format}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.get("/{project_id}/remediation-members")
async def remediation_members(
    access: Annotated[tuple[Project, User], Depends(get_owned_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[remediation.Member]:
    return await remediation.members(db, access[0].id)


@router.get("/{project_id}/remediation-tasks")
async def remediation_tasks(
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    finding_id: uuid.UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> list[remediation.TaskView]:
    return await remediation.listing(db, access[0].id, finding_id, offset, limit)


@router.post("/{project_id}/findings/{finding_id}/assign")
async def assign_finding(
    finding_id: uuid.UUID,
    body: remediation.Assignment,
    access: Annotated[tuple[Project, User], Depends(get_owned_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> remediation.TaskView:
    return await remediation.change(db, access[0].id, finding_id, access[1], body)


@router.patch("/{project_id}/findings/{finding_id}/remediation")
async def remediation_progress(
    finding_id: uuid.UUID,
    body: remediation.Progress,
    access: Annotated[tuple[Project, User], Depends(get_writable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> remediation.TaskView:
    return await remediation.change(db, access[0].id, finding_id, access[1], body)


@router.post("/{project_id}/findings/{finding_id}/remediation/review")
async def review_task(
    finding_id: uuid.UUID,
    body: remediation.Review,
    access: Annotated[tuple[Project, User], Depends(get_owned_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> remediation.TaskView:
    return await remediation.change(db, access[0].id, finding_id, access[1], body)


@router.get("/{project_id}/retest")
async def compare_imports(
    baseline: uuid.UUID,
    followup: uuid.UUID,
    access: Annotated[tuple[Project, User], Depends(get_readable_project)],
    db: Annotated[AsyncSession, Depends(get_db)],
    response: Response,
) -> retest.Comparison:
    response.headers["Cache-Control"] = "private, no-store"
    return await retest.compare_batches(db, access[0].id, baseline, followup)
