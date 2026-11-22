import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.modules.auth.deps import DB, CurrentUser
from app.modules.knowledge import service
from app.modules.knowledge.schemas import DocumentOut, DocumentPatch, SearchMode, SearchResults
from app.shared.indexing import SourceKind

router = APIRouter(tags=["knowledge"])


@router.get("/knowledge/search", response_model=SearchResults)
async def search(
    user: CurrentUser,
    db: DB,
    q: str = Query(..., min_length=1, max_length=300),
    mode: SearchMode = SearchMode.hybrid,
    kind: Annotated[list[SourceKind] | None, Query()] = None,
    limit: int = Query(10, ge=1, le=50),
) -> SearchResults:
    return await service.search(db, user.id, q, mode=mode, kinds=kind, limit=limit)


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    user: CurrentUser,
    db: DB,
    note_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    limit: int = Query(100, ge=1, le=300),
) -> list[DocumentOut]:
    return await service.list_documents(
        db, user.id, note_id=note_id, topic_id=topic_id, project_id=project_id, limit=limit
    )


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    user: CurrentUser,
    db: DB,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form(max_length=200)] = None,
    note_id: Annotated[uuid.UUID | None, Form()] = None,
    topic_id: Annotated[uuid.UUID | None, Form()] = None,
    project_id: Annotated[uuid.UUID | None, Form()] = None,
) -> DocumentOut:
    # Read one byte past the cap, so an oversized file is refused without reading it all.
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    doc = await service.upload_document(
        db,
        user,
        filename=file.filename or "upload",
        data=data,
        title=title,
        note_id=note_id,
        topic_id=topic_id,
        project_id=project_id,
    )
    return await service.document_out(db, user.id, doc.id)


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(document_id: uuid.UUID, user: CurrentUser, db: DB) -> DocumentOut:
    return await service.document_out(db, user.id, document_id)


@router.get("/documents/{document_id}/file", response_class=FileResponse)
async def document_file(document_id: uuid.UUID, user: CurrentUser, db: DB) -> FileResponse:
    doc = await service.document_file(db, user.id, document_id)
    return FileResponse(
        service.file_path(doc),
        media_type=doc.mime_type,
        filename=doc.filename,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=0"},
    )


@router.patch("/documents/{document_id}", response_model=DocumentOut)
async def update_document(
    document_id: uuid.UUID, patch: DocumentPatch, user: CurrentUser, db: DB
) -> DocumentOut:
    await service.update_document(db, user, document_id, patch)
    return await service.document_out(db, user.id, document_id)


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut)
async def reindex_document(document_id: uuid.UUID, user: CurrentUser, db: DB) -> DocumentOut:
    await service.reindex_document(db, user, document_id)
    return await service.document_out(db, user.id, document_id)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_document(db, user, document_id)
    return Response(status_code=204)
