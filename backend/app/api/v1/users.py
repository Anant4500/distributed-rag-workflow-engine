from fastapi import APIRouter

from app.schemas.auth import UserResponse
from app.security.dependencies import CurrentUser

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)
