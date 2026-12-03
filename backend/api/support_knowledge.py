"""Admin operations for feedback triage and reviewed support knowledge."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.knowledge import EditionID, EditionIDs
from backend.services import ingest, support_feedback, support_knowledge
from backend.services.ingest_leases import IngestBusyError, IngestLeaseLostError


def support_router(require_admin) -> APIRouter:
    router = APIRouter(prefix="/knowledge/support", dependencies=[Depends(require_admin)])
    admin = Depends(require_admin)

    @router.get("/feedback")
    def feedback(
        offset: Offset = 0, limit: Limit = 50, action: Literal["helpful", "unhelpful"] | None = None,
    ) -> dict:
        return support_feedback.list_feedback(offset, limit, action)

    @router.get("/drafts")
    def drafts(offset: Offset = 0, limit: Limit = 50) -> dict:
        return support_knowledge.list_drafts(offset, limit)

    @router.post("/drafts")
    def create(req: CreateDraft, operator: dict = admin) -> dict:
        return {"draft": _review(support_knowledge.create_draft, req.ticket_id, operator["id"])}

    @router.get("/drafts/{draft_id}")
    def get_draft(draft_id: DraftID) -> dict:
        return {"draft": _review(support_knowledge.get_draft, draft_id)}

    @router.put("/drafts/{draft_id}")
    def edit(draft_id: DraftID, req: EditDraft, operator: dict = admin) -> dict:
        return {"draft": _review(
            support_knowledge.edit_draft, draft_id, req.revision, operator["id"],
            title=req.title, content=req.content, source=req.source, edition_ids=req.edition_ids,
        )}

    @router.post("/drafts/{draft_id}/publish")
    def publish(draft_id: DraftID, req: Revision, operator: dict = admin) -> dict:
        return {"draft": _review(support_knowledge.publish, draft_id, req.revision, operator["id"])}

    @router.post("/drafts/{draft_id}/revise")
    def revise(draft_id: DraftID, req: Revision, operator: dict = admin) -> dict:
        return {"draft": _review(support_knowledge.start_revision, draft_id, req.revision, operator["id"])}

    @router.post("/drafts/{draft_id}/withdraw")
    def withdraw(draft_id: DraftID, req: Revision, operator: dict = admin) -> dict:
        return {"draft": _review(support_knowledge.withdraw, draft_id, req.revision, operator["id"])}

    @router.post("/drafts/{draft_id}/verify")
    def verify(draft_id: DraftID, req: VerifyDraft) -> dict:
        return _review(support_knowledge.verify, draft_id, req.query, req.revision, req.edition_id)

    return router


def _review(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except support_knowledge.ReviewError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except (IngestBusyError, IngestLeaseLostError) as exc:
        raise HTTPException(status_code=409, detail=str(exc), headers={"Retry-After": "1"}) from exc
    except ingest.EditionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


Offset = Annotated[int, Query(ge=0, le=2147483647)]
Limit = Annotated[int, Query(ge=1, le=100)]
DraftID = Annotated[str, Path(min_length=1, max_length=64)]


class ReviewInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class CreateDraft(ReviewInput):
    ticket_id: str = Field(min_length=1, max_length=64)


class Revision(ReviewInput):
    revision: int = Field(ge=1, le=2147483646, strict=True)


class EditDraft(Revision):
    title: str = Field(max_length=200)
    content: str = Field(max_length=10000)
    source: str = Field(max_length=255)
    edition_ids: EditionIDs | None = None


class VerifyDraft(ReviewInput):
    edition_id: EditionID | None = None
    query: str = Field(min_length=1, max_length=500)
    revision: int | None = Field(default=None, ge=1, le=2147483646, strict=True)
