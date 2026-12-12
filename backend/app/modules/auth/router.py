import base64
import binascii
import logging
import re
from datetime import datetime, timedelta, timezone
import uuid

import jwt
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.modules.auth import schemas, security
from app.modules.auth.rate_limit import check_rate_limit
from app.models.auth import AuthSession, EmailVerificationToken, PasswordResetToken
from app.models.group import GroupMember
from app.models.user import Avatar, User, UserPreference

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
# Alias router so biometric/profile settings are also reachable at PATCH /user/preferences.
user_router = APIRouter(prefix="/user", tags=["user"])

ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7
# One generic response for every case, so the endpoint cannot be used to learn
# which email addresses exist or whether SMTP is configured.
GENERIC_RESET_MESSAGE = "If an account exists, a password reset email has been sent."
GENERIC_VERIFICATION_MESSAGE = "If an account exists, a verification email has been sent."
AVATAR_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_AVATAR_IMAGE_BYTES = 256 * 1024
_AVATAR_DATA_URL = re.compile(r"^data:(image/(?:png|jpeg|webp));base64,(.+)$", re.DOTALL)


def _decode_avatar_image(value: str) -> tuple[bytes, str]:
    match = _AVATAR_DATA_URL.match(value.strip())
    if not match:
        raise HTTPException(status_code=422, detail="Profile picture must be a PNG, JPEG, or WebP image")
    content_type, encoded = match.group(1), match.group(2)
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="Profile picture is not valid image data")
    if len(data) > MAX_AVATAR_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Profile picture is too large (max 256 KB after resize)")
    if not data:
        raise HTTPException(status_code=422, detail="Profile picture is empty")
    return data, content_type
# Signing key comes from the environment (Render generates one); the fallback
# in Settings is development-only.
JWT_SECRET_KEY = settings.JWT_SECRET_KEY
JWT_ALGORITHM = settings.JWT_ALGORITHM
# Auth cookies are HTTPS-only in production (Render serves HTTPS); local
# development runs over plain HTTP, where a Secure cookie is never sent.
COOKIE_SECURE = settings.is_production


def _create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def _decode_access_token(token: str) -> uuid.UUID:
    payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    return uuid.UUID(payload["sub"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str, refresh_token_expires_at: datetime) -> None:
    response.set_cookie(
        "access_token",
        access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        "refresh_token",
        refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=int((refresh_token_expires_at - datetime.now(timezone.utc)).total_seconds()),
        path="/",
    )


def _create_session(db: Session, user_id: uuid.UUID) -> tuple[AuthSession, str]:
    """Create one session and return the exact raw token used for its cookie."""
    refresh_token = security.generate_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    session = AuthSession(
        user_id=user_id,
        refresh_token_hash=security.hash_token(refresh_token),
        expires_at=expires_at,
        created_at=datetime.now(timezone.utc),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, refresh_token


def get_current_user(
    access_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not access_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    try:
        user_id = _decode_access_token(access_token)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")

    user = db.get(User, user_id)
    if user is None or not user.is_active or not user.email_verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


@router.post("/register")
def register(payload: schemas.RegisterRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    # Registration is disabled for this private instance
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Registration is currently closed; this is a private instance.",
    )


@router.post("/login")
def login(payload: schemas.LoginRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if user is None or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if not user.email_verified or not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Email not verified")

    access_token = _create_access_token(user.id)
    session, refresh_token = _create_session(db, user.id)
    _set_auth_cookies(response, access_token, refresh_token, session.expires_at)

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "username": user.username,
            "display_name": user.display_name,
            "email_verified": user.email_verified,
            "profile_setup_complete": user.profile_setup_complete,
        }
    }


@router.post("/logout")
def logout(response: Response, refresh_token: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> dict:
    if refresh_token:
        token_hash = security.hash_token(refresh_token)
        session = (
            db.execute(select(AuthSession).where(AuthSession.refresh_token_hash == token_hash))
            .scalars()
            .first()
        )
        if session is not None and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
        db.commit()

    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Logged out"}


@router.post("/refresh")
def refresh(response: Response, refresh_token: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> dict:
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token")

    now = datetime.now(timezone.utc)
    token_hash = security.hash_token(refresh_token)
    session = (
        db.execute(select(AuthSession).where(AuthSession.refresh_token_hash == token_hash))
        .scalars()
        .first()
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    if session.revoked_at is not None or session.expires_at < now:
        # A revoked token presented again is replay: kill the whole family.
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == session.user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    # Conditional update makes rotation single-winner under concurrency.
    claimed = db.execute(
        update(AuthSession)
        .where(AuthSession.id == session.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    if getattr(claimed, "rowcount", 0) != 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    new_session, new_refresh_token = _create_session(db, session.user_id)
    access_token = _create_access_token(session.user_id)
    _set_auth_cookies(response, access_token, new_refresh_token, new_session.expires_at)

    user = db.get(User, session.user_id)
    if user is None or not user.is_active or not user.email_verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "username": user.username,
            "display_name": user.display_name,
            "email_verified": user.email_verified,
            "profile_setup_complete": user.profile_setup_complete,
        }
    }


@router.post("/verify-email")
def verify_email(payload: schemas.VerifyEmailRequest, db: Session = Depends(get_db)) -> dict:
    token_hash = security.hash_token(payload.token)
    token = (
        db.execute(select(EmailVerificationToken).where(EmailVerificationToken.token_hash == token_hash))
        .scalars()
        .first()
    )
    if token is None or token.used_at is not None or token.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification token")

    user = db.get(User, token.user_id)
    user.email_verified = True
    token.used_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Email verified"}


@router.post("/resend-verification")
def resend_verification(
    payload: schemas.ResendVerificationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    check_rate_limit(f"verify:{request.client.host if request.client else 'unknown'}:{payload.email}")
    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if user is None or user.email_verified:
        return {"message": GENERIC_VERIFICATION_MESSAGE}

    raw_token = security.generate_token()
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=security.hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
    )
    db.commit()

    try:
        from app.services.email import send_verification_email
        email_sent = send_verification_email(payload.email, raw_token)
    except Exception as e:
        logger.error("Email service error during resend: %s", type(e).__name__)
        email_sent = False
    if not email_sent:
        logger.warning("Verification email not delivered (SMTP unavailable or failed)")
    return {"message": GENERIC_VERIFICATION_MESSAGE}


@router.post("/forgot-password")
def forgot_password(
    payload: schemas.ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    check_rate_limit(f"reset:{request.client.host if request.client else 'unknown'}:{payload.email}")
    user = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if user is None:
        return {"message": GENERIC_RESET_MESSAGE}

    raw_token = security.generate_token()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=security.hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    db.commit()

    try:
        from app.services.email import send_password_reset_email
        email_sent = send_password_reset_email(payload.email, raw_token)
    except Exception as e:
        logger.error("Email service error during password reset: %s", type(e).__name__)
        email_sent = False
    if not email_sent:
        logger.warning("Password reset email not delivered (SMTP unavailable or failed)")
    return {"message": GENERIC_RESET_MESSAGE}


@router.post("/reset-password")
def reset_password(payload: schemas.ResetPasswordRequest, db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    token_hash = security.hash_token(payload.token)
    token = (
        db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash))
        .scalars()
        .first()
    )
    if token is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    # Conditional update makes token consumption single-use under concurrency.
    consumed = db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.id == token.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .values(used_at=now)
    )
    if getattr(consumed, "rowcount", 0) != 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")

    user = db.get(User, token.user_id)
    user.password_hash = security.hash_password(payload.password)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == token.user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    return {"message": "Password reset successfully"}


@router.post("/onboarding")
def complete_onboarding(payload: schemas.OnboardingRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if user.profile_setup_complete:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Onboarding already complete")
    # Check if username is taken by another user
    existing = db.execute(
        select(User).where(User.username == payload.username, User.id != user.id)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already taken")

    # Update user profile
    user.username = payload.username
    user.password_hash = security.hash_password(payload.new_password)
    if payload.avatar_id:
        try:
            user.avatar_id = uuid.UUID(payload.avatar_id)
        except ValueError:
            pass
    user.profile_setup_complete = True
    user.updated_at = datetime.now(timezone.utc)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=user.updated_at)
    )

    # Update user preferences (timezone)
    prefs = db.execute(
        select(UserPreference).where(UserPreference.user_id == user.id)
    ).scalar_one_or_none()
    if prefs is None:
        prefs = UserPreference(
            id=uuid.uuid4(),
            user_id=user.id,
            interests={},
            timezone=payload.timezone,
            notification_preferences={},
        )
        db.add(prefs)
    else:
        prefs.timezone = payload.timezone
        prefs.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(user)

    return {
        "message": "Onboarding complete.",
        "user": {
            "id": str(user.id),
            "email": user.email,
            "username": user.username,
            "display_name": user.display_name,
            "email_verified": user.email_verified,
            "profile_setup_complete": user.profile_setup_complete,
        },
    }


@router.post("/change-password")
def change_password(
    payload: schemas.ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    response: Response = None,
) -> dict:
    """Authenticated password change: prove the old password, then revoke sessions."""
    if not security.verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Current password is incorrect")
    now = datetime.now(timezone.utc)
    user.password_hash = security.hash_password(payload.new_password)
    user.updated_at = now
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    if response is not None:
        response.delete_cookie("access_token", path="/")
        response.delete_cookie("refresh_token", path="/")
    return {"message": "Password changed. Please sign in again."}


@router.post("/logout-all")
def logout_all(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    sessions = (
        db.execute(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at == None))
        .scalars()
        .all()
    )
    for session in sessions:
        session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Logged out all sessions"}


def _get_prefs(db: Session, user_id) -> "UserPreference | None":
    return db.execute(select(UserPreference).where(UserPreference.user_id == user_id)).scalar_one_or_none()


def _compute_bmi(height_cm, weight_kg):
    if height_cm and weight_kg and height_cm > 0:
        return round(weight_kg / ((height_cm / 100) ** 2), 1)
    return None


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    prefs = _get_prefs(db, user.id)
    height_cm = prefs.height_cm if prefs else None
    weight_kg = prefs.weight_kg if prefs else None
    target_weight_kg = prefs.target_weight_kg if prefs else None
    timezone = prefs.timezone if prefs else "UTC"

    from app.modules.game.services.level_service import calculate_progress

    avatar = db.get(Avatar, user.avatar_id) if user.avatar_id else None
    progress = calculate_progress(user.lifetime_xp)

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "username": user.username,
            "display_name": user.display_name,
            "email_verified": user.email_verified,
            "profile_setup_complete": user.profile_setup_complete,
            "gender": user.gender,
            "avatar_id": str(user.avatar_id) if user.avatar_id else None,
            "avatar_url": avatar.asset_url if avatar else None,
            "avatar_name": avatar.name if avatar else None,
            "has_custom_avatar": user.avatar_image is not None,
            "height_cm": height_cm,
            "weight_kg": weight_kg,
            "target_weight_kg": target_weight_kg,
            "timezone": timezone,
            "bmi": _compute_bmi(height_cm, weight_kg),
            # Game engine state — lets the dashboard render the XP bar without a second call.
            "level": progress["level"],
            "lifetime_xp": user.lifetime_xp,
            "season_xp": user.season_xp,
            "current_level_xp": progress["current_level_xp"],
            "next_level_xp": progress["next_level_xp"],
            "progress_percentage": progress["progress_percentage"],
            # Canonical progression keys — identical maths to the dashboard bar.
            "current_level_min_xp": progress["current_level_min_xp"],
            "xp_in_level": progress["xp_in_level"],
            "level_xp_span": progress["level_xp_span"],
            "progress_percent": progress["progress_percent"],
            "current_streak": user.current_streak,
            "longest_streak": user.longest_streak,
        }
    }


def _apply_preferences(payload: dict, user: User, db: Session) -> dict:
    prefs = _get_prefs(db, user.id)
    if prefs is None:
        prefs = UserPreference(
            id=uuid.uuid4(),
            user_id=user.id,
            interests={},
            timezone="UTC",
            notification_preferences={},
        )
        db.add(prefs)

    if "timezone" in payload:
        prefs.timezone = payload["timezone"]
    if "height_cm" in payload:
        prefs.height_cm = payload["height_cm"]
    if "weight_kg" in payload:
        prefs.weight_kg = payload["weight_kg"]
    if "target_weight_kg" in payload:
        prefs.target_weight_kg = payload["target_weight_kg"]
    if "interests" in payload:
        prefs.interests = payload["interests"]
    prefs.updated_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "message": "Preferences updated.",
        "preferences": {
            "timezone": prefs.timezone,
            "height_cm": prefs.height_cm,
            "weight_kg": prefs.weight_kg,
            "target_weight_kg": prefs.target_weight_kg,
            "bmi": _compute_bmi(prefs.height_cm, prefs.weight_kg),
        },
    }


@router.patch("/preferences")
def update_preferences(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _apply_preferences(payload, user, db)


@user_router.patch("/preferences")
def update_user_preferences(payload: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Alias of PATCH /auth/preferences — saves height/weight/target and returns live BMI."""
    return _apply_preferences(payload, user, db)


def _update_profile(payload: schemas.ProfileUpdateRequest, user: User, db: Session) -> dict:
    if payload.username and payload.username != user.username:
        existing = db.execute(
            select(User).where(User.username == payload.username, User.id != user.id)
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already taken")
        user.username = payload.username
    if payload.display_name is not None:
        alias = payload.display_name.strip()
        user.display_name = alias[:40] or None
    if payload.avatar_id is not None:
        if not payload.avatar_id.strip():
            user.avatar_id = None
        else:
            try:
                avatar_uuid = uuid.UUID(payload.avatar_id)
            except ValueError:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown avatar")
            avatar = db.get(Avatar, avatar_uuid)
            if avatar is None or not avatar.is_active:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown avatar")
            user.avatar_id = avatar.id
    if payload.avatar_image_data_url is not None:
        if not payload.avatar_image_data_url.strip():
            user.avatar_image = None
            user.avatar_content_type = None
        else:
            image_bytes, content_type = _decode_avatar_image(payload.avatar_image_data_url)
            user.avatar_image = image_bytes
            user.avatar_content_type = content_type
    timezone_name = None
    if payload.timezone:
        prefs = _get_prefs(db, user.id)
        if prefs is None:
            prefs = UserPreference(
                id=uuid.uuid4(), user_id=user.id, interests={},
                timezone=payload.timezone, notification_preferences={},
            )
            db.add(prefs)
        else:
            prefs.timezone = payload.timezone
        prefs.updated_at = datetime.now(timezone.utc)
        timezone_name = payload.timezone
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    prefs_after = _get_prefs(db, user.id)
    avatar = db.get(Avatar, user.avatar_id) if user.avatar_id else None
    return {
        "message": "Profile updated.",
        "user": {
            "id": str(user.id),
            "username": user.username,
            "display_name": user.display_name,
            "timezone": timezone_name or (prefs_after.timezone if prefs_after else "UTC"),
            "avatar_id": str(user.avatar_id) if user.avatar_id else None,
            "avatar_url": avatar.asset_url if avatar else None,
            "avatar_name": avatar.name if avatar else None,
            "has_custom_avatar": user.avatar_image is not None,
        },
    }


@user_router.patch("/profile")
def update_profile(payload: schemas.ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Profile option: set display alias, username, and timezone."""
    return _update_profile(payload, user, db)


@router.patch("/profile")
def update_auth_profile(payload: schemas.ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _update_profile(payload, user, db)


@user_router.get("/avatars")
def list_profile_avatars(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list:
    from app.modules.auth.avatars import list_avatars

    return list_avatars(db)


@router.get("/avatars")
def list_auth_avatars(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list:
    from app.modules.auth.avatars import list_avatars

    return list_avatars(db)


@user_router.get("/avatar/{user_id}")
def get_user_avatar(user_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    """Serve a phone-uploaded profile picture to its owner or shared-group rivals."""
    try:
        target_id = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found")
    target = db.get(User, target_id)
    if target is None or not target.avatar_image:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found")
    if target.id != user.id:
        my_groups = set(db.execute(
            select(GroupMember.group_id).where(GroupMember.user_id == user.id)
        ).scalars().all())
        their_groups = set(db.execute(
            select(GroupMember.group_id).where(GroupMember.user_id == target.id)
        ).scalars().all())
        if not (my_groups & their_groups):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found")
    return Response(
        content=bytes(target.avatar_image),
        media_type=target.avatar_content_type or "image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )
