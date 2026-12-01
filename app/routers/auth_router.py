"""Authentication and role verification endpoints for the unified healthcare portal."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_user, verify_secret
from app.config import TOKEN_TTL_SECONDS
from app.database import get_db
from app.models import User
from app.schemas import LoginRequest, LoginResponse, UserProfile

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_user_profile(user: User) -> UserProfile:
    return UserProfile(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        facility_name=user.facility_name,
    )


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    """Authenticate a diagnostic staff member or doctor and issue a role-scoped bearer token."""
    username = payload.username.strip().lower()
    user = db.query(User).filter(User.username == username, User.is_active.is_(True)).first()

    if not user or not verify_secret(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if payload.expected_role and user.role != payload.expected_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"This account belongs to the '{user.role}' role. "
                f"Please sign in using the {user.role.title()} login tab."
            ),
        )

    token = create_access_token(user)
    return LoginResponse(
        access_token=token,
        expires_in=TOKEN_TTL_SECONDS,
        user=_to_user_profile(user),
    )


@router.get("/me", response_model=UserProfile)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfile:
    """Return the authenticated staff user's profile."""
    return _to_user_profile(current_user)
