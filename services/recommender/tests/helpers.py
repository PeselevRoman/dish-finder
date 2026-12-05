"""Test helpers."""


def make_snapshot(
    dishes: list[dict], version: str = "v1", model: str | None = "test-model"
) -> dict:
    """Build a dict in the shape of Catalog's /snapshot.

    Each dish needs id, restaurant_id, embedding; other fields get defaults.
    """
    out = []
    for d in dishes:
        out.append(
            {
                "id": d["id"],
                "restaurant_id": d["restaurant_id"],
                "name": d.get("name", f"dish {d['id']}"),
                "description": d.get("description"),
                "price": d.get("price", 10.0),
                "restaurant_name": d.get("restaurant_name", f"restaurant {d['restaurant_id']}"),
                "tags": d.get("tags", {}),
                "embedding": list(d["embedding"]),
            }
        )
    dims = len(out[0]["embedding"]) if out else None
    return {
        "version": version,
        "embedding_model": model if out else None,
        "dimensions": dims,
        "dishes": out,
    }
