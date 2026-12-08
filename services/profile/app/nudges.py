from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Preferable

USER_ID = 1
NUDGE_FLOOR = -2.0
NUDGE_CAP = 2.0


def _clamp(value: float) -> float:
    return max(NUDGE_FLOOR, min(NUDGE_CAP, value))


def apply_nudges(session: Session, nudges: Sequence[tuple[str, float]]) -> None:
    """Add per-tag deltas to long-term weights, clamped to [floor, cap]. Flushes only."""
    totals: dict[str, float] = defaultdict(float)
    for tag, delta in nudges:
        totals[tag] += delta
    for tag, delta in totals.items():
        stmt = pg_insert(Preferable).values(
            user_id=USER_ID, type="tag", value=tag, weight=_clamp(delta)
        )
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_id", "type", "value"],
                set_={
                    "weight": func.greatest(
                        NUDGE_FLOOR, func.least(NUDGE_CAP, Preferable.weight + delta)
                    )
                },
            )
        )
    session.flush()
