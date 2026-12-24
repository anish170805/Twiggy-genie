"""Supported cities and spoken-name normalization."""

CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}


def normalize_city(value: str) -> str:
    v = value.strip().lower()
    for city in CITIES:
        if city.lower() == v:
            return city
    if v in ALIASES:
        return ALIASES[v]
    raise ValueError("Unknown city.")
