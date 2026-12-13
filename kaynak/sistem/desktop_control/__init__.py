"""
SARI — Desktop Control Engine

Gemini'nin urettigi karar ve arac cagrilarini Windows'ta gercekten uygulayan,
mevcut JARVIS cekirdeginden bagimsiz, moduler katman.

Bu paketi iceri aktarmak hicbir agir bagimlilik yuklemez (pyautogui, pywinauto,
playwright vb. yalnizca ilgili arac ilk kullanildiginda yuklenir). Boylece paket
eksik olsa bile mevcut sesli/yazili sistem bozulmaz.
"""

__all__ = ["manager", "toolset", "agent", "safety", "store", "env_loader"]
