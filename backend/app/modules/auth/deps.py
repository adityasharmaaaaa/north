"""FastAPI dependencies shared by every router: DB session and the authenticated user."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.modules.auth import service
from app.modules.users.service import User

# scope="function": commit before the response is sent. With the default ("request") the
# commit ran after the response went out, so a client refetching on success could read the
# state from before its own write.
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]


async def current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(get_settings().session_cookie_name)
    return await service.require_user(db, token)


CurrentUser = Annotated[User, Depends(current_user)]
