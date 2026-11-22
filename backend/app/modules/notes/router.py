import uuid

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.notes import service
from app.modules.notes.schemas import (
    FolderIn,
    FolderOut,
    FolderPatch,
    NoteCreate,
    NoteDetail,
    NoteOut,
    NotePatch,
    NoteRef,
)
from app.shared.enums import NoteKind

router = APIRouter(tags=["notes"])


@router.get("/notes", response_model=list[NoteOut])
async def list_notes(
    user: CurrentUser,
    db: DB,
    q: str | None = Query(None, max_length=200, description="Full-text search"),
    kind: NoteKind | None = None,
    folder_id: uuid.UUID | None = None,
    tag_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    pinned: bool | None = None,
    archived: bool = False,
    limit: int = Query(100, ge=1, le=300),
) -> list[NoteOut]:
    return await service.list_notes(
        db,
        user,
        q=q,
        kind=kind,
        folder_id=folder_id,
        tag_id=tag_id,
        project_id=project_id,
        pinned=pinned,
        archived=archived,
        limit=limit,
    )


@router.get("/notes/titles", response_model=list[NoteRef])
async def note_titles(
    user: CurrentUser,
    db: DB,
    q: str = Query("", max_length=200),
    limit: int = Query(8, ge=1, le=20),
) -> list[NoteRef]:
    return await service.title_suggestions(db, user.id, q, limit)


@router.post("/notes", response_model=NoteDetail, status_code=201)
async def create_note(data: NoteCreate, user: CurrentUser, db: DB) -> NoteDetail:
    n = await service.create_note(db, user, data)
    return await service.note_detail(db, user, n.id)


@router.get("/notes/{note_id}", response_model=NoteDetail)
async def get_note(note_id: uuid.UUID, user: CurrentUser, db: DB) -> NoteDetail:
    return await service.note_detail(db, user, note_id)


@router.patch("/notes/{note_id}", response_model=NoteDetail)
async def update_note(
    note_id: uuid.UUID, patch: NotePatch, user: CurrentUser, db: DB
) -> NoteDetail:
    await service.update_note(db, user, note_id, patch)
    return await service.note_detail(db, user, note_id)


@router.delete("/notes/{note_id}", status_code=204)
async def delete_note(note_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_note(db, user, note_id)
    return Response(status_code=204)


@router.get("/note-folders", response_model=list[FolderOut])
async def list_folders(user: CurrentUser, db: DB) -> list[FolderOut]:
    return await service.list_folders(db, user.id)


@router.post("/note-folders", response_model=FolderOut, status_code=201)
async def create_folder(data: FolderIn, user: CurrentUser, db: DB) -> FolderOut:
    f = await service.create_folder(db, user, data)
    return await service.folder_out(db, user.id, f.id)


@router.patch("/note-folders/{folder_id}", response_model=FolderOut)
async def update_folder(
    folder_id: uuid.UUID, patch: FolderPatch, user: CurrentUser, db: DB
) -> FolderOut:
    await service.update_folder(db, user, folder_id, patch)
    return await service.folder_out(db, user.id, folder_id)


@router.delete("/note-folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_folder(db, user, folder_id)
    return Response(status_code=204)
