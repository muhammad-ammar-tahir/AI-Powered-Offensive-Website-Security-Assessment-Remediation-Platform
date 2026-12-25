"""Persist only validated advice after checking the current review again."""

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiRecommendation, Project, User, UserSession
from app.models.enums import UserRole
from app.schemas.ai_recommendation import Recommendation, validate_output
from app.services import ai_consent
from app.services.ai_providers import Adapter


async def analyze(
    db: AsyncSession,
    owner: UUID,
    session: UUID,
    project_id: UUID,
    finding_id: UUID,
    preview: ai_consent.Preview,
    adapter: Adapter,
) -> Recommendation:
    digest = hashlib.sha256(preview.content.encode()).hexdigest()
    identity = dict(
        owner_id=owner,
        project_id=project_id,
        finding_id=finding_id,
        revision=preview.revision,
        provider=preview.provider,
        model=preview.model,
        input_digest=digest,
        prompt_version=preview.template,
    )
    query = select(AiRecommendation).filter_by(**identity)
    previous = await db.scalar(query)
    if previous:
        return Recommendation.model_validate(previous)
    # No transaction or row lock held while waiting for an external response.
    await db.rollback()
    result = await adapter.generate(preview.content, instructions=preview.instructions)
    if result.status != "available":
        raise HTTPException(502, "Provider unavailable. Preview again.")
    try:
        guidance = validate_output(result.text)
    except ValueError:
        raise HTTPException(502, "No valid advisory returned") from None

    active = await db.scalar(
        select(User.id)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            User.id == owner,
            User.is_active.is_(True),
            User.role == UserRole.HEAD,
            UserSession.id == session,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
        .with_for_update(read=True)
    )
    if not active:
        raise HTTPException(403, "Access changed")
    project = await db.get(Project, project_id)
    if not project:
        raise HTTPException(409, "Project unavailable")
    finding, observation = await ai_consent.reviewed_source(db, project, finding_id)
    if (
        finding.status_revision != preview.revision
        or ai_consent.summary(finding, observation) != preview.content
    ):
        raise HTTPException(409, "Source changed. Preview again.")
    await db.execute(
        insert(AiRecommendation)
        .values(**identity, guidance=guidance.model_dump())
        .on_conflict_do_nothing(constraint="uq_ai_recommendation_input")
    )
    saved = Recommendation.model_validate((await db.scalars(query)).one())
    await db.commit()
    return saved


async def current(
    db: AsyncSession,
    user: User,
    project: Project,
    finding_id: UUID,
    recommendation_id: UUID | None = None,
    *,
    approve: bool = False,
) -> Recommendation | None:
    finding, _ = await ai_consent.reviewed_source(db, project, finding_id)
    query = select(AiRecommendation).where(
        AiRecommendation.project_id == project.id,
        AiRecommendation.finding_id == finding_id,
        AiRecommendation.revision == finding.status_revision,
    )
    if user.role != UserRole.HEAD:
        if recommendation_id:
            raise HTTPException(403, "Review requires a head")
        query = query.where(AiRecommendation.state == "approved").order_by(
            AiRecommendation.approved_at.desc()
        )
    else:
        query = query.where(AiRecommendation.owner_id == user.id)
    if recommendation_id:
        row = await db.scalar(
            query.where(AiRecommendation.id == recommendation_id).with_for_update()
        )
        if not row:
            raise HTTPException(404, "Suggestion unavailable")
        if approve and row.state == "rejected":
            raise HTTPException(409, "Rejected suggestion cannot be shared")
        if approve and row.state == "pending":
            row.state = "approved"
            row.approved_at = datetime.now(UTC)
        elif not approve and row.state != "rejected":
            row.state = "rejected"
            row.rejected_at = datetime.now(UTC)
        result = Recommendation.model_validate(row)
        await db.commit()
        return result
    row = await db.scalar(
        query.order_by(AiRecommendation.created_at.desc(), AiRecommendation.id.desc()).limit(1)
    )
    return Recommendation.model_validate(row) if row else None
