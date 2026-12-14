"""
Mikrofon isleme: otomatik kazanc (zayif mikrofon), gurultu tabani ve BARGE-IN (soz kesme).

SARI konusurken sen konusursan: ses seviyesi gurultu tabaninin belirgin ustune ciktiginda
`barge=True` doner; cagiran konusmayi hemen keser ve seni dinlemeye gecer.
Hoparlorden mikrofona sizan kendi sesini barge-in sanmamasi icin konusma sirasinda esik yuksektir
(kulaklikla en iyi sonuc).
"""

from __future__ import annotations

from array import array

MIN_VOICE_RMS = 150.0        # bunun altindaki sey sessizlik/gurultu sayilir (kazanc uygulanmaz)
TARGET_RMS = 3200.0          # konusma icin hedef seviye (int16)
MAX_GAIN = 6.0
BARGE_MIN_RMS = 1700.0       # SARI konusurken: bu seviyenin altini 'sen konusuyorsun' sayma
BARGE_FRAMES = 8             # ardisik kare (8 x ~32 ms ~ 256 ms) — hoparlorden sizan kendi sesini soz-kesme sanip SARI'yi
                             # yari cumlede susturmayi (kullanicidan gelen sikayet) azaltmak icin yukseltildi; gercek bir
                             # soz kesme hala ~1/4 saniyede algilanir, sadece kisa yanki patlamalari artik tetiklemez.
ECHO_LEAK_COEF = 0.95        # hoparlorden mikrofona sizan yankiyi tahmin etmek icin: esik = max(..., SARI'nin o anki cikis seviyesi * bu katsayi)
                             # (0.6 -> 0.95: eski deger, kulaklik yoksa SARI kendi sesini soz kesme saniyor, cumle yarida
                             # kesiliyordu; yukseltilince yanki payi daha genis tutuluyor). Bu GERCEK yankı iptali (AEC)
                             # DEGIL, bir sezgisel tahmindir; en guvenilir cozum kulaklik veya daha dusuk hoparlor sesidir.


def rms(data: bytes) -> float:
    a = array("h")
    a.frombytes(data[: len(data) // 2 * 2])
    if not a:
        return 0.0
    # 4'te 1 ornek yeterli ve hizli
    sub = a[::4] or a
    return (sum(x * x for x in sub) / len(sub)) ** 0.5


def apply_gain(data: bytes, gain: float) -> bytes:
    if abs(gain - 1.0) < 0.03:
        return data
    a = array("h")
    a.frombytes(data[: len(data) // 2 * 2])
    g = gain
    out = array("h", (max(-32768, min(32767, int(x * g))) for x in a))
    return out.tobytes()


HPF_ALPHA = 0.975            # ~100 Hz alcak frekans kesme (fan/uğultu/masa titresimi)
GATE_HANG = 18               # konusma bitince kapiyi ~320 ms acik tut
GATE_OPEN_FRAMES = 1         # kapiyi acmak icin ardisik 'sesli' kare (tek tikirti/klavye sesi gecmez)
AMBIENT_FRAMES = 90          # ~3 sn boyunca ayni seviyede sabit ses = ortam (muzik/TV/fan) → taban yukselir


def high_pass(data: bytes, state: list) -> bytes:
    """Tek kutuplu yuksek geciren suzgec (alcak uğultuyu keser). state=[prev_in, prev_out]."""
    a = array("h")
    a.frombytes(data[: len(data) // 2 * 2])
    pi, po = state
    out = array("h", bytes(len(a) * 2))
    for i, x in enumerate(a):
        y = HPF_ALPHA * (po + x - pi)
        pi, po = x, y
        out[i] = -32768 if y < -32768 else 32767 if y > 32767 else int(y)
    state[0], state[1] = pi, po
    return out.tobytes()


class MicProcessor:
    def __init__(self, barge_in: bool = True):
        self.barge_in = barge_in
        self.floor = 80.0        # gurultu tabani (sessizken ogrenilir)
        self.gain = 1.0
        self._hits = 0
        self._hp = [0.0, 0.0]
        self._open = 0           # kapi: kalan acik kare sayisi
        self._run = 0            # ardisik sesli kare
        self._steady = 0         # ayni seviyede sabit ses suresi
        self._last_lv = 0.0
        self.gate = False        # varsayilan KAPALI: kisik sesi kesip modelin seni duymamasina yol acmasin (HPF + ortam tabani yine calisir)

    def process(self, data: bytes, speaking: bool, out_rms: float = 0.0) -> tuple[bytes | None, bool, float]:
        """-> (gonderilecek ses | None, barge, seviye 0..1). speaking=SARI su an konusuyor mu.
        out_rms: SARI'nin o anki hoparlor cikis seviyesi (varsa) — yuksekken barge esigini yukseltip
        kendi sesinin yankisini soz kesme sanmayi azaltir (gercek AEC degil, sezgisel tahmin)."""
        data = high_pass(data, self._hp)
        level_in = rms(data)
        voiced = level_in > max(MIN_VOICE_RMS, self.floor * 2.4)
        # surekli ayni seviyedeki ses (muzik, TV, fan, bilgisayar sesi) konusma degil: tabani yukselt
        if voiced and self._last_lv and abs(level_in - self._last_lv) < 0.18 * self._last_lv:
            self._steady += 1
        else:
            self._steady = max(0, self._steady - 2)
        self._last_lv = level_in
        if self._steady >= AMBIENT_FRAMES:
            self.floor = min(4000.0, 0.9 * self.floor + 0.1 * level_in)
            voiced = level_in > self.floor * 2.4
        if not voiced and not speaking:
            self.floor = 0.97 * self.floor + 0.03 * max(level_in, 20.0)       # tabani yavasca guncelle
        # otomatik kazanc: yalnizca konusma varken ayarla, sessizlikte yavasca 1'e don
        if speaking:
            pass                       # SARI konusurken kazanc donuk: kendi sesinin yankisini yukseltme
        elif voiced:
            want = max(1.0, min(MAX_GAIN, TARGET_RMS / max(level_in, 1.0)))
            self.gain = 0.85 * self.gain + 0.15 * want
        else:
            self.gain = 0.995 * self.gain + 0.005 * 1.0
        out = apply_gain(data, self.gain)
        level_out = min(1.0, rms(out) / 6000.0)
        # gurultu kapisi: konusma yokken modele saf sessizlik gider (arka plan uğultusu algilanmaz)
        self._run = self._run + 1 if voiced else 0
        if self._run >= GATE_OPEN_FRAMES:
            self._open = GATE_HANG
        elif self._open > 0:
            self._open -= 1
        if self.gate and self._open <= 0:
            out = bytes(len(out))
            level_out = 0.0

        if not speaking:
            self._hits = 0
            return out, False, level_out
        if not self.barge_in:
            return None, False, level_out
        thr = max(BARGE_MIN_RMS, self.floor * self.gain * 5.0, out_rms * ECHO_LEAK_COEF)
        if level_in * self.gain > thr:
            self._hits += 1
        else:
            self._hits = max(0, self._hits - 1)
        if self._hits >= BARGE_FRAMES:
            self._hits = 0
            return out, True, level_out
        return None, False, level_out
