"""SARI Smart Search entegrasyonu: kullanicinin verdigi 'SARI_Smart_Search' paketini (sari_search/)
sarar. Serbest metinden kriter ayiklar (fiyat araligi, konum, oda sayisi, marka/model vb.) ve
Tavily/Firecrawl ile coklu site taramasi yapar; ozellikle EMLAK/ARAC gibi konum+fiyat araligi
gerektiren karmasik aramalarda price_research'ten daha yetenekli bir ayiklayicidir.

API anahtarlari SARI'nin KENDI Ayarlar'indan (app_config: tavily_api_key, firecrawl_api_key,
gemini_api_key) okunur — price_research ile AYNI anahtarlar, ayrica girmeye gerek yok
(bkz. sari_search/config.py).
"""
from __future__ import annotations

import time

from .context import ToolResult


def run(ctx, text: str, max_price: float = 0) -> ToolResult:
    text = (text or "").strip()
    if not text:
        return ToolResult("Hata: aranacak sey (urun/ilan tarifi) bos olamaz.")
    try:
        from .sari_search import SmartSearchEngine
    except Exception as e:  # noqa: BLE001
        return ToolResult(f"Akilli arama modulu yuklenemedi: {type(e).__name__}: {e}")

    motor = SmartSearchEngine()
    try:
        q = motor.ayikla(text)
        if max_price:
            q.fiyat_max = float(max_price)
        sonuc = motor.ara(q)
    except Exception as e:  # noqa: BLE001
        return ToolResult(f"Arama basarisiz: {type(e).__name__}: {str(e)[:160]}")

    if sonuc.hatalar and not sonuc.ilanlar:
        hata = sonuc.hatalar[0]
        ipucu = (" (price_research ile AYNI Tavily anahtari; Ayarlar'dan bir kez girilince ikisi de calisir.)"
                 if "Tavily" in hata or "tavily" in hata.lower() else "")
        return ToolResult(f"Arama yapilamadi: {hata}{ipucu}")

    ozet = motor.sesli_ozet(sonuc)
    if not sonuc.ilanlar:
        return ToolResult(ozet)

    lines = []
    for i, listing in enumerate(sonuc.ilanlar[:15], 1):
        fiyat = f"{int(listing.fiyat):,} TL — ".replace(",", ".") if listing.fiyat else ""
        yer = listing.mahalle or listing.ilce or listing.il
        yer_txt = f" ({yer})" if yer else ""
        lines.append(f"{i}. {fiyat}{listing.baslik[:80]} [{listing.kaynak}]{yer_txt}\n   {listing.url}")
    body = "\n".join(lines)

    try:
        from . import store

        store.remember(f"akilli_arama_{text[:30]}_{int(time.time())}", (ozet + "\n" + body)[:2000])
    except Exception:  # noqa: BLE001
        pass

    return ToolResult(ozet + "\n\nTam liste (sohbette ve not defterinde):\n" + body +
                      "\n\nKullaniciya SESLI kisa ozeti (yukaridaki ozet cumlesi) soyle, tam listeyi sohbette birak.")
