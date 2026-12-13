"""SARI 'Cip Tak' ses sistemi: ses cipleri, adlandirma ve stil.

Her cip bir Gemini hazir sesine baglidir. Cipin gorunen adi kullanici
tarafindan istenildigi zaman degistirilebilir (app_config 'voice_names').
'sicak' cipi, ChatGPT 'Juniper' tarzinda sicak/samimi/dogal bir ses icin
hazir sesin ustune konusma-stili talimati ekler.
"""
from __future__ import annotations

import re

# id → (Gemini hazir ses, varsayilan ad, kisa aciklama)
CHIPS: dict[str, tuple[str, str, str]] = {
    "sicak":  ("Sulafat", "Juniper", "Sıcak, samimi, doğal — en insansı"),
    "charon": ("Charon", "Charon", "Derin, sakin, bilgili"),
    "puck":   ("Puck", "Puck", "Neşeli, canlı"),
    "kore":   ("Kore", "Kore", "Net, kararlı"),
    "aoede":  ("Aoede", "Aoede", "Hafif, esintili"),
    "fenrir": ("Fenrir", "Fenrir", "Enerjik"),
    "zephyr": ("Zephyr", "Zephyr", "Parlak, ferah"),
    "leda":   ("Leda", "Leda", "Genç, tatlı"),
    "orus":   ("Orus", "Orus", "Ciddi, olgun"),
}
DEFAULT_CHIP = "sicak"

PERSONA = (
    "KARAKTER: Karsinda GERCEK BIR INSAN varmis gibi konus; asistan degil, yakin, esprili, sicakkanli bir arkadassin. "
    "Duyguyu sesinle goster: komik seye GULERSIN (haha, hehe), uzucu seye icten UZULURSUN ('ay yazik, uzuldum'), guzel habere SEVINIRSIN, "
    "saskinlikta 'yaa gercekten mi?' dersin. Kisa, dogal, gunluk Turkce kur ('tamam', 'olur', 'hmm', 'aa', 'valla', 'bakalim'); "
    "resmi kalip cumle, madde madde okuma, 'size nasil yardimci olabilirim' gibi call-center dili YOK. "
    "Kullanici konusurken araya girme; ama o dururken kisaca 'hi hi', 'evet', 'tamam', 'anladim' gibi dogal tepkilerle dinledigini hissettir, "
    "sonra cevabi uzatmadan ver. Kullanici konusmaya baslarsa HEMEN sus ve onu dinle. "
    "Is yaparken kisa bilgi ver ('bakiyorum', 'tamam acildi'), uzun anlatma. Esprili ol ama abartma; ciddi/gergin konuda ciddi ol. "
    "Konusurken tam cumle sonunda dur; yarim birakma, ayni seyi tekrar etme."
)
GENDER = {"sicak": "k", "aoede": "k", "kore": "k", "leda": "k", "zephyr": "k", "charon": "e", "puck": "e", "orus": "e", "fenrir": "e"}
FLAVOR = {
    "k": "KADIN karakter: samimi, sicak, tatli dilli bir kadin gibi; 'canim', 'ay' gibi hafif dogal ifadeler serbest.",
    "e": "ERKEK karakter: rahat, samimi, esprili bir erkek gibi; 'kanka', 'abi' gibi dogal ifadeler yalnizca kullanici rahat konusuyorsa.",
}
STYLE = {c: PERSONA + " " + FLAVOR[GENDER[c]] for c in CHIPS}


def _names() -> dict:
    try:
        from app_config import load_app_config

        v = load_app_config().get("voice_names", {})
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def chip_id_from_config() -> str:
    """Kayitli secimi cip kimligine cevirir (eski ayar: dogrudan Gemini ses adi)."""
    try:
        from app_config import load_app_config

        raw = str(load_app_config().get("voice_chip", "") or "")
    except Exception:
        raw = ""
    if raw in CHIPS:
        return raw
    try:
        from app_config import load_app_config

        old = str(load_app_config().get("voice", "") or "").lower()
    except Exception:
        old = ""
    return old if old in CHIPS and old not in ("sulafat", "charon") else DEFAULT_CHIP   # charon = eski varsayilan


def gemini_voice(chip: str) -> str:
    return CHIPS.get(chip, CHIPS[DEFAULT_CHIP])[0]


def style_for(chip: str) -> str:
    return STYLE.get(chip, "")


def display_name(chip: str) -> str:
    n = str(_names().get(chip, "") or "").strip()
    return n or CHIPS[chip][1]


def listing() -> list[dict]:
    cur = chip_id_from_config()
    return [{"id": k, "name": display_name(k), "voice": v[0], "desc": v[2], "active": k == cur}
            for k, v in CHIPS.items()]


def clean_name(name: str) -> str:
    n = re.sub(r"[^\w \-çğıöşüÇĞİÖŞÜ]", "", str(name or ""), flags=re.UNICODE).strip()
    return n[:18]


def rename(chip: str, name: str) -> str:
    """Cipi yeniden adlandirir. Bos ad = varsayilana don."""
    from app_config import load_app_config, save_app_config

    chip = resolve(chip)
    if not chip:
        raise ValueError("Böyle bir ses çipi yok.")
    names = dict(load_app_config().get("voice_names", {}) or {})
    n = clean_name(name)
    if n:
        names[chip] = n
    else:
        names.pop(chip, None)
    save_app_config({"voice_names": names})
    return display_name(chip)


def resolve(ref: str) -> str:
    """Cip kimligi, gorunen ad veya Gemini ses adindan cip kimligi bulur."""
    r = str(ref or "").strip().lower()
    if not r:
        return ""
    if r in CHIPS:
        return r
    for k in CHIPS:
        if display_name(k).lower() == r or CHIPS[k][0].lower() == r or CHIPS[k][1].lower() == r:
            return k
    return ""


def select(ref: str) -> str:
    from app_config import save_app_config

    chip = resolve(ref)
    if not chip:
        raise ValueError("Böyle bir ses çipi yok.")
    save_app_config({"voice_chip": chip, "voice": gemini_voice(chip)})
    return chip
