from fastapi import APIRouter

from app.api.v1.auth import user_response
from app.schemas.auth import UserResponse, UserUpdate
from app.security.dependencies import CurrentUser, DbSession

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(user: CurrentUser) -> UserResponse:
    return user_response(user)


@router.patch("/me")
def update_me(body: UserUpdate, user: CurrentUser, db: DbSession) -> UserResponse:
    """Change your name, which others in your organizations see."""
    user.name = body.name
    db.commit()
    return user_response(user)
