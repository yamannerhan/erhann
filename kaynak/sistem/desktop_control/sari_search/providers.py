"""Arama sağlayıcıları: Tavily (ana arama) ve Firecrawl (izinli sayfalardan ayrıntı)."""
import requests
from urllib.parse import urlparse
from . import config
from .sources import NO_SCRAPE

UA = {"User-Agent": "SARI-SmartSearch/1.0 (personal assistant; API based)"}  # HTTP basliklari sadece ASCII olmali


class ProviderError(Exception):
    pass


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# ---------------- Tavily ----------------
def tavily_available() -> bool:
    return bool(config.get("TAVILY_API_KEY"))


def tavily_search(query: str, domains: list[str] | None = None, max_results: int = 20,
                  timeout: int = 30) -> list[dict]:
    """Dönüş: [{title, url, content, raw_content, score, published_date}]"""
    key = config.get("TAVILY_API_KEY").strip()
    if not key:
        raise ProviderError("Tavily API anahtarı yok (Ayarlar'dan ekleyin)")
    if not key.isascii():
        raise ProviderError("Tavily anahtarında geçersiz karakter var, Ayarlar'dan yeniden yapıştırın")
    body = {"query": query, "search_depth": "advanced", "max_results": max_results,
            "include_raw_content": False, "include_answer": False}
    if domains:
        body["include_domains"] = domains
    r = requests.post("https://api.tavily.com/search", json=body, timeout=timeout,
                      headers={"Authorization": f"Bearer {key}", **UA})
    if r.status_code == 401:
        raise ProviderError("Tavily anahtarı geçersiz")
    if r.status_code == 429 or r.status_code == 432:
        raise ProviderError("Tavily kullanım limiti doldu")
    if r.status_code != 200:
        raise ProviderError(f"Tavily hata {r.status_code}: {r.text[:150]}")
    return r.json().get("results", [])


# ---------------- Firecrawl ----------------
def firecrawl_available() -> bool:
    return bool(config.get("FIRECRAWL_API_KEY"))


def can_scrape(url: str) -> bool:
    d = domain_of(url)
    return not any(d == x or d.endswith("." + x) for x in NO_SCRAPE)


def firecrawl_scrape(url: str, timeout: int = 45) -> dict:
    """Dönüş: {markdown, image, title}. Engelli/izinsiz sitelere istek atılmaz."""
    key = config.get("FIRECRAWL_API_KEY").strip()
    if not key or not key.isascii() or not can_scrape(url):
        return {}
    r = requests.post("https://api.firecrawl.dev/v1/scrape",
                      json={"url": url, "formats": ["markdown"], "onlyMainContent": True,
                            "timeout": timeout * 1000},
                      headers={"Authorization": f"Bearer {key}"}, timeout=timeout + 5)
    if r.status_code != 200:
        return {}
    data = (r.json() or {}).get("data") or {}
    meta = data.get("metadata") or {}
    img = meta.get("ogImage") or meta.get("og:image") or ""
    if isinstance(img, list):
        img = img[0] if img else ""
    return {"markdown": (data.get("markdown") or "")[:6000], "image": img,
            "title": meta.get("title") or ""}
