"""Nöbet hesapları: belirli bir anda kim nöbetçi, bir aralıktaki vardiyalar, boş kalan saatler.

Web arayüzü ve entegrasyon API'si (n8n, sesli agent) aynı fonksiyonları kullanır.
Vardiya aralığı yarı açıktır: [starts_at, ends_at). 09:00'da biten vardiyanın yerine 09:00'da
başlayan geçer; ikisi çakışmış sayılmaz.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from purpleline_api.models import Shift, ShiftLevel


def shifts_between(session: Session, team_id: int, start: datetime, end: datetime,
                   level: int | None = None) -> list[Shift]:
    """[start, end) aralığıyla kesişen vardiyalar, başlangıca göre sıralı."""
    q = (select(Shift).options(joinedload(Shift.user))
         .where(Shift.team_id == team_id, Shift.starts_at < end, Shift.ends_at > start))
    if level is not None:
        q = q.where(Shift.level == level)
    return list(session.scalars(q.order_by(Shift.starts_at, Shift.level)).all())


def on_call_at(session: Session, team_id: int, at: datetime) -> dict[int, Shift | None]:
    """{1: birincil vardiya ya da None, 2: yedek vardiya ya da None}"""
    active = session.scalars(
        select(Shift).options(joinedload(Shift.user))
        .where(Shift.team_id == team_id, Shift.starts_at <= at, Shift.ends_at > at)
    ).all()
    result: dict[int, Shift | None] = {ShiftLevel.PRIMARY: None, ShiftLevel.SECONDARY: None}
    for s in active:
        result[s.level] = s
    return result


def next_shifts(session: Session, team_id: int, after: datetime, limit: int = 3) -> list[Shift]:
    return list(session.scalars(
        select(Shift).options(joinedload(Shift.user))
        .where(Shift.team_id == team_id, Shift.starts_at > after)
        .order_by(Shift.starts_at, Shift.level).limit(limit)
    ).all())


@dataclass
class Gap:
    starts_at: datetime
    ends_at: datetime


def gaps(session: Session, team_id: int, start: datetime, end: datetime,
         level: int = ShiftLevel.PRIMARY) -> list[Gap]:
    """[start, end) içinde o seviyede nöbetçisi olmayan aralıklar."""
    out: list[Gap] = []
    cursor = start
    for s in shifts_between(session, team_id, start, end, level):
        if s.starts_at > cursor:
            out.append(Gap(cursor, min(s.starts_at, end)))
        cursor = max(cursor, s.ends_at)
        if cursor >= end:
            break
    if cursor < end:
        out.append(Gap(cursor, end))
    return out


def find_overlap(session: Session, team_id: int, level: int, start: datetime, end: datetime,
                 exclude_id: int | None = None) -> Shift | None:
    """Aynı seviyede bu aralıkla çakışan başka bir vardiya var mı?"""
    q = (select(Shift).options(joinedload(Shift.user))
         .where(Shift.team_id == team_id, Shift.level == level, Shift.starts_at < end, Shift.ends_at > start))
    if exclude_id is not None:
        q = q.where(Shift.id != exclude_id)
    return session.scalars(q.limit(1)).first()
