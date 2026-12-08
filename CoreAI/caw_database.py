"""会话级唤醒配置：库表 + 进程内快照。

H01 钩子的预算是 500ms，且每轮 AI 都会跑到，只允许读内存：命令写入后立即
刷新快照，消息触发器负责把库里已有的行读进快照。缓存是有界的，免得长期运行
后每个见过一面的群都留一条。
"""

from __future__ import annotations

import time
from typing import Optional
from collections import OrderedDict
from dataclasses import dataclass

from sqlmodel import Field, SQLModel, col, select
from sqlalchemy import UniqueConstraint
from sqlalchemy.ext.asyncio import AsyncSession

from gsuid_core.logger import logger
from gsuid_core.server import on_core_start
from gsuid_core.utils.database import base_models
from gsuid_core.utils.database.base_models import BaseIDModel, with_session, with_read_session

# 快照容量：只留最近活跃的会话，超出丢最旧的
SNAPSHOT_CAP = 4096


@dataclass(frozen=True, slots=True)
class SessionWake:
    """一个会话的唤醒配置快照。``wake_word`` 为空表示按默认唤醒词响应。"""

    session_id: str
    session_type: str = "group"
    target_id: str = ""
    wake_word: str = ""
    at_enabled: bool = True

    @property
    def customized(self) -> bool:
        return bool(self.wake_word)


_SNAPSHOTS: "OrderedDict[str, SessionWake]" = OrderedDict()


def cached_setting(session_id: str) -> Optional[SessionWake]:
    """内存快照；没加载过返回 None，调用方按框架默认行为处理。"""
    snapshot = _SNAPSHOTS.get(session_id)
    if snapshot is not None:
        _SNAPSHOTS.move_to_end(session_id)
    return snapshot


def remember(snapshot: SessionWake) -> None:
    """写入快照；重复调用覆盖旧值。"""
    _SNAPSHOTS[snapshot.session_id] = snapshot
    _SNAPSHOTS.move_to_end(snapshot.session_id)
    while len(_SNAPSHOTS) > SNAPSHOT_CAP:
        _SNAPSHOTS.popitem(last=False)


def default_snapshot(session_id: str, session_type: str, target_id: str) -> SessionWake:
    """每次会话的默认快照（未落库）：没有自定义唤醒词，@ 与引用都开着。"""
    return SessionWake(session_id=session_id, session_type=session_type, target_id=target_id)


class AIWakeSetting(BaseIDModel, table=True):
    """会话级唤醒词与 @/引用开关；一个会话一行。"""

    __table_args__ = (
        UniqueConstraint("session_id", name="ux_caw_session_id"),
        {"extend_existing": True},
    )

    session_id: str = Field(default="", max_length=255, title="会话ID", index=True)
    session_type: str = Field(default="group", max_length=16, title="会话类型")
    target_id: str = Field(default="", max_length=128, title="群号或用户号")
    wake_word: str = Field(default="", max_length=64, title="自定义唤醒词")
    at_enabled: bool = Field(default=True, title="允许@或引用触发AI")
    updated_at: float = Field(default_factory=time.time, title="更新时间")

    @classmethod
    @with_read_session
    async def select_one(cls, session: AsyncSession, session_id: str) -> Optional["AIWakeSetting"]:
        statement = select(cls).where(col(cls.session_id) == session_id)
        result = await session.execute(statement)
        return result.scalars().first()

    @classmethod
    @with_read_session
    async def select_all(cls, session: AsyncSession) -> list["AIWakeSetting"]:
        result = await session.execute(select(cls))
        return list(result.scalars().all())

    @classmethod
    @with_session
    async def save(cls, session: AsyncSession, snapshot: SessionWake) -> None:
        """按 session_id upsert 一行；只写有意义的列。"""
        statement = select(cls).where(col(cls.session_id) == snapshot.session_id)
        result = await session.execute(statement)
        row = result.scalars().first()
        if row is None:
            row = cls(
                session_id=snapshot.session_id,
                session_type=snapshot.session_type,
                target_id=snapshot.target_id,
                wake_word=snapshot.wake_word,
                at_enabled=snapshot.at_enabled,
                updated_at=time.time(),
            )
        else:
            row.session_type = snapshot.session_type
            row.target_id = snapshot.target_id
            row.wake_word = snapshot.wake_word
            row.at_enabled = snapshot.at_enabled
            row.updated_at = time.time()
        session.add(row)


def _snapshot_of(row: AIWakeSetting) -> SessionWake:
    return SessionWake(
        session_id=row.session_id,
        session_type=row.session_type,
        target_id=row.target_id,
        wake_word=row.wake_word,
        at_enabled=row.at_enabled,
    )


async def get_setting(session_id: str, session_type: str, target_id: str) -> SessionWake:
    """读缓存；没有就读库；库里也没有就返回默认快照（并缓存，避免每条消息查库）。"""
    snapshot = cached_setting(session_id)
    if snapshot is not None:
        return snapshot
    row = await AIWakeSetting.select_one(session_id)
    if row is None:
        snapshot = default_snapshot(session_id, session_type, target_id)
    else:
        snapshot = _snapshot_of(row)
    remember(snapshot)
    return snapshot


async def update_setting(
    session_id: str,
    session_type: str,
    target_id: str,
    *,
    wake_word: Optional[str] = None,
    at_enabled: Optional[bool] = None,
) -> SessionWake:
    """改一项，落库并刷新快照；未传的项保持原值。"""
    current = await get_setting(session_id, session_type, target_id)
    snapshot = SessionWake(
        session_id=session_id,
        session_type=session_type,
        target_id=target_id,
        wake_word=current.wake_word if wake_word is None else wake_word,
        at_enabled=current.at_enabled if at_enabled is None else at_enabled,
    )
    await AIWakeSetting.save(snapshot)
    remember(snapshot)
    return snapshot


@on_core_start(priority=5)
async def prepare_wake_tables() -> None:
    """热重载不会重跑框架的 create_all，这里补建缺失的表并预热快照。"""
    async with base_models.engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    rows = await AIWakeSetting.select_all()
    _SNAPSHOTS.clear()
    for row in rows:
        snapshot = _snapshot_of(row)
        remember(snapshot)
    logger.info(f"[CoreAIWake] 唤醒配置已载入 {len(rows)} 个会话")
