#!/usr/bin/env python3
"""
Pre-build helper: vendors lightweight-charts@4.1.1 locally into dashboard/
so packaged Windows/macOS installers render charts with zero unpkg CDN dependency.
"""

import os
import ssl
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_JS = os.path.join(ROOT_DIR, "dashboard", "lightweight-charts.standalone.production.js")
URLS = [
    "https://unpkg.com/lightweight-charts@4.1.1/dist/lightweight-charts.standalone.production.js",
    "https://cdn.jsdelivr.net/npm/lightweight-charts@4.1.1/dist/lightweight-charts.standalone.production.js",
]


def main() -> None:
    if os.path.isfile(TARGET_JS) and os.path.getsize(TARGET_JS) > 50_000:
        print(f"[vendor] Already present: {TARGET_JS}")
        return

    try:
        import certifi

        ctx = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()

    for url in URLS:
        try:
            print(f"[vendor] Downloading {url} ...")
            req = urllib.request.Request(url, headers={"User-Agent": "TradingMatrixPro-Builder/2.0"})
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                payload = resp.read()
            if len(payload) > 50_000:
                with open(TARGET_JS, "wb") as f:
                    f.write(payload)
                print(f"[vendor] Saved {len(payload):,} bytes -> {TARGET_JS}")
                return
        except Exception as err:
            print(f"[vendor] Warning: failed from {url}: {err}")

    print("[vendor] Proceeding without local copy (index.html will use runtime CDN fallback).")


if __name__ == "__main__":
    main()
