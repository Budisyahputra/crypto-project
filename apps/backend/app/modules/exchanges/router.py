from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import BotInstance, ExchangeConnection, RiskAuditLog, User
from app.core.security import EnvelopeEncryptor
from app.modules.auth.deps import get_current_user
from app.modules.billing.service import get_user_entitlements
from app.modules.exchanges.ccxt_client import (
    create_ccxt_exchange,
    verify_exchange_api_permissions,
)

router = APIRouter(prefix="/api/v1/exchanges", tags=["exchanges"])


class CreateExchangeConnectionRequest(BaseModel):
    exchange_id: Literal["binance", "bybit", "okx"]
    label: str = Field(min_length=2, max_length=60)
    mode: Literal["read_only", "trade_only", "testnet"] = "trade_only"
    api_key: str = Field(min_length=8, max_length=256)
    api_secret: str = Field(min_length=8, max_length=256)
    passphrase: str | None = Field(default=None, max_length=128)


class ExchangeConnectionResponse(BaseModel):
    id: str
    exchange_id: str
    label: str
    mode: str
    api_key_last4: str
    withdraw_disabled_verified: bool
    ip_whitelist_verified: bool
    status: str
    last_verified_at: datetime | None
    created_at: datetime


@router.get("", response_model=list[ExchangeConnectionResponse])
async def list_exchange_connections(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExchangeConnectionResponse]:
    result = await db.execute(
        select(ExchangeConnection)
        .where(ExchangeConnection.user_id == user.id)
        .order_by(ExchangeConnection.created_at.desc())
    )
    conns = result.scalars().all()
    return [
        ExchangeConnectionResponse(
            id=str(c.id),
            exchange_id=c.exchange_id,
            label=c.label,
            mode=c.mode,
            api_key_last4=c.api_key_last4,
            withdraw_disabled_verified=c.withdraw_disabled_verified,
            ip_whitelist_verified=c.ip_whitelist_verified,
            status=c.status,
            last_verified_at=c.last_verified_at,
            created_at=c.created_at,
        )
        for c in conns
    ]


@router.post("", response_model=ExchangeConnectionResponse, status_code=status.HTTP_201_CREATED)
async def create_exchange_connection(
    payload: CreateExchangeConnectionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExchangeConnectionResponse:
    if payload.exchange_id == "okx" and not payload.passphrase:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OKX API connections require a passphrase",
        )

    ent = await get_user_entitlements(db, user.id)
    if ent.enforced and ent.active_exchanges >= ent.max_exchanges:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Plan limit reached ({ent.max_exchanges} connected exchanges max)",
        )

    # Live permission verification against Binance / Bybit / OKX
    report = await verify_exchange_api_permissions(
        exchange_id=payload.exchange_id,
        api_key=payload.api_key.strip(),
        api_secret=payload.api_secret.strip(),
        passphrase=payload.passphrase.strip() if payload.passphrase else None,
        testnet=(payload.mode == "testnet"),
    )

    if not report.valid:
        db.add(
            RiskAuditLog(
                user_id=user.id,
                event_type="api_key_rejected",
                severity="warn",
                summary=f"Rejected {payload.exchange_id} API key: {report.message}",
                payload_json={"exchange_id": payload.exchange_id, "label": payload.label},
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=report.message,
        )

    # STRICT NON-CUSTODIAL RULE: Reject any Trade-Only key with Withdraw enabled
    if payload.mode == "trade_only" and not report.withdraw_disabled:
        db.add(
            RiskAuditLog(
                user_id=user.id,
                event_type="api_key_rejected",
                severity="critical",
                summary=f"Blocked unsafe {payload.exchange_id} key with Withdraw enabled",
                payload_json={"exchange_id": payload.exchange_id, "label": payload.label},
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "SECURITY BLOCK: API keys with Withdrawal permissions are strictly "
                "forbidden. Disable Withdrawals in your exchange API settings and retry."
            ),
        )

    if payload.mode == "trade_only" and not report.can_spot_trade:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="API key does not have Spot Trading enabled for trade_only mode",
        )

    encryptor = EnvelopeEncryptor()
    encrypted = encryptor.encrypt_exchange_credentials(
        user_id=str(user.id),
        exchange_id=payload.exchange_id,
        api_key=payload.api_key.strip(),
        api_secret=payload.api_secret.strip(),
        passphrase=payload.passphrase.strip() if payload.passphrase else None,
    )

    conn = ExchangeConnection(
        user_id=user.id,
        exchange_id=payload.exchange_id,
        label=payload.label.strip(),
        mode=payload.mode,
        api_key_enc=encrypted.api_key_enc,
        api_secret_enc=encrypted.api_secret_enc,
        passphrase_enc=encrypted.passphrase_enc,
        data_key_enc=encrypted.data_key_enc,
        key_version=encrypted.key_version,
        api_key_last4=encrypted.api_key_last4,
        withdraw_disabled_verified=report.withdraw_disabled,
        ip_whitelist_verified=report.ip_restricted,
        last_verified_at=datetime.now(timezone.utc),
        status="active",
    )
    db.add(conn)
    db.add(
        RiskAuditLog(
            user_id=user.id,
            event_type="api_key_verified",
            severity="info",
            summary=f"Connected {payload.exchange_id} ({payload.mode}, withdraw_disabled={report.withdraw_disabled})",
            payload_json={
                "exchange_id": payload.exchange_id,
                "label": payload.label,
                "ip_restricted": report.ip_restricted,
            },
        )
    )
    await db.commit()
    await db.refresh(conn)

    return ExchangeConnectionResponse(
        id=str(conn.id),
        exchange_id=conn.exchange_id,
        label=conn.label,
        mode=conn.mode,
        api_key_last4=conn.api_key_last4,
        withdraw_disabled_verified=conn.withdraw_disabled_verified,
        ip_whitelist_verified=conn.ip_whitelist_verified,
        status=conn.status,
        last_verified_at=conn.last_verified_at,
        created_at=conn.created_at,
    )


@router.get("/{connection_id}/balances")
async def fetch_connection_balances(
    connection_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    result = await db.execute(
        select(ExchangeConnection).where(
            ExchangeConnection.id == connection_id,
            ExchangeConnection.user_id == user.id,
        )
    )
    conn = result.scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="Exchange connection not found")

    encryptor = EnvelopeEncryptor()
    creds = encryptor.decrypt_exchange_credentials(
        user_id=str(user.id),
        exchange_id=conn.exchange_id,
        api_key_enc=conn.api_key_enc,
        api_secret_enc=conn.api_secret_enc,
        data_key_enc=conn.data_key_enc,
        passphrase_enc=conn.passphrase_enc,
    )
    client = create_ccxt_exchange(
        conn.exchange_id,
        api_key=creds.api_key,
        api_secret=creds.api_secret,
        passphrase=creds.passphrase,
        testnet=(conn.mode == "testnet"),
    )
    try:
        raw = await client.fetch_balance()
        totals = raw.get("total", {}) or {}
        frees = raw.get("free", {}) or {}
        useds = raw.get("used", {}) or {}
        assets = [
            {
                "asset": asset,
                "free": float(frees.get(asset, 0) or 0),
                "locked": float(useds.get(asset, 0) or 0),
                "total": float(total),
            }
            for asset, total in totals.items()
            if total and float(total) > 0
        ]
        assets.sort(key=lambda x: x["total"], reverse=True)
        return {
            "connection_id": str(conn.id),
            "exchange_id": conn.exchange_id,
            "assets": assets,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch spot balances: {exc}",
        ) from exc
    finally:
        await client.close()


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exchange_connection(
    connection_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    active_bots = (
        await db.execute(
            select(func.count(BotInstance.id)).where(
                BotInstance.exchange_connection_id == connection_id,
                BotInstance.user_id == user.id,
                BotInstance.lifecycle_status == "live_running",
            )
        )
    ).scalar_one()
    if active_bots > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pause all running live bots on this connection before deleting it",
        )

    result = await db.execute(
        select(ExchangeConnection).where(
            ExchangeConnection.id == connection_id,
            ExchangeConnection.user_id == user.id,
        )
    )
    conn = result.scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="Exchange connection not found")

    await db.delete(conn)
    await db.commit()
