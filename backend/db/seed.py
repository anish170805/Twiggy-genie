"""Create the Twiggy schema and load the dataset. Run from backend/: python -m db.seed"""

import json
import sys
from pathlib import Path

from sqlalchemy import text

from .connection import DatabaseError, describe_error, get_engine

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "twiggy_genie_v1"
SCHEMA = Path(__file__).with_name("schema.sql")

RESTAURANT_FIELDS = (
    "id", "name", "city", "cuisine", "description", "lat", "lng",
    "rating", "open_hours", "is_open", "price_band",
)
DISH_FIELDS = (
    "id", "restaurant_id", "name", "veg_type", "jain_friendly",
    "spice_level", "allergens", "price", "prep_minutes", "rating",
)


def load(name: str, fields: tuple[str, ...]) -> list[dict]:
    """Read one JSON file. A missing field stops the seed (fail closed)."""
    rows = json.loads((DATA / name).read_text(encoding="utf-8"))
    for row in rows:
        missing = [f for f in fields if row.get(f) is None]
        if missing:
            raise ValueError(f"{name}: {row.get('id')} is missing {missing}")
        for flag in ("is_open", "jain_friendly"):
            if flag in fields and not isinstance(row[flag], bool):
                raise ValueError(f"{name}: {row['id']} {flag} is not true/false")
        if "allergens" in fields:
            if not isinstance(row["allergens"], list):
                raise ValueError(f"{name}: {row['id']} allergens is not a list")
            row["allergens"] = [a.strip().lower() for a in row["allergens"]]
    return [{f: row[f] for f in fields} for row in rows]


def upsert(table: str, fields: tuple[str, ...]):
    columns = ", ".join(fields)
    values = ", ".join(f":{f}" for f in fields)
    updates = ", ".join(f"{f} = EXCLUDED.{f}" for f in fields if f != "id")
    return text(
        f"INSERT INTO {table} ({columns}) VALUES ({values}) "
        f"ON CONFLICT (id) DO UPDATE SET {updates}"
    )


def main() -> None:
    restaurants = load("restaurants.json", RESTAURANT_FIELDS)
    dishes = load("dishes.json", DISH_FIELDS)

    with get_engine().begin() as conn:
        # Refuse to touch the old pHR database.
        if conn.execute(text("SELECT to_regclass('public.employees')")).scalar():
            raise DatabaseError("This is the old pHR database. Point DATABASE_URL at a new one.")

        conn.exec_driver_sql(
            SCHEMA.read_text(encoding="utf-8"),
            execution_options={"no_parameters": True},
        )
        conn.execute(upsert("restaurants", RESTAURANT_FIELDS), restaurants)
        conn.execute(upsert("dishes", DISH_FIELDS), dishes)

        counts = [
            conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("restaurants", "dishes")
        ]

    print(f"restaurants={counts[0]} dishes={counts[1]}")
    if counts != [120, 3000]:
        sys.exit("Unexpected counts: expected 120 restaurants and 3000 dishes.")


if __name__ == "__main__":
    try:
        main()
    except DatabaseError as exc:
        sys.exit(str(exc))
    except Exception as exc:  # no URLs or row contents in the message
        sys.exit(f"Seed failed: {describe_error(exc)}")
