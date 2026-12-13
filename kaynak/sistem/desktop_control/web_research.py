"""Arka planda, EKRANI ACMADAN coklu-site fiyat/urun arastirmasi: Tavily, Brave Search, SerpApi, Firecrawl
API'larindan (hangisinin anahtari girilmisse) ayni anda arar, akakce/cimri/hepsiburada/sahibinden/arabam gibi
siteleri sorguya "site:" filtresiyle dahil eder, fiyatlari ayiklar, ucuzdan pahaliya siralar; sonucu hem
sohbete hem kalici NOT DEFTERINE (store.notes) yazar. Hicbir anahtar yoksa calismaz; kullaniciya hangi
servisin ucretsiz anahtarina ihtiyac oldugunu soyler (SARI hesap acamaz / anahtar alamaz, kullanici girer).

Anahtarlar Ayarlar'dan (veya .env) girilir: tavily_api_key, brave_api_key, serpapi_api_key, firecrawl_api_key.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

_PRICE = re.compile(r"(\d[\d.,]{2,})\s?(?:TL|₺|TRY)\b", re.I)

CATEGORY_SITES: dict[str, list[str]] = {
    "telefon": ["akakce.com", "cimri.com", "hepsiburada.com", "trendyol.com", "vatanbilgisayar.com", "incehesap.com"],
    "elektronik": ["akakce.com", "cimri.com", "hepsiburada.com", "trendyol.com", "vatanbilgisayar.com", "mediamarkt.com.tr", "teknosa.com", "incehesap.com"],
    "emlak": ["sahibinden.com", "hepsiemlak.com", "emlakjet.com", "zingat.com"],
    "oto": ["sahibinden.com", "arabam.com", "vavacars.com", "otokoc.com.tr"],
    "market": ["migros.com.tr", "carrefoursa.com", "a101.com.tr", "sokmarket.com.tr", "getir.com", "macrocenter.com.tr", "metro-tr.com"],
    "yemek": ["yemeksepeti.com", "getir.com", "trendyol.com"],
    "mobilya": ["ikea.com.tr", "koctas.com.tr", "vivense.com", "evidea.com", "bellona.com.tr", "istikbal.com.tr", "enzahome.com.tr", "englishhome.com", "madamecoco.com"],
    "tekstil": ["zara.com", "hm.com", "lcwaikiki.com", "koton.com", "defacto.com.tr", "boyner.com.tr", "flo.com.tr", "mango.com", "modanisa.com", "dolap.com", "gardrops.com"],
    "kozmetik": ["gratis.com", "watsons.com.tr", "rossmann.com.tr", "sephora.com.tr", "dermoeczanem.com"],
    "insaat": ["koctas.com.tr", "bauhaus.com.tr", "hepsiburada.com", "trendyol.com"],
    "evcilhayvan": ["petlebi.com", "petzzshop.com", "petburada.com", "hepsiburada.com", "trendyol.com"],
    "kitap": ["kitapyurdu.com", "dr.com.tr", "bkmkitap.com", "avansas.com", "ofix.com"],
    "spor": ["decathlon.com.tr", "sportive.com.tr", "intersport.com.tr", "barcin.com"],
    "bebek": ["hepsiburada.com", "trendyol.com", "amazon.com.tr"],
    "uluslararasi": ["amazon.com", "ebay.com", "aliexpress.com", "etsy.com", "temu.com"],
    "genel": [],
    # eski adlar (geriye donuk uyumluluk)
    "ev": ["sahibinden.com", "hepsiemlak.com", "emlakjet.com", "zingat.com"],
    "araba": ["sahibinden.com", "arabam.com", "vavacars.com", "otokoc.com.tr"],
}


def _key(name: str) -> str:
    try:
        from app_config import get_app_config_value

        v = str(get_app_config_value(name, "") or "").strip()
        if v:
            return v
    except Exception:
        pass
    import os

    env_name = {"tavily_api_key": "TAVILY_API_KEY", "brave_api_key": "BRAVE_API_KEY",
                "serpapi_api_key": "SERPAPI_API_KEY", "firecrawl_api_key": "FIRECRAWL_API_KEY"}.get(name, "")
    return (os.environ.get(env_name, "") or "").strip()


def _get_json(url: str, headers: dict | None = None, timeout: int = 20):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 25):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _tavily(query: str, n: int = 8) -> list[dict]:
    key = _key("tavily_api_key")
    if not key:
        return []
    try:
        d = _post_json("https://api.tavily.com/search", {"api_key": key, "query": query, "max_results": n, "search_depth": "basic"})
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", ""), "source": "Tavily"}
                for x in d.get("results", [])]
    except Exception as e:  # noqa: BLE001
        print(f"[SARI:ARASTIRMA] Tavily: {type(e).__name__}: {e}")
        return []


def _brave(query: str, n: int = 8) -> list[dict]:
    key = _key("brave_api_key")
    if not key:
        return []
    try:
        import urllib.parse

        url = f"https://api.search.brave.com/res/v1/web/search?q={urllib.parse.quote(query)}&count={n}"
        d = _get_json(url, headers={"X-Subscription-Token": key, "Accept": "application/json"})
        items = (d.get("web") or {}).get("results") or []
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("description", ""), "source": "Brave"}
                for x in items]
    except Exception as e:  # noqa: BLE001
        print(f"[SARI:ARASTIRMA] Brave: {type(e).__name__}: {e}")
        return []


def _serpapi(query: str, n: int = 8) -> list[dict]:
    key = _key("serpapi_api_key")
    if not key:
        return []
    try:
        import urllib.parse

        url = f"https://serpapi.com/search.json?engine=google&q={urllib.parse.quote(query)}&num={n}&hl=tr&gl=tr&api_key={key}"
        d = _get_json(url)
        return [{"title": x.get("title", ""), "url": x.get("link", ""), "snippet": x.get("snippet", ""), "source": "SerpApi"}
                for x in d.get("organic_results", []) or []]
    except Exception as e:  # noqa: BLE001
        print(f"[SARI:ARASTIRMA] SerpApi: {type(e).__name__}: {e}")
        return []


def _firecrawl(query: str, n: int = 8) -> list[dict]:
    key = _key("firecrawl_api_key")
    if not key:
        return []
    try:
        d = _post_json("https://api.firecrawl.dev/v1/search", {"query": query, "limit": n},
                        headers={"Authorization": f"Bearer {key}"})
        items = d.get("data") or []
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("description", ""), "source": "Firecrawl"}
                for x in items]
    except Exception as e:  # noqa: BLE001
        print(f"[SARI:ARASTIRMA] Firecrawl: {type(e).__name__}: {e}")
        return []


_PROVIDERS = (("tavily_api_key", _tavily), ("brave_api_key", _brave), ("serpapi_api_key", _serpapi), ("firecrawl_api_key", _firecrawl))


def active_providers() -> list[str]:
    names = {"tavily_api_key": "Tavily", "brave_api_key": "Brave Search", "serpapi_api_key": "SerpApi", "firecrawl_api_key": "Firecrawl"}
    return [names[k] for k, _ in _PROVIDERS if _key(k)]


def _price_num(text: str) -> float | None:
    m = _PRICE.search(text or "")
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


def run(ctx, query: str, category: str = "genel", max_price: float = 0) -> str:
    query = (query or "").strip()
    if not query:
        return "Hata: aranacak urun/konu bos olamaz."
    active = active_providers()
    if not active:
        return ("Hicbir arama API anahtari girilmemis (Tavily / Brave Search / SerpApi / Firecrawl). "
                "Bunlarin ucretsiz katmani var ama KULLANICININ KENDI hesap acip anahtar alip Ayarlar'a girmesi gerekiyor "
                "(SARI hesap acamaz). Bu olmadan bunun yerine 'compare_listings' araciyla acik tarayici sekmesinden "
                "tek tek site taramasi yapilabilir.")
    sites = CATEGORY_SITES.get(category.strip().lower(), []) if category else []
    queries = [f"{query} site:{s}" for s in sites] if sites else [query]

    rows: list[dict] = []
    seen_urls: set[str] = set()
    for q in queries:
        for key_name, fn in _PROVIDERS:
            if not _key(key_name):
                continue
            for r in fn(q, 8):
                url = r.get("url", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                price = _price_num(r.get("title", "") + " " + r.get("snippet", ""))
                if max_price and price and price > max_price:
                    continue
                rows.append({**r, "price": price})
            time.sleep(0.1)

    if not rows:
        return f"'{query}' icin {', '.join(active)} ile sonuc bulunamadi (sorgu cok dar olabilir ya da anahtar/kota sorunu)."

    priced = sorted([r for r in rows if r["price"] is not None], key=lambda r: r["price"])
    unpriced = [r for r in rows if r["price"] is None]
    ordered = priced + unpriced
    top = ordered[:20]
    lines = []
    for i, r in enumerate(top, 1):
        pfx = f"{int(r['price']):,} TL — ".replace(",", ".") if r["price"] is not None else ""
        lines.append(f"{i}. {pfx}{r['title'][:90]}  [{r['source']}]\n   {r['url']}")
    body = "\n".join(lines)
    note = (f"Arastirma: {query} ({category}) — {len(active)} servis ({', '.join(active)}), {len(ordered)} sonuc, "
            f"{time.strftime('%d.%m.%Y %H:%M')}\n" + body)
    try:
        from . import store

        store.remember(f"arastirma_{query[:40]}_{int(time.time())}", note[:2000])
    except Exception:
        pass
    header = f"'{query}' icin {len(active)} servisle ({', '.join(active)}) arka planda tarandi, {len(ordered)} sonuc bulundu ve not defterine kaydedildi."
    return header + ("\nUcuzdan pahaliya ilk " + str(len(top)) + ":\n" + body if priced else "\n" + body) + \
        "\n\nKullaniciya SESLI en ucuz/en uygun 2-3 sonucu (hangi site) kisaca soyle; tam liste sohbette ve not defterinde."
