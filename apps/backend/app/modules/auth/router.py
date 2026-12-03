from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import BotInstance, RiskAuditLog, Subscription, User
from app.core.security import (
    EnvelopeEncryptor,
    build_totp_uri,
    create_access_token,
    generate_totp_secret,
    hash_password,
    verify_password,
    verify_totp_code,
)
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=80)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    totp_code: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str
    display_name: str
    is_2fa_enabled: bool


class UserProfileResponse(BaseModel):
    id: str
    email: str
    display_name: str
    role: str
    is_2fa_enabled: bool
    global_kill_switch: bool
    telegram_chat_id: str | None
    risk_disclaimer_at: datetime | None


class Setup2FAResponse(BaseModel):
    secret: str
    provisioning_uri: str


class Verify2FARequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class KillSwitchRequest(BaseModel):
    enabled: bool
    reason: str = "Manual user kill switch toggle"


class UpdateSettingsRequest(BaseModel):
    telegram_chat_id: str | None = None
    timezone: str | None = None
    accept_risk_disclaimer: bool = False


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
        role="user",
    )
    db.add(user)
    await db.flush()

    # Every new user starts on the Freemium Explorer plan
    db.add(
        Subscription(
            user_id=user.id,
            plan_id="free",
            provider="manual",
            status="active",
        )
    )
    await db.commit()

    token = create_access_token(str(user.id), {"email": user.email, "role": user.role})
    return TokenResponse(
        access_token=token,
        user_id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        is_2fa_enabled=user.is_2fa_enabled,
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user.is_2fa_enabled:
        if not payload.totp_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="2FA TOTP code required",
            )
        encryptor = EnvelopeEncryptor()
        secret = encryptor.decrypt_text(user.totp_secret_enc or b"", context=f"totp:{user.id}")
        if not verify_totp_code(secret, payload.totp_code):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid 2FA TOTP code",
            )

    token = create_access_token(str(user.id), {"email": user.email, "role": user.role})
    return TokenResponse(
        access_token=token,
        user_id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        is_2fa_enabled=user.is_2fa_enabled,
    )


@router.get("/me", response_model=UserProfileResponse)
async def get_me(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        is_2fa_enabled=user.is_2fa_enabled,
        global_kill_switch=user.global_kill_switch,
        telegram_chat_id=user.telegram_chat_id,
        risk_disclaimer_at=user.risk_disclaimer_at,
    )


@router.post("/2fa/setup", response_model=Setup2FAResponse)
async def setup_2fa(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Setup2FAResponse:
    secret = generate_totp_secret()
    encryptor = EnvelopeEncryptor()
    user.totp_secret_enc = encryptor.encrypt_text(secret, context=f"totp:{user.id}")
    user.is_2fa_enabled = False
    await db.commit()
    return Setup2FAResponse(
        secret=secret,
        provisioning_uri=build_totp_uri(secret, user.email),
    )


@router.post("/2fa/verify")
async def verify_2fa(
    payload: Verify2FARequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    if not user.totp_secret_enc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Run /2fa/setup before verifying a TOTP code",
        )
    encryptor = EnvelopeEncryptor()
    secret = encryptor.decrypt_text(user.totp_secret_enc, context=f"totp:{user.id}")
    if not verify_totp_code(secret, payload.code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid 2FA verification code",
        )
    user.is_2fa_enabled = True
    await db.commit()
    return {"is_2fa_enabled": True}


@router.post("/kill-switch")
async def toggle_kill_switch(
    payload: KillSwitchRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    user.global_kill_switch = payload.enabled
    paused_count = 0
    if payload.enabled:
        res = await db.execute(
            update(BotInstance)
            .where(
                BotInstance.user_id == user.id,
                BotInstance.lifecycle_status.in_(["live_running", "paper_running"]),
            )
            .values(
                lifecycle_status="paused",
                pause_reason=f"Global Kill Switch: {payload.reason}",
            )
        )
        paused_count = res.rowcount or 0
        db.add(
            RiskAuditLog(
                user_id=user.id,
                event_type="circuit_breaker_tripped",
                severity="critical",
                summary=f"Global Kill Switch enabled ({paused_count} bots paused)",
                payload_json={"reason": payload.reason, "paused_bots": paused_count},
            )
        )
    await db.commit()
    return {
        "global_kill_switch": user.global_kill_switch,
        "paused_bots": paused_count,
    }


@router.patch("/settings", response_model=UserProfileResponse)
async def update_settings(
    payload: UpdateSettingsRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    if payload.telegram_chat_id is not None:
        user.telegram_chat_id = payload.telegram_chat_id.strip() or None
    if payload.timezone is not None:
        user.timezone = payload.timezone.strip()
    if payload.accept_risk_disclaimer and user.risk_disclaimer_at is None:
        user.risk_disclaimer_at = datetime.now(timezone.utc)
    await db.commit()
    return await get_me(user)
