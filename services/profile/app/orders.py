from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import DemoUser, Order, Preferable

USER_ID = 1
ORDER_STEP = 0.25
ORDER_CAP = 2.0


def _raise_weight(session: Session, type_: str, value: str) -> None:
    stmt = pg_insert(Preferable).values(
        user_id=USER_ID, type=type_, value=value, weight=min(ORDER_STEP, ORDER_CAP)
    )
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "type", "value"],
            set_={
                "weight": func.greatest(
                    Preferable.weight, func.least(Preferable.weight + ORDER_STEP, ORDER_CAP)
                )
            },
        )
    )


def record_order(session: Session, dish_id: int, restaurant_id: int, tags: list[str]) -> Order:
    """Add a mock order and raise tag/restaurant weights. Does not commit."""
    session.execute(pg_insert(DemoUser).values(id=USER_ID).on_conflict_do_nothing())
    order = Order(user_id=USER_ID, dish_id=dish_id, mock=True)
    session.add(order)
    session.flush()
    for tag in dict.fromkeys(tags):
        _raise_weight(session, "tag", tag)
    _raise_weight(session, "restaurant", str(restaurant_id))
    return order
