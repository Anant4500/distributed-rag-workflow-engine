from fastapi import APIRouter

from app.schemas.auth import UserResponse, UserUpdate
from app.security.dependencies import CurrentUser, DbSession

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("/me")
def update_me(body: UserUpdate, user: CurrentUser, db: DbSession) -> UserResponse:
    """Change your name, which others in your organizations see."""
    user.name = body.name
    db.commit()
    return UserResponse.model_validate(user)
