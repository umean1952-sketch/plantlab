"""Research topic subscription endpoints for personalized digest ranking."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.db import get_db
from app.models import ResearchTopic
from app.schemas import ResearchTopicIn, ResearchTopicOut

router = APIRouter(prefix="/api/topics", tags=["topics"])


def _topic_out(topic: ResearchTopic) -> ResearchTopicOut:
    return ResearchTopicOut(
        id=topic.id,
        workspace_id=topic.workspace_id,
        name=topic.name,
        keywords=json.loads(topic.keywords_json or "[]"),
        species=json.loads(topic.species_json or "[]"),
        methods=json.loads(topic.methods_json or "[]"),
        gene_ids=json.loads(topic.gene_ids_json or "[]"),
        created_at=topic.created_at,
    )


@router.get("", response_model=list[ResearchTopicOut])
def list_topics(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ResearchTopicOut]:
    rows = db.scalars(
        select(ResearchTopic)
        .where(ResearchTopic.workspace_id == ctx.workspace.id)
        .order_by(ResearchTopic.created_at.desc())
    ).all()
    return [_topic_out(r) for r in rows]


@router.post("", response_model=ResearchTopicOut, status_code=status.HTTP_201_CREATED)
def create_topic(
    payload: ResearchTopicIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ResearchTopicOut:
    topic = ResearchTopic(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        keywords_json=json.dumps([x.strip() for x in payload.keywords if x.strip()]),
        species_json=json.dumps([x.strip().lower() for x in payload.species if x.strip()]),
        methods_json=json.dumps([x.strip() for x in payload.methods if x.strip()]),
        gene_ids_json=json.dumps([x.strip() for x in payload.gene_ids if x.strip()]),
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return _topic_out(topic)


@router.delete("/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(
    topic_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    topic = db.scalar(
        select(ResearchTopic).where(
            ResearchTopic.id == topic_id,
            ResearchTopic.workspace_id == ctx.workspace.id,
        )
    )
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")
    db.delete(topic)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
