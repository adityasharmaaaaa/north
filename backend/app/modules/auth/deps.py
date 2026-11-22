"""FastAPI dependencies shared by every router: DB session and the authenticated user."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.modules.auth import service
from app.modules.users.service import User

DB = Annotated[AsyncSession, Depends(get_db)]


async def current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(get_settings().session_cookie_name)
    return await service.require_user(db, token)


CurrentUser = Annotated[User, Depends(current_user)]
