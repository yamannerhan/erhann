"""SARI SMART SEARCH ENGINE — ana motor.

Kullanım:
    from sari_search import SmartSearchEngine
    motor = SmartSearchEngine()
    sorgu = motor.ayikla("gebze 1+1 kiralık 10-20 bin")
    sonuc = motor.ara(sorgu, ilerleme=print)
    print(motor.sesli_ozet(sonuc))
"""
import difflib
import statistics
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from .models import SearchQuery, SearchResult, Listing
from .textutil import fold, fmt_tl
from . import parser, sources, providers, extractor, cache, locations, gemini


class SmartSearchEngine:
    def __init__(self, max_workers: int = 8):
        self.max_workers = max_workers

    # ------------------------------------------------------------------
    def ayikla(self, metin: str, gemini_kullan: bool = True) -> SearchQuery:
        return parser.parse(metin, use_gemini=gemini_kullan)

    def durum(self) -> dict:
        return {"gemini": gemini.available(), "tavily": providers.tavily_available(),
                "firecrawl": providers.firecrawl_available()}

    # ------------------------------------------------------------------
    def ara(self, q: SearchQuery, ilerleme=None, onbellek: bool = True) -> SearchResult:
        say = ilerleme or (lambda *_: None)
        res = SearchResult(sorgu=q)
        key = "v1|" + q.cache_key()
        if onbellek:
            hit = cache.get(key)
            if hit:
                say("Önbellekten getirildi", 100)
                res = self._from_cache(q, hit)
                return res

        if not providers.tavily_available():
            res.hatalar.append("Tavily API anahtarı eksik. Ayarlar'dan ekleyin.")
            return res

        tasks = sources.build_queries(q)
        say(f"{len(tasks)} arama paralel başlatılıyor…", 5)
        raws: list[tuple[str, dict]] = []
        with ThreadPoolExecutor(self.max_workers) as ex:
            futs = {ex.submit(providers.tavily_search, t["sorgu"], t["domains"]): t for t in tasks}
            done = 0
            for f in as_completed(futs):
                t = futs[f]
                done += 1
                try:
                    for r in f.result():
                        raws.append((t["grup"], r))
                except Exception as e:
                    msg = " ".join(str(e).split())[:120]
                    if msg not in res.hatalar:
                        res.hatalar.append(msg)
                say(f"Arama {done}/{len(tasks)} tamamlandı", 5 + 45 * done / max(1, len(tasks)))

        # URL tekrarlarını baştan at
        seen, uniq = set(), []
        for g, r in raws:
            u = _canon(r.get("url", ""))
            if u and u not in seen:
                seen.add(u)
                uniq.append((g, r))
        res.huni.append(f"Toplanan ham sonuç: {len(raws)} → benzersiz bağlantı: {len(uniq)}")

        listings = [extractor.rule_extract(r, g, q) for g, r in uniq]
        rawlist = [r for _, r in uniq]
        if gemini.available() and listings:
            say("Gemini ilanları ayıklıyor…", 60)
            extractor.gemini_enrich(listings, rawlist, q)
        if q.kategori == "Emlak" and q.odalar:
            for L in listings:  # ilanı gerçek oda tipine göre gruba taşı
                if L.oda in q.odalar:
                    L.grup = L.oda

        # İzinli sitelerde fiyatı/fotoğrafı eksik olanları Firecrawl ile tamamla
        if providers.firecrawl_available():
            need = [L for L in listings if L.ilan_mi and providers.can_scrape(L.url)
                    and (L.fiyat is None or not L.foto)][:10]
            if need:
                say(f"{len(need)} sayfadan ayrıntı alınıyor…", 70)
                self._firecrawl_fill(need, q)

        say("Filtre hunisi uygulanıyor…", 85)
        final = self._funnel(listings, q, res)
        self._score(final, res)
        final = self._sort(final, q)[: q.adet]
        res.ilanlar = final
        say(f"{len(final)} sonuç hazır", 100)
        if final or res.liste_sayfalari:
            cache.put(key, {"ilanlar": [L.to_dict() for L in final],
                            "liste": [L.to_dict() for L in res.liste_sayfalari],
                            "huni": res.huni})
        return res

    # ------------------------------------------------------------------
    def _funnel(self, items: list[Listing], q: SearchQuery, res: SearchResult) -> list[Listing]:
        """Kullanıcının istediği ayıklama sırası: grup (oda/durum) -> fiyat -> konum -> tekrar."""
        hedef_konum = [fold(x) for x in q.mahalleler + q.ilceler]
        hedef_il = [fold(x) for x in q.iller]
        il_ilceleri = [fold(i) for il in q.iller for i in locations.ilceler_of(il)]
        out = []
        groups = list(dict.fromkeys(L.grup for L in items))
        for g in groups:
            pool = [L for L in items if L.grup == g]
            log = [f"[{g}] bulunan: {len(pool)}"]

            liste = [L for L in pool if not L.ilan_mi]
            res.liste_sayfalari += [L for L in liste if L.url not in {x.url for x in res.liste_sayfalari}]
            pool = [L for L in pool if L.ilan_mi and "alakasız" not in L.notlar]
            log.append(f"tek ilan/ürün: {len(pool)}")

            if q.odalar:
                # oda tipi yazan ama farklı olanları ele (yazmayanlar aramanın oda grubundadır)
                pool = [L for L in pool if not L.oda or L.oda in q.odalar]
                log.append(f"oda uygun: {len(pool)}")

            pool = [L for L in pool if L.fiyat is not None]
            log.append(f"fiyatı belli: {len(pool)}")
            if q.fiyat_min is not None or q.fiyat_max is not None:
                lo, hi = q.fiyat_min or 0, q.fiyat_max or float("inf")
                pool = [L for L in pool if lo <= L.fiyat <= hi]
                log.append(f"fiyat aralığında: {len(pool)}")

            if hedef_konum or hedef_il:
                kept = []
                for L in pool:
                    blob = fold(" ".join([L.baslik, L.ozet, L.url.replace("-", " "),
                                          L.il, L.ilce, L.mahalle]))
                    if hedef_konum:
                        ok = any(re.search(r"(?<![a-z])" + re.escape(h), blob) for h in hedef_konum)
                    else:
                        ok = any(re.search(r"(?<![a-z])" + re.escape(h), blob)
                                 for h in hedef_il + il_ilceleri)
                        if not ok and q.kategori != "Emlak" and q.durum != "İkinci el":
                            ok = True  # sıfır ürün mağazaları tüm Türkiye'ye gönderir
                    if ok:
                        kept.append(L)
                pool = kept
                log.append(f"konum uygun: {len(pool)}")

            before = len(pool)
            pool = _dedupe(pool)
            if before != len(pool):
                log.append(f"tekrarlar birleşti: {len(pool)}")
            res.huni.append(" → ".join(log))
            out += pool
        return out

    def _score(self, items: list[Listing], res: SearchResult):
        prices = [L.fiyat for L in items if L.fiyat]
        if not prices:
            return
        res.ortalama = sum(prices) / len(prices)
        res.medyan = statistics.median(prices)
        lo, hi = min(prices), max(prices)
        span = (hi - lo) or 1
        for L in items:
            fiyat_puan = 1 - (L.fiyat - lo) / span
            guven = sources.GUVEN.get(L.kaynak, 0.6)
            durum = {"Sıfır": 1, "İkinci el": 0.55}.get(L.durum, 0.7)
            garanti = 1 if L.garanti == "Var" else 0.5
            kargo = 1 if L.kargo in ("Ücretsiz", "—") else 0.6
            L.ortalama_fark = round((L.fiyat - res.medyan) / res.medyan * 100, 1)
            # aşırı ucuz (medyanın %45 altı) ilanlar şüpheli
            supheli = L.ortalama_fark < -45 and len(prices) >= 4
            if supheli:
                L.notlar.append("Piyasanın çok altında, dikkat")
            L.puan = round(100 * (0.45 * fiyat_puan + 0.2 * guven + 0.12 * durum +
                                  0.1 * garanti + 0.05 * kargo + 0.08 * (0.3 if supheli else 1)), 1)
        res.en_ucuz = min(items, key=lambda L: L.fiyat)
        res.en_iyi = max(items, key=lambda L: L.puan)

    def _sort(self, items, q):
        if q.siralama == "Pahalıdan ucuza":
            return sorted(items, key=lambda L: -(L.fiyat or 0))
        if q.siralama == "Fiyat/performans":
            return sorted(items, key=lambda L: -L.puan)
        return sorted(items, key=lambda L: L.fiyat or 1e18)

    def _firecrawl_fill(self, need: list[Listing], q: SearchQuery):
        from .textutil import find_prices
        with ThreadPoolExecutor(4) as ex:
            futs = {ex.submit(providers.firecrawl_scrape, L.url): L for L in need}
            for f in as_completed(futs):
                L = futs[f]
                try:
                    d = f.result()
                except Exception:
                    continue
                if not d:
                    continue
                if d.get("image"):
                    L.foto = d["image"]
                if L.fiyat is None:
                    ps = find_prices(d.get("markdown", ""))
                    if ps:
                        L.fiyat = ps[0]
                        L.notlar.append("fiyat sayfadan alındı")

    def _from_cache(self, q, hit) -> SearchResult:
        res = SearchResult(sorgu=q, onbellekten=True)
        res.ilanlar = [Listing(**d) for d in hit.get("ilanlar", [])]
        res.liste_sayfalari = [Listing(**d) for d in hit.get("liste", [])]
        res.huni = hit.get("huni", []) + ["(önbellekten)"]
        self._score(res.ilanlar, res)
        return res

    # ------------------------------------------------------------------
    def sesli_ozet(self, res: SearchResult) -> str:
        """SARI'nın sesli asistanının okuyacağı kısa Türkçe özet."""
        if res.hatalar and not res.ilanlar:
            return "Arama yapılamadı. " + res.hatalar[0]
        if not res.ilanlar:
            return "Kriterlerine uyan ilan bulamadım. Fiyat aralığını veya konumu genişletmeyi deneyebilirsin."
        c, b = res.en_ucuz, res.en_iyi
        s = f"{len(res.ilanlar)} sonuç buldum. En ucuzu {fmt_tl(c.fiyat)}, {c.kaynak} üzerinde"
        yer = c.mahalle or c.ilce
        if yer:
            s += f", {yer}"
        s += "."
        if b and b is not c:
            s += f" Fiyat performans olarak en iyisi {fmt_tl(b.fiyat)}, {b.kaynak}."
        if res.medyan:
            s += f" Ortalama fiyat yaklaşık {fmt_tl(res.medyan)}."
        return s


def _canon(url: str) -> str:
    url = re.sub(r"[?#].*$", "", url or "").rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", url.lower())


def _dedupe(items: list[Listing]) -> list[Listing]:
    out: list[Listing] = []
    for L in items:
        dup = None
        for o in out:
            same_price = L.fiyat and o.fiyat and abs(L.fiyat - o.fiyat) <= max(1, 0.01 * o.fiyat)
            if same_price and difflib.SequenceMatcher(None, fold(L.baslik), fold(o.baslik)).ratio() > 0.85:
                dup = o
                break
        if dup:
            if sources.GUVEN.get(L.kaynak, 0.6) > sources.GUVEN.get(dup.kaynak, 0.6):
                out[out.index(dup)] = L
        else:
            out.append(L)
    return out


def zaman() -> str:
    return datetime.now().strftime("%d.%m.%Y %H:%M")
