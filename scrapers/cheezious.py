"""Cheezious — scraped from the chain's own official menu API.

The web app at cheezious.com calls:
POST https://api.cheezious.com/v1/products/findMenuBylocation
with body {"branchId": "6509787857211fb674f199ad"} (Islamabad branch)
using custom headers and HMAC SHA256 signature for verification.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

import requests

from .base import MenuItem, clean_price, make_session

API_URL = "https://api.cheezious.com/v1/products/findMenuBylocation"
BRANCH_ID = "6509787857211fb674f199ad"
SECRET_KEY = b"2Eix0u7TRQ40xLbBBIEge0fToQU0ldMq"
API_KEY = "1248d151-b57a-4080-8fa3-122ba15ae40b"
MENU_PAGE = "https://cheezious.com/menu"


def _generate_signature(timestamp: str, method: str, path: str, body_str: str) -> str:
    # Sign format: web + timestamp + method + /v1/ + path + body_str
    msg = f"web{timestamp}{method}/v1/{path}{body_str}"
    return hmac.new(SECRET_KEY, msg.encode("utf-8"), hashlib.sha256).hexdigest()


def scrape(raw_dir: Path | None = None,
           session: httpx.Client | None = None) -> list[MenuItem]:
    session = session or make_session()
    
    timestamp = str(int(time.time()))
    body = {"branchId": BRANCH_ID}
    body_str = json.dumps(body, separators=(",", ":"))
    
    sig = _generate_signature(timestamp, "POST", "products/findMenuBylocation", body_str)
    
    headers = {
        "x-client-id": "web",
        "x-timestamp": timestamp,
        "x-api-key": API_KEY,
        "x-signature": sig,
        "platform": "Chrome on Windows",
        "version": "2.0.1",
        "app": "web-app",
        "Content-Type": "application/json",
    }
    
    resp = session.post(API_URL, headers=headers, json=body, timeout=40)
    resp.raise_for_status()
    data = resp.json()
    
    if raw_dir is not None:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "cheezious.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        
    records = data.get("body", {}).get("productRecords", [])
    
    items: list[MenuItem] = []
    for cat in records:
        cat_name = (cat.get("name") or "").strip()
        for prod in cat.get("products", []):
            if not prod.get("isAvailable") or prod.get("isDeleted"):
                continue
            name = (prod.get("name") or "").strip()
            if not name:
                continue
            desc = (prod.get("description") or "").strip()
            base_price = clean_price(prod.get("price"))
            
            # Look for variations (size, etc.)
            variations_opt = None
            for opt in prod.get("options", []):
                title = opt.get("title", "").strip().lower()
                if title.startswith(("vari", "vria")):
                    variations_opt = opt
                    break
            
            def add(label: str, price) -> None:
                items.append(MenuItem(
                    chain="Cheezious",
                    branch="Cheezious - F-11 Markaz",
                    category=cat_name,
                    item_name=label,
                    description=desc,
                    price_pkr=price,
                    original_price_pkr=None,
                    source="Official website API",
                    source_url=MENU_PAGE,
                ))
                
            if variations_opt and variations_opt.get("variations"):
                for var in variations_opt["variations"]:
                    if not var.get("isAvailable"):
                        continue
                    var_name = (var.get("name") or "").strip()
                    label = f"{name} ({var_name})" if var_name else name
                    price = clean_price(var.get("price"))
                    add(label, price)
            else:
                add(name, base_price)
                
    return items
