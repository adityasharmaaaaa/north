from fastapi import APIRouter, Request, Response, status

from app.core.config import get_settings
from app.modules.auth import service
from app.modules.auth.deps import DB, CurrentUser
from app.modules.auth.schemas import LoginIn, RegisterIn
from app.modules.users.schemas import UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


async def _start_session(db: DB, request: Request, response: Response, user_id: object) -> None:
    token, _ = await service.create_session(
        db,
        user_id,  # type: ignore[arg-type]
        user_agent=request.headers.get("user-agent"),
        ip=_client_ip(request),
    )
    _set_cookie(response, token)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, request: Request, response: Response, db: DB) -> UserOut:
    user = await service.register(db, data)
    await _start_session(db, request, response, user.id)
    return UserOut.model_validate(user)


@router.post("/login", response_model=UserOut)
async def login(data: LoginIn, request: Request, response: Response, db: DB) -> UserOut:
    user = await service.authenticate(db, data, _client_ip(request))
    await _start_session(db, request, response, user.id)
    return UserOut.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DB) -> Response:
    settings = get_settings()
    await service.revoke_session(db, request.cookies.get(settings.session_cookie_name))
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(settings.session_cookie_name, path="/")
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
