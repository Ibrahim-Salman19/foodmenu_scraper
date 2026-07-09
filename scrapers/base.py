"""Shared plumbing for all scrapers: item schema, HTTP session, CSV output."""
from __future__ import annotations

import csv
import time

from datetime import datetime, timezone
from pathlib import Path

import requests

CITY = "Islamabad"
CURRENCY = "PKR"

from fake_useragent import UserAgent

ua = UserAgent(platforms="pc")
USER_AGENT = ua.random

# Column order used for every CSV and the final sheet.
FIELDNAMES = [
    "chain",
    "branch",
    "city",
    "category",
    "item_name",
    "description",
    "price_pkr",
    "original_price_pkr",
    "rating",
    "reviews_count",
    "source",
    "source_url",
    "scraped_at",
]


from pydantic import BaseModel, Field, field_validator
from typing import Optional

class MenuItem(BaseModel):
    chain: str
    category: str
    item_name: str
    price_pkr: Optional[float]
    description: str = ""
    original_price_pkr: Optional[float] = None
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    branch: str = ""
    city: str = CITY
    source: str = ""
    source_url: str = ""
    scraped_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: str) -> str:
        return " ".join((v or "").split())[:500]

    def to_row(self) -> dict:
        row = self.model_dump()
        return {k: row.get(k, "") for k in FIELDNAMES}


import httpx

def make_session() -> httpx.Client:
    return httpx.Client(
        http2=True,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
        },
        timeout=40.0
    )


from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=10),
    retry=retry_if_exception_type(Exception),
    reraise=True
)
def polite_get(session: httpx.Client, url: str, *, delay: float = 0.4,
               timeout: int = 40, **kwargs) -> httpx.Response:
    """GET with a courtesy delay and robust tenacity backoff."""
    time.sleep(delay)
    resp = session.get(url, timeout=timeout, **kwargs)
    if resp.status_code >= 500 or resp.status_code == 429:
        raise httpx.HTTPStatusError(f"HTTP {resp.status_code}", request=resp.request, response=resp)
    return resp


def clean_price(value) -> float | None:
    """Normalise 'PKR 1,000.00' / 1000 / '1000' to a float, else None."""
    if value in (None, "", 0, "0"):
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2) or None
    digits = "".join(ch for ch in str(value) if ch.isdigit() or ch == ".")
    try:
        return round(float(digits), 2) or None
    except ValueError:
        return None


def write_csv(path: Path, items: list[MenuItem]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_row())
