"""INDIRIM TAKIPCISI: kullanicinin belirttigi urunleri/kategorileri arka planda (SARI acikken) duzenli
araligi ile tarar, fiyati ONCEKI en dusuk fiyatin belirgin altina duserse ya da ilan metninde acik
indirim/kampanya ifadesi gecerse "indirim bulundu" sayar ve SESLI+yazili haber verir.

Kullanilan API'lar ve anahtarlar web_research.py (price_research araci) ile AYNIDIR: Tavily, Brave
Search, SerpApi, Firecrawl — hangisi SARI'nin Ayarlar'inda kayitliysa o kullanilir, AYRI bir anahtar
girisi istenmez. Hicbiri girilmemisse calismaz (bkz. NO_KEY_MSG).

Durustluk siniri: bu, resmi bir "fiyat gecmisi" servisi DEGIL. "Indirim" karari ya (a) bu urun icin
daha once gorulen en dusuk fiyatin belirgin altina (>= %DUSUS_ESIGI) dusen yeni bir fiyat, ya da
(b) sonuc metninde acik bir indirim/kampanya ifadesi ile birlikte bir fiyat bulunmasidir. Gercek
"eski fiyat -> yeni fiyat" karsilastirmasi yapan resmi bir servis degildir; yanlis negatif/pozitif
olabilir. SARI bunu kullaniciya tek seferlik degil TEKRARLANAN bir tarama olarak sunar.
"""
from __future__ import annotations

import re
import time

from . import web_research

DUSUS_ESIGI = 0.12          # bir onceki en dusuk fiyata gore en az %12 dusus = "indirim" say
MAX_TAKIP = 40               # bellek/istek yukunu sinirlamak icin
_INDIRIM_KELIME = re.compile(r"indirim|kampanya|f[ıi]rsat|%\s*\d{1,2}\s*indirim|sepette", re.I)

NO_KEY_MSG = ("Hicbir arama API anahtari girilmemis (Tavily / Brave Search / SerpApi / Firecrawl). "
              "Ayni anahtarlar price_research ile ortaktir; Ayarlar'dan birini (ucretsiz katmani var) "
              "girince indirim takibi de calismaya baslar.")


def _file():
    from app_paths import data_path

    return data_path("config", "sari_indirim.json")


def _load() -> list[dict]:
    import json
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _save(items: list[dict]) -> None:
    import json
    _file().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def _ensure_job() -> None:
    """Arka plan taramasi icin TEK bir zamanli is yeterli (urun basina degil); yoksa olusturur."""
    from . import scheduler
    jobs = scheduler._load()
    if any(j.get("kind") == "indirim_watch" for j in jobs):
        return
    with scheduler._lock:
        jobs = scheduler._load()
        if any(j.get("kind") == "indirim_watch" for j in jobs):
            return
        jobs.append({"id": f"j{int(time.time() * 1000) % 10**9}", "kind": "indirim_watch",
                     "every": 1800.0, "next": time.time() + 30, "created": time.time()})
        scheduler._save(jobs)


def add(ad: str, tag: str = "") -> str:
    ad = (ad or "").strip()
    if not ad:
        return "Hata: takip edilecek urun/arama adi bos olamaz."
    items = _load()
    if len(items) >= MAX_TAKIP:
        return f"Hata: en fazla {MAX_TAKIP} urun takip edilebilir; once biri silinsin."
    if any(x["ad"].lower() == ad.lower() for x in items):
        return f"'{ad}' zaten takip listesinde."
    tag = (tag or "").strip().lower()
    item = {"id": f"t{int(time.time() * 1000) % 10**9}", "ad": ad, "etiketler": [tag] if tag else [],
            "en_dusuk_fiyat": None, "gorulen_urller": [], "son_kontrol": None, "eklendi": time.time()}
    items.append(item)
    _save(items)
    _ensure_job()
    etiket_bilgi = f" (etiket: {tag})" if tag else " (etiketsiz — tum genel aramada taranir)"
    return (f"'{ad}' indirim takibine alindi{etiket_bilgi}. SARI acik oldugu surece her ~30 dakikada "
            "bir taranir; indirim bulunursa SESLI haber verilir. Ilk tarama birkac dakika icinde, "
            "bir sonraki kontrolde ilk fiyat kaydi alinir (ilk kontrolde henuz karsilastirma olmadigi "
            "icin 'indirim' olarak bildirilmez, sadece referans fiyat kaydedilir).")


def remove(item_id: str) -> str:
    items = _load()
    keep = [x for x in items if x["id"] != item_id and item_id != "hepsi"]
    if len(keep) == len(items):
        return "Bu kimlikte takip edilen urun yok."
    _save(keep)
    return f"{len(items) - len(keep)} urun takipten cikarildi."


def tag_add(item_id: str, tag: str) -> str:
    tag = (tag or "").strip().lower()
    if not tag:
        return "Hata: etiket bos olamaz."
    items = _load()
    it = next((x for x in items if x["id"] == item_id), None)
    if not it:
        return "Bu kimlikte takip edilen urun yok."
    if tag in it["etiketler"]:
        return f"'{tag}' etiketi zaten '{it['ad']}' uzerinde."
    it["etiketler"].append(tag)
    _save(items)
    return f"'{tag}' etiketi '{it['ad']}' urunune eklendi. Bu etiketin siteleri de artik taraniyor."


def tag_remove(item_id: str, tag: str) -> str:
    tag = (tag or "").strip().lower()
    items = _load()
    it = next((x for x in items if x["id"] == item_id), None)
    if not it:
        return "Bu kimlikte takip edilen urun yok."
    if tag not in it["etiketler"]:
        return f"'{tag}' etiketi zaten '{it['ad']}' uzerinde degil."
    it["etiketler"].remove(tag)
    _save(items)
    return f"'{tag}' etiketi '{it['ad']}' urununden kaldirildi."


def items() -> list[dict]:
    """UI icin: takip edilen urunlerin ham listesi."""
    return _load()


def listing() -> str:
    items = _load()
    if not items:
        return "Takip edilen urun yok. Bir urun/arama ekle: 'X'i indirime girince haber ver'."
    out = []
    for x in items:
        fiyat = f"{int(x['en_dusuk_fiyat']):,} TL".replace(",", ".") if x.get("en_dusuk_fiyat") else "henuz yok"
        etiket = ", ".join(x["etiketler"]) or "etiketsiz"
        son = time.strftime("%d.%m %H:%M", time.localtime(x["son_kontrol"])) if x.get("son_kontrol") else "henuz taranmadi"
        out.append(f"[{x['id']}] {x['ad']} | etiket: {etiket} | bilinen en dusuk: {fiyat} | son kontrol: {son}")
    return "\n".join(out)


def _sites_for(tags: list[str]) -> list[str]:
    sites: list[str] = []
    for t in tags:
        for s in web_research.CATEGORY_SITES.get(t, []):
            if s not in sites:
                sites.append(s)
    return sites


def _search_item(item: dict) -> tuple[list[dict], str | None]:
    """Bu urun icin indirim sinyali olan sonuclari dondurur: [{title,url,source,price}], hata_mesaji."""
    active = web_research.active_providers()
    if not active:
        return [], NO_KEY_MSG
    sites = _sites_for(item.get("etiketler") or [])
    base_queries = [f"{item['ad']} indirim", f"{item['ad']} kampanya"]
    queries = [f"{q} site:{s}" for q in base_queries for s in sites] if sites else base_queries

    rows: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        for key_name, fn in web_research._PROVIDERS:
            if not web_research._key(key_name):
                continue
            for r in fn(q, 6):
                url = r.get("url", "")
                if not url or url in seen:
                    continue
                seen.add(url)
                blob = (r.get("title", "") + " " + r.get("snippet", ""))
                price = web_research._price_num(blob)
                has_discount_wording = bool(_INDIRIM_KELIME.search(blob))
                rows.append({**r, "price": price, "indirim_sozu": has_discount_wording})
        time.sleep(0.05)
    return rows, None


def check_all() -> tuple[str, list[dict]]:
    """Tum takip edilen urunleri tarar. Donus: (ozet_metni, hit_listesi[{ad, mesaj, urls}]).
    hit_listesi bos degilse en az bir gercek indirim bulunmus demektir (sesli duyuru icin)."""
    items = _load()
    if not items:
        return "Takip edilen urun yok.", []
    hits: list[dict] = []
    errors: list[str] = []
    for it in items:
        rows, err = _search_item(it)
        if err:
            errors.append(f"{it['ad']}: {err}")
            continue
        it["son_kontrol"] = time.time()
        priced = [r for r in rows if r["price"] is not None]
        if not priced:
            continue
        cheapest = min(priced, key=lambda r: r["price"])
        prev_best = it.get("en_dusuk_fiyat")
        is_first = prev_best is None
        is_price_drop = (not is_first) and cheapest["price"] <= prev_best * (1 - DUSUS_ESIGI)
        wording_hit = next((r for r in priced if r["indirim_sozu"] and r["url"] not in (it.get("gorulen_urller") or [])), None)
        if prev_best is None or cheapest["price"] < prev_best:
            it["en_dusuk_fiyat"] = cheapest["price"]
        if is_price_drop or wording_hit:
            new_urls = [r["url"] for r in priced if r["url"] not in (it.get("gorulen_urller") or [])][:8]
            it["gorulen_urller"] = list({*(it.get("gorulen_urller") or []), *new_urls})[-100:]
            found = priced if is_price_drop else [wording_hit]
            lines = []
            for r in found[:5]:
                p = f"{int(r['price']):,} TL — ".replace(",", ".") if r["price"] else ""
                lines.append(f"{p}{r['title'][:80]} [{r['source']}]\n{r['url']}")
            sebep = (f"önceki en düşük {int(prev_best):,} TL'den " if is_price_drop and prev_best else "indirim/kampanya ifadesiyle ")
            hits.append({"ad": it["ad"], "mesaj": f"'{it['ad']}' icin indirim bulundu ({sebep}düştü):\n" + "\n".join(lines)})
        elif not is_first:
            it["gorulen_urller"] = list({*(it.get("gorulen_urller") or []), *[r["url"] for r in priced[:5]]})[-100:]
    _save(items)
    if errors and not hits:
        return "Kontrol tamamlandi ama sorun var: " + "; ".join(errors[:3]), []
    if not hits:
        return f"{len(items)} urun kontrol edildi, yeni indirim bulunmadi.", []
    ozet = f"{len(hits)} urunde indirim bulundu:\n\n" + "\n\n".join(h["mesaj"] for h in hits)
    return ozet, hits


def run(kind: str, a: dict) -> str:
    kind = (kind or "").lower()
    if kind in ("ekle", "add"):
        return add(str(a.get("ad", "")), str(a.get("tag", "")))
    if kind in ("sil", "remove"):
        return remove(str(a.get("id", "")))
    if kind in ("liste", "list"):
        return listing()
    if kind in ("etiket_ekle", "tag_add"):
        return tag_add(str(a.get("id", "")), str(a.get("tag", "")))
    if kind in ("etiket_sil", "tag_remove"):
        return tag_remove(str(a.get("id", "")), str(a.get("tag", "")))
    if kind in ("simdi_kontrol_et", "check_now"):
        ozet, _ = check_all()
        return ozet
    return "Gecerli kind: ekle, sil, liste, etiket_ekle, etiket_sil, simdi_kontrol_et."
