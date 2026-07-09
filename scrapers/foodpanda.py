"""Foodpanda (pk.fd-api.com) client.

Foodpanda lists nearly every large chain in Islamabad and its vendor API
returns the full menu (categories, items, descriptions, prices, discounts)
plus the vendor's aggregate rating and review count. The API only requires
well-formed "perseus" telemetry headers.

Two ways to identify a chain's Islamabad branch:
  * a known 4-char vendor code (harvested from the Islamabad city page), or
  * a chain page (foodpanda.pk/chain/...) from which candidate branch codes
    are harvested and then verified via the vendor API (chain code + city).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

from .base import MenuItem, clean_price, make_session, polite_get

FD_BASE = "https://pk.fd-api.com/api/v5"
VENDOR_LINK_RE = re.compile(
    r"restaurant(?:\\u002F|\\/|/)([a-z0-9]{4})(?:\\u002F|\\/|/)([a-z0-9\-]+)"
)


def _perseus_headers() -> dict:
    ts = str(int(time.time() * 1000))
    return {
        "x-disco-client-id": "web",
        "x-pd-language-id": "1",
        "perseus-client-id": f"{ts}.729299038291640486.o9hmupri3j",
        "perseus-session-id": f"{ts}.182937232837465912.abcdef1234",
        "Origin": "https://www.foodpanda.pk",
        "Referer": "https://www.foodpanda.pk/",
        "Accept": "application/json, text/plain, */*",
    }


def fetch_vendor(session: httpx.Client, code: str) -> dict:
    url = (f"{FD_BASE}/vendors/{code}?include=menus&language_id=1"
           f"&opening_type=delivery&basket_currency=PKR")
    resp = polite_get(session, url, headers=_perseus_headers())
    resp.raise_for_status()
    return resp.json()["data"]


def harvest_codes(session: httpx.Client, page_url: str) -> dict[str, str]:
    """Return {vendor_code: slug} for every restaurant link on a foodpanda page."""
    resp = polite_get(session, page_url)
    found: dict[str, str] = {}
    for code, slug in VENDOR_LINK_RE.findall(resp.text):
        found.setdefault(code, slug)
    return found


def _is_islamabad(vendor: dict) -> bool:
    blob = " ".join(
        str(vendor.get(k, "")) for k in ("address", "address_line2", "city")
    ).lower()
    return "islamabad" in blob


def resolve_islamabad_branch(
    session: httpx.Client,
    chain_page_url: str,
    slug_keyword: str,
    expected_chain_code: str | None = None,
    max_lookups: int = 12,
) -> dict | None:
    """Find an Islamabad branch of a chain and return its vendor payload.

    Chain pages also embed "similar restaurant" links, so candidates are
    filtered by slug keyword first, then verified against the vendor API
    (chain code when known, and an Islamabad address). The branch with the
    most reviews wins.
    """
    candidates = harvest_codes(session, chain_page_url)
    keyed = {c: s for c, s in candidates.items() if slug_keyword in s}
    ordered = list(keyed) + [c for c in candidates if c not in keyed]

    best: dict | None = None
    checked = 0
    for code in ordered:
        if checked >= max_lookups:
            break
        checked += 1
        try:
            vendor = fetch_vendor(session, code)
        except Exception:  # noqa: BLE001 - skip dead/hidden vendors
            continue
        chain_code = (vendor.get("chain") or {}).get("code")
        if expected_chain_code and chain_code != expected_chain_code:
            continue
        if not expected_chain_code and slug_keyword not in json.dumps(
                vendor.get("name", "")).lower():
            continue
        if not _is_islamabad(vendor):
            continue
        if best is None or (vendor.get("review_number") or 0) > (
                best.get("review_number") or 0):
            best = vendor
        if best is not None and checked >= 6:
            break
    return best


def vendor_to_items(vendor: dict, chain_name: str, raw_dir: Path | None = None) -> list[MenuItem]:
    """Flatten a foodpanda vendor payload into MenuItem rows."""
    if raw_dir is not None:
        raw_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^a-z0-9_-]+", "_", chain_name.lower())
        (raw_dir / f"foodpanda_{safe}.json").write_text(
            json.dumps(vendor, ensure_ascii=False, indent=1), encoding="utf-8")

    code = vendor.get("code", "")
    slug = re.sub(r"[^a-z0-9\-]+", "-", (vendor.get("name") or "").lower()).strip("-")
    page_url = f"https://www.foodpanda.pk/restaurant/{code}/{slug}" if code else ""
    # foodpanda reports 0 rating / 0 reviews for unrated branches; treat as N/A.
    rating = vendor.get("rating") or None
    reviews = vendor.get("review_number") or None
    branch = vendor.get("name", "")

    items: list[MenuItem] = []
    for menu in vendor.get("menus", []):
        for cat in menu.get("menu_categories", []):
            cat_name = (cat.get("name") or "").strip()
            for prod in cat.get("products", []):
                name = (prod.get("name") or "").strip()
                if not name:
                    continue
                variations = prod.get("product_variations") or [{}]
                multi = len(variations) > 1
                for var in variations:
                    var_name = (var.get("name") or "").strip()
                    label = f"{name} ({var_name})" if multi and var_name else name
                    
                    price = clean_price(var.get("price"))
                    orig_price = clean_price(var.get("price_before_discount"))
                    if chain_name == "McDonald's":
                        if price is not None:
                            price = round(price * 1.15)
                        if orig_price is not None:
                            orig_price = round(orig_price * 1.15)

                    items.append(MenuItem(
                        chain=chain_name,
                        branch=branch,
                        category=cat_name,
                        item_name=label,
                        description=prod.get("description") or "",
                        price_pkr=price,
                        original_price_pkr=orig_price,
                        rating=rating,
                        reviews_count=reviews,
                        source="Foodpanda vendor API",
                        source_url=page_url,
                    ))
    return items


def scrape_chain(
    chain_name: str,
    *,
    vendor_codes: str | list[str] | None = None,
    chain_page_url: str | None = None,
    slug_keyword: str | None = None,
    expected_chain_code: str | None = None,
    raw_dir: Path | None = None,
    session: httpx.Client | None = None,
) -> list[MenuItem]:
    """Scrape one chain's Islamabad menu from foodpanda.

    ``vendor_codes`` may list several branch codes (mined from foodpanda's
    restaurant sitemap); branches can individually reject with HTTP 400 when
    they are offline / out of delivery hours, so each candidate is tried
    until one returns a menu.
    """
    session = session or make_session()
    if isinstance(vendor_codes, str):
        vendor_codes = [vendor_codes]

    errors: list[str] = []
    if vendor_codes:
        for code in vendor_codes:
            try:
                vendor = fetch_vendor(session, code)
            except Exception as exc:  # noqa: BLE001 - try next branch
                errors.append(f"{code}: {exc}")
                continue
            if not _is_islamabad(vendor):
                errors.append(f"{code}: not Islamabad")
                continue
            items = vendor_to_items(vendor, chain_name, raw_dir)
            if items:
                return items
            errors.append(f"{code}: empty menu")
        raise RuntimeError(
            f"{chain_name}: all {len(vendor_codes)} branch codes failed "
            f"({'; '.join(errors)[:200]})")

    if chain_page_url and slug_keyword:
        vendor = resolve_islamabad_branch(
            session, chain_page_url, slug_keyword, expected_chain_code)
        if vendor is None:
            raise RuntimeError(f"{chain_name}: no Islamabad branch found on chain page")
        return vendor_to_items(vendor, chain_name, raw_dir)

    raise ValueError("need vendor_codes or (chain_page_url and slug_keyword)")
