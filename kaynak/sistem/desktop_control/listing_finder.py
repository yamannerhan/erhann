"""Acik tarayici sekmesindeki (SARI'nin kendi Chromium/Edge baglantisi; ayrica sanal makineye/eklentiye gerek yok)
ilan/fiyat listesini toplar, fiyata gore siralar. Birden fazla SITE gezilirken sonuclari gorev boyunca BIRIKTIRIR
(kind='ozet' ile hepsi birlesip tek siralamada doner) - 'tum siteleri tara, en ucuzu bul' akisi icin."""
from __future__ import annotations

import re
import time

_PRICE = re.compile(r"(\d[\d.,]{2,})\s?(?:TL|₺)", re.I)
_ROOM = re.compile(r"(\d)\s?\+\s?(\d)")

_buckets: dict[str, list] = {}   # task_id (veya 'live') -> toplanan satirlar


def _price_num(text: str) -> float | None:
    m = _PRICE.search(text)
    if not m:
        return None
    raw = m.group(1)
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", "")
    else:
        raw = raw.replace(".", "")
    try:
        v = float(raw)
    except ValueError:
        return None
    return v if 10 <= v <= 500_000_000 else None


def _fmt(rows: list, n: int = 15) -> str:
    top = rows[:n]
    lines = [f"{i+1}. {int(r['price']):,} TL".replace(",", ".") + (f" — {r['room']}" if r['room'] else "") + f" — [{r.get('site','')}] {r['text'][:80]}"
             + f"\n   {r['href']}" for i, r in enumerate(top)]
    return "\n".join(lines)


def run(ctx, max_pages: int = 3, max_price: float = 0, min_rooms: str = "", kind: str = "tara", site: str = "") -> str:
    key = (getattr(ctx, "task_id", None) or "live") if ctx is not None else "live"
    bucket = _buckets.setdefault(key, [])

    if kind in ("ozet", "sonuc", "final"):
        if not bucket:
            return "Henuz hic site taranmadi; once sonuc sayfasina gidip bu araci (kind='tara') cagir."
        seen = set()
        merged = []
        for r in sorted(bucket, key=lambda r: r["price"]):
            if r["href"] in seen:
                continue
            seen.add(r["href"])
            merged.append(r)
        sites = sorted({r.get("site", "?") for r in merged})
        del _buckets[key]
        return (f"{len(merged)} farkli ilan, {len(sites)} siteden ({', '.join(sites)}) toplanip fiyata gore siralandi. "
                f"En ucuzdan ilk {min(15, len(merged))}:\n" + _fmt(merged) +
                "\n\nKullaniciya SESLI olarak en ucuz 2-3 tanesini (hangi siteden) kisaca soyle; tam liste sohbette.")

    from . import eroai_browser

    b = eroai_browser.get()
    if not b or not b.available():
        return ("Tarayici baglantisi yok. Once normal sekilde (browser_navigate/click_element/type_text) o sitenin "
                "arama SONUC sayfasina git, sonra bu araci kind='tara' ile cagir.")
    t0 = time.time()
    items = b.collect_listings(max_pages=max(1, min(max_pages, 8)))
    site_name = site.strip() or "bilinmeyen site"
    added = 0
    for it in items:
        text = it.get("text", "")
        price = _price_num(text)
        if price is None:
            continue
        if max_price and price > max_price:
            continue
        rm = _ROOM.search(text)
        if min_rooms and (not rm or f"{rm.group(1)}+{rm.group(2)}" != min_rooms.replace(" ", "")):
            continue
        bucket.append({"price": price, "room": (rm.group(0).replace(" ", "") if rm else ""), "text": text, "href": it.get("href", ""), "site": site_name})
        added += 1
    dt = time.time() - t0
    seen = set()
    sorted_bucket = []
    for r in sorted(bucket, key=lambda r: r["price"]):
        if r["href"] in seen:
            continue
        seen.add(r["href"])
        sorted_bucket.append(r)
    preview = _fmt(sorted_bucket)
    return (f"[{site_name}] {len(items)} baglanti tarandi ({dt:.1f} sn), {added} ilan fiyatiyla birlikte kaydedildi "
            f"(su ana kadar toplam {len(sorted_bucket)} ilan). Su ana kadarki fiyata gore siralanmis liste:\n" + preview +
            "\n\nBaska bir siteye de bakacaksan git ve tekrar 'tara' cagir (hepsi bir arada birikir); "
            "hepsi bittiyse kind='ozet' ile ayni birlesik siralamayi bitirme mesajiyla al.")
