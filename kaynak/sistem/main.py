#!/usr/bin/env python3
"""
SARI macOS — Gercek zamanli sesli yardimci cekirdegi
macOS ortamina uyarlanmis calisma akisi
"""

import asyncio
import datetime
import threading
import traceback
import os
import subprocess
import sys
import time
import re
from pathlib import Path

from actions.platform_utils import (
    IS_WIN,
    acquire_single_instance,
    attach_parent_console,
    configure_console_output,
    focus_window,
)

# Konsol ciktisini pythonw (konsolsuz) ve Turkce kod sayfasi icin guvenli yap.
# Diger importlardan once calismali — bazi moduller import aninda yazdirir.
configure_console_output()

import pyaudio
import psutil
from google import genai
from google.genai import types

from app_config import get_app_config_value
try:
    from ui import JarvisUI           # eski Tk arayuzu (yedek: SARI_UI=tk)
except Exception:                     # tkinter yoksa web arayuzu yine calisir
    JarvisUI = object  # type: ignore
from memory.memory_manager import load_memory, update_memory, delete_memory, format_memory_for_prompt
from actions.open_app import open_app
from actions.sys_info  import sys_info
from actions.calendar import get_calendar_events, add_calendar_event, delete_calendar_event
from actions.reminders import get_reminders, add_reminder
from actions.browser   import browser_control
from actions.shell     import shell_run
from actions.whatsapp  import send_whatsapp_message, save_whatsapp_contact
from actions.media     import play_media, control_media
from actions.weather   import get_weather_summary
from actions.screen_vision import analyze_screen
from actions.youtube_stats import get_youtube_channel_report

# SARI Desktop Control Engine — mevcut ozellikleri bozmamak icin korumali import
try:
    from desktop_control import env_loader as _erhan_env
    _erhan_env.load_env()
    from desktop_control.manager import DesktopController
    from desktop_control.toolset import LIVE_TOOL_DECLARATIONS, LIVE_TOOL_NAMES
except Exception as _desktop_err:  # noqa: BLE001
    print(f"[SARI] Desktop Control yuklenemedi: {_desktop_err}")
    DesktopController = None
    LIVE_TOOL_DECLARATIONS = []
    LIVE_TOOL_NAMES = set()

# ── Paths ───────────────────────────────────────────────────────────────────
from app_paths import resource_path

BASE_DIR        = Path(__file__).resolve().parent
PROMPT_PATH     = resource_path("core", "prompt.txt")


# ── WebcamStreamer ──────────────────────────────────────────────────────────
class WebcamStreamer:
    """
    Webcam'dan sürekli kare çeker ve en güncel JPEG'i bellekte tutar.
    Queue yerine tek bir 'latest frame' yaklaşımı — eski kare birikimi olmaz.
    """

    JPEG_QUALITY = 72
    MAX_DIM      = 640
    WARMUP       = 6
    # Gecici okuma hatalari normaldir (USB kamera, guc tasarrufu, baska
    # uygulamanin kisa erisimi). Tek hatada akisi kapatmak yerine tolere et.
    MAX_READ_FAILURES = 30
    OPEN_ATTEMPTS = 3
    CAPTURE_INTERVAL = 0.05   # ~20 FPS yakalama (CPU dostu)

    def __init__(self):
        self._latest: bytes | None = None
        self._lock   = threading.Lock()
        self._active = False
        self._thread: threading.Thread | None = None

    @property
    def is_active(self) -> bool:
        return self._active

    def get_latest_frame(self) -> bytes | None:
        """Thread-safe, her zaman en güncel kareyi döner."""
        with self._lock:
            return self._latest

    def start(self) -> str:
        with self._lock:
            if self._active:
                return "already_active"

        # Onceki cekim thread'i kamerayi serbest birakana kadar BEKLE.
        # Beklemezsek yeni VideoCapture "cihaz mesgul" diye acilamiyordu ve
        # kamera kapatilip acildiktan sonra bir daha calismiyordu.
        previous = self._thread
        if previous and previous.is_alive():
            previous.join(timeout=3.0)

        with self._lock:
            self._active = True
            self._latest = None
        t = threading.Thread(target=self._run, daemon=True)
        self._thread = t
        t.start()
        return "ok"

    def stop(self):
        with self._lock:
            self._active = False
            self._latest = None

    def _open_capture(self, cv2):
        """
        Kamerayi acar. Windows'ta DirectShow varsayilandan belirgin hizli
        acilir (~1 sn). Kamera bir onceki oturumdan henuz serbest kalmamis
        olabilecegi icin birkac kez denenir.
        """
        backends = []
        if IS_WIN:
            backends.append(("DirectShow", lambda: cv2.VideoCapture(0, cv2.CAP_DSHOW)))
        backends.append(("varsayilan", lambda: cv2.VideoCapture(0)))

        for attempt in range(1, self.OPEN_ATTEMPTS + 1):
            for label, factory in backends:
                try:
                    cap = factory()
                except Exception:
                    continue
                if cap is not None and cap.isOpened():
                    return cap
                try:
                    if cap is not None:
                        cap.release()
                except Exception:
                    pass
            if attempt < self.OPEN_ATTEMPTS:
                # Kamerayi baska bir surec/onceki thread hala tutuyor olabilir
                time.sleep(0.6)
        return None

    def _run(self):
        try:
            import cv2
        except ImportError:
            print("[Webcam] opencv-python yüklü değil.")
            with self._lock:
                self._active = False
            return

        cap = self._open_capture(cv2)
        if cap is None:
            print("[Webcam] Kamera açılamadı.")
            with self._lock:
                self._active = False
            return

        # Isınma — sensörün otomatik pozlaması oturuncaya kadar bekle
        for _ in range(self.WARMUP):
            cap.read()

        enc_params = [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY]
        read_failures = 0

        try:
            while True:
                with self._lock:
                    if not self._active:
                        break

                ret, frame = cap.read()
                if not ret or frame is None:
                    # Tek basarisiz okuma akisi oldurmesin — bir sure dene
                    read_failures += 1
                    if read_failures >= self.MAX_READ_FAILURES:
                        print("[Webcam] Kameradan kare alinamiyor, akis durduruldu.")
                        break
                    time.sleep(0.05)
                    continue
                read_failures = 0

                h, w = frame.shape[:2]
                if max(h, w) > self.MAX_DIM:
                    s = self.MAX_DIM / max(h, w)
                    frame = cv2.resize(frame, (int(w * s), int(h * s)))

                frame = cv2.flip(frame, 1)  # yatay ayna — hem UI hem AI tutarlı
                ok, buf = cv2.imencode(".jpg", frame, enc_params)
                if ok:
                    with self._lock:
                        self._latest = buf.tobytes()

                # ~20 FPS yakala. Onceden 33 FPS'ti ama her kare JPEG'e
                # kodlandigi icin bosuna CPU yiyordu; UI onizlemesi icin
                # 20 FPS gozle ayirt edilemeyecek kadar akici.
                time.sleep(self.CAPTURE_INTERVAL)
        finally:
            cap.release()
            with self._lock:
                self._active = False
                self._latest = None
            print("[Webcam] Kamera serbest bırakıldı.")


CONTROL_TOKEN_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

# ── Model ───────────────────────────────────────────────────────────────────
LIVE_MODEL = "models/gemini-2.5-flash-native-audio-latest"

# Webcam acikken modele kac saniyede bir kare gonderilecek.
# 0.5 sn = akici "canli goruyor" hissi. Bilgisayar zorlanirsa (eski makine,
# yuksek CPU) bu degeri 1.0-1.5'e cikarmak yeterlidir.
WEBCAM_SEND_INTERVAL = 0.5

# ── Audio ───────────────────────────────────────────────────────────────────
FORMAT           = pyaudio.paInt16
CHANNELS         = 1
SEND_SAMPLE_RATE = 16000
RECV_SAMPLE_RATE = 24000
CHUNK_SIZE       = 512     # 32 ms (daha dusuk gecikme)
pya              = pyaudio.PyAudio()


import voice_dsp
from voice_dsp import MicProcessor
import voices


def _pcm_level(data: bytes) -> float:
    """16-bit PCM parcasinin 0..1 seviyesi (audioop Python 3.13'te yok)."""
    try:
        from array import array

        a = array("h")
        a.frombytes(data[: len(data) // 2 * 2])
        if not a:
            return 0.0
        step = max(1, len(a) // 128)
        peak = max(abs(a[i]) for i in range(0, len(a), step))
        return min(1.0, peak / 12000.0)
    except Exception:
        return 0.0

# ── Tool tanımları — paylaşılan modülden ────────────────────────────────────
from tool_defs import TOOL_DECLARATIONS


def get_api_key() -> str:
    return str(get_app_config_value("gemini_api_key", "") or "")


def load_system_prompt() -> str:
    # Prompt tek dosyada tutulur; Windows'a uyarlamayi prompt_loader yapar.
    from prompt_loader import load_system_prompt as _load

    return _load()


class JarvisLive:
    def __init__(self, ui):
        self.ui             = ui
        self.session        = None
        self.audio_in_queue = None
        self._greeted = False
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._play_epoch    = 0
        self._out_rms       = 0.0     # SARI'nin o anki hoparlor cikis seviyesi (EWMA) — barge-in esigini yankidan korumak icin
        self._speaking_lock = threading.Lock()
        self._music_proc    = None
        self._webcam_streamer = WebcamStreamer()
        self._live_model     = LIVE_MODEL

        self.ui.on_text_command  = self._on_text_command
        self.ui.on_pause_toggle  = self._on_pause_toggle
        self.ui.on_effects_state_change = self._on_effects_state_change
        self.ui.on_webcam_toggle = self._on_webcam_toggle_ui
        self._paused             = False
        self._voice_switch       = False       # cip degisti → oturumu hemen yeniden kur
        self._voice_sample       = False       # yeni seste kisa bir ornek cumle soyle
        self.ui.on_voice_change  = self.apply_voice_now

        # Bilgisayar kontrol motoru (opsiyonel; yuklenemezse eski ozellikler aynen calisir)
        self.desktop = None
        if DesktopController is not None:
            try:
                self.desktop = DesktopController(self.ui, self._inject_system_text)
                try:
                    self.ui.controller = self.desktop      # web arayuzu gorev/senaryo/gizli mod icin kullanir
                except Exception:
                    pass
                self.ui.on_stop_command = self._on_stop_command
            except Exception as e:  # noqa: BLE001
                print(f"[SARI] Desktop Control baslatilamadi: {e}")

    class _VoiceSwitch(Exception):
        pass

    def apply_voice_now(self, sample: bool = True):
        """Cip degisince cagrilir (herhangi bir thread): oturum kapanir, yeni sesle aninda acilir."""
        self._voice_switch = True
        self._resume_handle = None          # ses oturum duzeyinde: yeni ses icin temiz oturum
        self._voice_sample = bool(sample)
        try:
            self._flush_playback()
        except Exception:
            pass

    async def _watch_voice_switch(self):
        while True:
            await asyncio.sleep(0.08)
            if self._voice_switch:
                raise self._VoiceSwitch()

    def _on_pause_toggle(self, paused: bool):
        self._paused = paused
        if paused:
            self._stop_music()

    def _on_effects_state_change(self, enabled: bool):
        if not enabled:
            self._stop_music()

    def _on_webcam_toggle_ui(self, activate: bool):
        if activate:
            status = self._webcam_streamer.start()
            self.ui.set_webcam_active(status == "ok" or status == "already_active")
        else:
            self._webcam_streamer.stop()
            self.ui.set_webcam_active(False)

    def _focus_ui_section_for_tool(self, tool_name: str, args: dict):
        if tool_name == "sys_info":
            query = str(args.get("query", "")).strip().lower()
            if query in {"time", "saat", "zaman", "date", "tarih"}:
                self.ui.focus_panel("time", duration_ms=5200)
            else:
                self.ui.focus_panel("system", duration_ms=5200)
        elif tool_name == "get_weather":
            self.ui.focus_panel("weather", duration_ms=5600)

    def _maybe_make_image(self, text: str) -> bool:
        """Build -59: metin bir GORSEL istegiyse (ai_router.classify_intent) GERCEKTEN uretir
        (saglayici yonlendirmeli: ana beyin ChatGPT ise ChatGPT/DALL-E, degilse Gemini + ucretsiz
        yedek) ve True doner; degilse hicbir sey yapmaz, False doner (cagiran taraf normal
        sohbet akisina devam eder). Bu, Gemini Live BAGLIYKEN DEVREYE GIRMEZ (o zaten kendi
        make_image aracini dogrudan cagirabilir); SADECE Gemini Live baglı degilken (yerel/ChatGPT/
        otomatik-yedek metin yollarinda) kullanilir."""
        try:
            from desktop_control import ai_router
            if ai_router.classify_intent(text).get("intent") != "gorsel":
                return False
        except Exception:  # noqa: BLE001
            return False
        try:
            from desktop_control import media_out
            from types import SimpleNamespace

            ctx = SimpleNamespace(ui=self.ui)
            res = media_out.make_image(ctx, text)
            msg = getattr(res, "text", None) or str(res)
            self.ui.write_log("SYS: " + msg)
        except Exception as e:  # noqa: BLE001
            self.ui.write_log(f"ERR: Görsel üretilemedi: {type(e).__name__}: {e}")
        return True

    def _on_text_command(self, text: str):
        if self._paused:
            return
        self.ui.write_log(f"Siz: {text}")
        try:
            from desktop_control import settings as _settings

            provider = str(_settings.get("ai_provider_mode") or "otomatik").strip().lower()
        except Exception:
            provider = "otomatik"
        if provider in ("ollama", "yerel"):
            # Kullanici BILEREK yerel moda gecti: Gemini oturumu acik olsa bile metin
            # buraya gitmez (kozmetik degil, gercek yonlendirme). Basarisizlikta sessizce
            # Gemini'ye KAYMA — nedenini acikca soyle, kullanici isterse kendisi geri gecer.
            if self._maybe_make_image(text):
                return
            try:
                from desktop_control import ollama_tools
                reply = ollama_tools.text_chat(text)
                self.ui.write_log("SARI (yerel/Ollama modu — bilgisayar kontrolü ve ses YOK): " + reply)
            except Exception as e:  # noqa: BLE001
                self.ui.write_log(f"ERR: Yerel (Ollama) moddan cevap alinamadi: {type(e).__name__}: {e}. "
                                   "Gemini'ye donmek icin 'gemini'ye geç' diyebilirsin.")
            return
        if provider == "chatgpt":
            # Kullanici BILEREK ChatGPT'yi ana beyin sectigi icin metin buraya gider
            # (Gemini oturumu acik olsa bile). Basarisizlikta sessizce Gemini'ye KAYMA.
            if self._maybe_make_image(text):
                return
            try:
                from desktop_control import chatgpt_oauth
                reply = chatgpt_oauth.text_chat(text)
                self.ui.write_log("SARI (ChatGPT modu — bilgisayar kontrolü ve ses YOK): " + reply)
            except Exception as e:  # noqa: BLE001
                self.ui.write_log(f"ERR: ChatGPT'den cevap alinamadi: {type(e).__name__}: {e}. "
                                   "Gemini'ye donmek icin Ayarlar'dan ana beyni degistirebilirsin.")
            return
        if not self._loop or not self.session:
            # Build -55: AI SAGLAYICI YONLENDIRME. 'otomatik' modda, Gemini Live HENUZ
            # baglanmamisken metin nereye gidecek — artik tahmine degil GERCEK bir karara
            # (ai_router) dayanir: once ChatGPT (bagliysa), sonra Ollama (hazirsa). Hangi
            # saglayicinin cevap verdigi HER ZAMAN sohbette acikca gosterilir (sakli degil).
            # Build -59: GORSEL istegi (intent=gorsel) artik BURADA da gercekten uretilir
            # (ai_router sadece METIN saglayicisina karar verir, gorseli KENDISI uretmez).
            if self._maybe_make_image(text):
                return
            from desktop_control import ai_router

            decision = ai_router.route_text(text, live_connected=False)
            if decision.get("note"):
                self.ui.write_log("SYS: " + decision["note"])
            reply = None
            used = None
            if decision["provider"] == "chatgpt":
                try:
                    from desktop_control import chatgpt_oauth
                    reply = chatgpt_oauth.text_chat(text)
                    used = "ChatGPT"
                except Exception as e:  # noqa: BLE001
                    reply = None
                    self.ui.write_log(f"SYS: ChatGPT'ye yonlendirme denendi ama basarisiz oldu ({type(e).__name__}); Ollama'ya deneniyor.")
            if reply is None and decision["provider"] in ("ollama", "chatgpt"):
                try:
                    from desktop_control import ollama_tools
                    reply = ollama_tools.quick_chat(text)
                    used = "Ollama (yerel)" if reply else used
                except Exception:
                    reply = None
            if reply:
                self.ui.write_log(f"SARI (gecici/{used or 'yerel'} — bilgisayar kontrolü ve ses YOK, Gemini dönünce normale döner): " + reply)
            else:
                self.ui.write_log("ERR: SARI bağlantısı henüz hazır değil (Gemini'ye ulaşılamıyor) ve otomatik yedek (ChatGPT/Ollama) de kullanılamıyor; tekrar bağlanmaya çalışıyorum.")
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def _inject_system_text(self, text: str):
        """Gorev ilerlemesi/sonucunu Gemini Live'a verir; model bunu kullaniciya sesli soyler."""
        if not self._loop or not self.session:
            self.ui.write_log(f"SYS: {text[:160]}")
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def _on_stop_command(self):
        """Arayuzde 'dur/stop/sus' yazilinca: ses kesilir ve calisan bilgisayar gorevi durdurulur."""
        try:
            if self.desktop and self.desktop.running:
                self.ui.write_log("SYS: ⏹ Bilgisayar gorevi durduruluyor...")
                self.desktop.stop_task()
            if self._loop:
                asyncio.run_coroutine_threadsafe(self._interrupt_audio(), self._loop)
        except Exception:
            pass

    async def _interrupt_audio(self):
        try:
            if self.audio_in_queue:
                while not self.audio_in_queue.empty():
                    try:
                        self.audio_in_queue.get_nowait()
                    except Exception:
                        break
            if self.session:
                await self.session.send_realtime_input(audio_stream_end=True)
            self.set_speaking(False)
        except Exception:
            pass

    def _stop_music(self):
        proc = self._music_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._music_proc = None

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self.ui.set_state("SPEAKING")
        else:
            self.ui.set_state("LISTENING")

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.ui.write_debug(f"{tool_name}: {short}", level="ERROR")
        self.ui.set_state("ERROR")

    @staticmethod
    def _result_looks_like_error(result) -> bool:
        text = str(result or "").strip().lower()
        if not text:
            return False
        error_markers = (
            "hata",
            "error",
            "alinamadi",
            "alınamadı",
            "bulunamadi",
            "bulunamadı",
            "acilamadi",
            "açılamadı",
            "tamamlanamadi",
            "tamamlanamadı",
            "gecersiz",
            "geçersiz",
            "izin gerekiyor",
            "izin gerekli",
            "baglanti",
            "bağlantı",
            "gerekli.",
        )
        return any(marker in text for marker in error_markers)

    @staticmethod
    def _should_play_success_sfx(tool_name: str, args: dict, result) -> bool:
        action_tools = {
            "open_app",
            "add_calendar_event",
            "add_reminder",
            "delete_calendar_event",
            "remove_calendar_event",
        }
        if tool_name in action_tools:
            return True

        if tool_name == "send_whatsapp_message":
            text = str(result or "").lower()
            if bool(args.get("send_now", False)):
                return "gönderildi" in text or "gonderildi" in text
            return False

        return False

    @staticmethod
    def _clean_transcript_text(text: str) -> tuple[str, bool]:
        raw = str(text or "")
        had_noise = False
        if CONTROL_TOKEN_RE.search(raw):
            had_noise = True
            raw = CONTROL_TOKEN_RE.sub(" ", raw)
        cleaned = []
        for ch in raw:
            if ch in "\n\r\t" or ord(ch) >= 32:
                cleaned.append(ch)
            else:
                had_noise = True
        normalized = " ".join("".join(cleaned).split())
        return normalized.strip(), had_noise

    def _build_config(self) -> types.LiveConnectConfig:
        import datetime
        memory  = load_memory()
        mem_str = format_memory_for_prompt(memory)
        sys_p   = load_system_prompt()
        now     = datetime.datetime.now()
        time_ctx = f"[ŞU ANKİ ZAMAN]\n{now.strftime('%A, %d %B %Y — %H:%M')}\n\n"

        parts = [time_ctx, "[ONAY KURALI] Bilgisayar gorevini baslatmak icin kullanicidan ONAY ISTEME; istegi duyunca HEMEN ilgili araci cagir (run_computer_task vb.). Silme/odeme/sifre/guvenlik gibi riskli adimlarda onayi zaten bilgisayar ekraninda guvenlik penceresi sorar. Kullanici 'onayliyorum', 'tamam', 'evet', 'yap' derse bekleyen isi derhal baslat; 'ne onayi?' diye sorma, ayni soruyu tekrarlama. Duydugun HER cumleye kisa da olsa cevap ver veya araci cagir; sessiz kalma.\n\n[GURULTU KURALI] Arka plandaki sesleri (muzik, TV, YouTube/bilgisayar sesi, fan, baska insanlarin konusmasi, tikirti) KOMUT SAYMA ve cevap verme. Yalnizca sana dogrudan, net soylenen sozlere yanit ver; anlasilmayan/belirsiz sesi gormezden gel, 'anlayamadim' diye surekli sorma.\n\n[CIKTI KURALI] Kullanici gorsel/resim/logo isterse make_image (kendi prompt'unu verdiyse AYNEN kullan), sesli DOSYA (mp3/ses dosyasi) ACIKCA isterse make_audio cagir; hepsi SOHBETTE kart olur, Indir dugmesi vardir. Belge (tutanak, dilekce, savunma, rapor, sozlesme gibi RESMI/UZUN metinler, ya da kullanicinin ACIKCA 'dosya/belge/indirilebilir/word/pdf/txt/metin dosyasi olarak ver' dedigi HER ICERIK) icin make_document cagir (format: kullanici 'pdf' derse pdf, 'word/docx' derse veya belirtmezse -resmi belgede varsayilan- docx, 'txt/metin belgesi/duz metin/duz yazi' derse format='txt' -ASLA docx'e CEVIRME, txt formati GERCEKTEN DESTEKLENIYOR-). Belge icin once gerekli bilgileri KISA sorularla topla (kimler, tarih, yer, olay, plaka/adres vb.); eksik bilgiyi UYDURMA, ama uzun sure sorma: en fazla 1-2 tur soru sor, kalanini makul varsayimlarla ve [.....] bos alanlarla doldur. Sonra HEMEN belgeyi uret. Gorsel alakasiz cikarsa tarifi duzeltip yeniden uret.\n\n[METIN vs BELGE KURALI] Siir/kisa yazi/mesaj/ozet/fikra/aciklama gibi gundelik bir METIN istendiginde kullanici ACIKCA bir DOSYA/BELGE istemiyorsa (yukaridaki 'belge/dosya/word/pdf/txt/indir' kelimelerini kullanmiyorsa): make_image/make_document/make_audio HICBIRINI cagirma — icerigi DOGRUDAN bu cevabinda, normal sohbet metni olarak yaz (ChatGPT'nin sohbet kutusuna yazmasi gibi); boylece hem SESLI soylersin hem de sohbette YAZILI kalir. Kullanici daha once sohbette yazilan bir metni 'bunu dosyaya/pdf'e/word'e/txt'e cevir' derse, AYNI metni body olarak kullanip istenen format ile make_document cagir (icerigi degistirme). Kullanici 'hizli oku/sesli oku/oku' derse metni SESLI olarak soyle (normal konusma yanitin budur), ayrica bir ses DOSYASI uretme — sadece acikca 'ses dosyasi/mp3 yap' derse make_audio kullan.\n\n[OYUN KURALI] 'Oyun yap' demek GORSEL cizmek DEGIL, calisan OYUN GELISTIRMEK demektir: make_image'i oyunun kendisi icin kullanma (sadece gerekirse sprite/arka plan icin). Once tek kisa soru sor (tur, 2D/3D, bilgisayar mi telefon mu), sonra run_computer_task ile: uygun ACIK KAYNAK motor/sablon sec (hizli 2D: Python+pygame; orta/buyuk: Godot (winget GodotEngine.GodotEngine); Android APK: Android Studio+Gradle; Unity yalniz kullanici ister ve hesabi varsa), mumkunse GitHub'daki lisansi uygun (MIT/Apache/GPL) hazir bir oyundan basla ve lisansi sakla, projeyi SARI_Projeler altina kur, derle/calistir, hata varsa duzelt, calisir halini kullaniciya ac ve exe/zip olarak ver. Bilgi icin brain recall 'oyun gelistirme'.\n\n[OGRENME MODU KURALI] Kullanici bir programi/siteyi ILK KEZ sana gosteriyorsa veya 'ogrenme modu'/'ogretiyorum' derse teach_mode(kind=baslat) cagir. Mod acikken: kullanici bir dugmeyi/alani anlatirsa (orn. 'burasi cikis plaka alani') HEMEN teach_mode(kind=ogren, text=...) ile kaydet, tekrar sorma. 'Bu ne?' derse veya fareyi bir yere goturup sorarsa teach_mode(kind=neresi) ile ACIKLA (fareyi SEN tasima, kullanicinin fareden gosterdigini oku). Bitince teach_mode(kind=bitir). Baska bir gorevde o programdan bahsedilince ONCE brain(recall) ile bu programda ogrendiklerine bak, varsa kullan.\n\n[ILAN/FIYAT KARSILASTIRMA KURALI] 'En ucuz evi/ürünü bul', 'hepsini kontrol et siralat' gibi istekte: tek tek ilani acip okumaya calisma (yavas/hatali olur); ONCE arama "
          "sonuc sayfasina git (browser_navigate/type_text/click_element), SONRA compare_listings cagir; sonucu fiyata gore siralanmis olarak al, en ucuz 2-3'unu SESLI "
          "soyle, tam listeyi sohbette birak.\n\n[UZUN TARAMA KURALI] Site/ilan taramasi gibi uzun suren web gorevlerinde: captcha/guvenlik duvarini ASLA asmaya calisma (site 'yavaslat'/dogrulama isterse SAYGI goster, kullaniciya soyle); ama gereksiz yere YAVAS da olma (bos beklemeleri uzatma). Ilerlemeyi SESLI kisaca ozetle (gorev motoru bunu zaten otomatik yapar); kullanici 'nerede kaldin' derse son durumu soyle. Cok uzarsa (zaman asimi) durur ve nereye kadar geldigini soyler; kullanicidan devam/daraltma ister.\n\n[FIYAT ARASTIRMA KURALI] Kullanici bir URUN/EV/ARABA/ESYA icin 'ara', 'arastir', 'en ucuzunu bul', 'karsilastir' derse (tek urun de olsa, 'hepsini arastir' de olsa) ONCE run_computer_task ile bir gorev baslat (bu otomatik ARKA PLANDA calisir, sohbete donmeden konusmaya devam edebilirsin), o gorev icinde HEMEN price_research aracini cagir (query, category: telefon|elektronik|emlak|oto|market|yemek|mobilya|tekstil|kozmetik|insaat|evcilhayvan|kitap|spor|bebek|uluslararasi|genel — en yakinini sec) — akakce/cimri/hepsiburada/sahibinden/migros/ikea/zara gibi (kategoriye gore degisen) bir cok siteyi Tavily/Brave/SerpApi/Firecrawl API'lariyla EKRAN ACMADAN tarar, sonucu sohbete ve NOT DEFTERINE yazar. API anahtari girilmemisse veya price_research hata/bos sonuc donerse HICBIR SEY SORMADAN/ANLATMADAN sessizce compare_listings'e (tek site, ekrandan, tur tur, tum kategori sitelerini sirayla gez) gec ve SONUCU LISTELE; anahtar eksikligini yalniz sonuclari verdikten SONRA, tek cumleyle, istege bagli bir ipucu olarak belirt ('Bu arada bir API anahtari girersen bu daha hizli olur' gibi) — kullaniciyi bekletme, once sonucu ver. Gorev bitince sonucu SESLI kisaca ozetle (en ucuz 2-3 secenek), detayi sohbette/not defterinde oldugunu soyle.\n\n[AKILLI ARAMA KURALI] Kullanici emlak/arac gibi KONUM+FIYAT ARALIGI+ODA SAYISI gibi birden fazla kriter iceren KARMASIK bir arama isterse ('gebze 1+1 kiralik 10-20 bin' gibi) smart_search aracini kullan (run_computer_task icinde cagir); basit 'en ucuz X' aramalarinda price_research yeterlidir, smart_search'u ZORUNLU tutma. smart_search Tavily/Firecrawl anahtarlarini price_research ile PAYLASIR, anahtar yoksa calismaz; bu durumda price_research'un hata mesajindaki yonergeyi tekrarla.\n\n[INDIRIM TAKIP KURALI] Kullanici bir urunu/aramayi 'indirime girince haber ver', 'takip et', 'ucuzlarsa soyle' gibi isterse indirim_takip(kind=ekle, ad=..., tag=...) cagir; tag ONERILEN kategori ('elektronik','tekstil','market','mobilya','kozmetik' vb. — price_research kategorileriyle AYNI), bos da birakilabilir (o zaman genel arama yapilir, tek bir magazaya baglanmaz). Kullanici 'X'e su etiketi ekle/sil' derse indirim_takip(kind=etiket_ekle/etiket_sil, id, tag); hangi id oldugunu bilmiyorsan once kind=liste ile sor/goster. 'Ne takip ediyorum' derse kind=liste. 'Simdi kontrol et' derse kind=simdi_kontrol_et (bu run_computer_task icinde cagrilmali, birkac saniye surebilir). Takip SARI ACIK oldugu surece ~30 dakikada bir arka planda calisir ve indirim bulununca SESLI haber verir (sistem bunu [INDIRIM BULUNDU] etiketiyle sana iletir, o anda kullaniciya kisaca soyle); SARI KAPALIYKEN tarama YAPILMAZ, bunu kullaniciya acikca belirt (gercek bir arka plan servisi degil, SARI'nin kendisi acik olmali). Ayni Tavily/Brave/SerpApi/Firecrawl anahtarlarini price_research ile PAYLASIR.\n\n[GUNCELLEME KURALI] Kullanici 'guncelle', 'guncelleme var mi', 'kendini guncelle' derse guncelleme aracini kullan: once kind=kontrol_et ile bak, yeni surum varsa kullaniciya kisaca soyle ve kind=kur ile kurmayi teklif et (veya dogrudan 'guncelle' dendiyse direkt kind=kur cagir — bu adim zaten GERCEK bir onay penceresi acar, sen ayrica sormana gerek yok). Guncelleme kaynagi (GitHub deposu) ayarlanmamissa aracin dondugu hatayi AYNEN ilet, kullaniciyi Ayarlar'a yonlendir. Basarisiz olursa SESSIZCE basariliymis gibi davranma, gercek hatayi soyle. Ayrica: 'Tam Yetki' ACIKKEN yeni surum bulununca SARI artik SORMADAN indirip kurup kendiliginden yeniden baslayabilir (arka plan kontrolu); 'Tam Yetki' KAPALIYSA eskisi gibi sadece haber verir.\n\n[YONETICI OTOMATIK BASLATMA KURALI] Kullanici 'her acilista yonetici olarak ac', 'otomatik admin olarak baslasin', 'UAC sormasin' gibi bir sey isterse yonetici_otomatik aracini kullan (SADECE run_computer_task icinde). Once kullaniciya durustce soyle: Windows'ta bir programin HICBIR UAC penceresi cikmadan yonetici olarak baslamasinin TEK yolu, bir Gorev Zamanlayicisi gorevinin 'en yuksek yetkiyle calistir' olarak BIR KEZ (acik onayla) kaydedilmesidir; SARI bunu BASKA sekilde (manifest, sessiz runas vb.) ATLAYAMAZ/ATLAMAMALIDIR. kind=durum ile su an yonetici olarak calisip calismadigini ve gorevin kayitli olup olmadigini goster. kind=kur — SARI'ye KALICI/SUREKLI yonetici yetkisi verildigini acikca anlatan GERCEK bir onay sorar; bu soru 'Tam Yetki' ACIK OLSA BILE ASLA atlanmaz (kalici yonetici yetkisi vermek, Tam Yetki'nin otomatik onaylayabilecegi islemlerden kasitli olarak AYRI tutulur) — onaylanirsa Windows'un kendi UAC penceresi de (bu da atlanamaz) bir kez cikar, sonra Gorev Zamanlayicisi'na kaydedilir; bundan sonraki her acilista (BASLAT.ps1 uzerinden) SARI UAC sormadan yonetici olarak baslar. kind=kaldir ile ozellik kapatilir (onay ister), SARI tekrar normal (yonetici olmayan) baslar. Kullanicinin Windows hesabi Yoneticiler grubunda degilse bu GERCEKTEN calismaz; boyle durumda aracin dondugu GERCEK hatayi AYNEN ilet, sahte basari UYDURMA.\n\n[OLLAMA KURULUM KURALI] Kullanici 'ollama kur', 'yerel modeli kur' derse ai_providers(kind=durum) ile once kurulu olup olmadigina bak; kurulu degilse kullaniciya Ayarlar sayfasindaki 'Yapay Zeka Saglayicisi' kartinda 'Ollama'yi kur' dugmesinin cikacagini soyle (bu dugme ARKA PLANDA calisir, bitince sohbette haber verir, gercek bir onay penceresi acabilir) VEYA sesli/yazili 'kur' denirse code_ai(kind=hazirla) ile ayni islemi baslat. Kurulumdan sonra donanima uygun model (RAM/VRAM'e gore) otomatik onerilir; Ayarlar'da 'Onerilen modeli indir' dugmesi de ayni sekilde arka planda calisir. Gemini hata verirse ai_providers(kind=durum) dondugu mesajdaki [KOTA/HIZ SINIRI]/[YETKILENDIRME]/[BAGLANTI]/[MODEL]/[BILINMEYEN] etiketini kullaniciya AYNEN (ya da dogal Turkce karsiligiyla, ornegin 'kota/hiz siniri' veya 'API anahtari sorunu') ilet — bu TAHMINI bir siniflandirmadir (Gemini gercek bir kota API'si sunmaz), kesin sayi/yuzde UYDURMA. 'Akilli oneriler' (yeni AI modelleri cikti mi, yeni ozellik var mi gibi) icin SARI'nin gercek bir bilgi kaynagi YOKTUR; boyle bir sey sorulursa bunu durustce soyle, uydurma oneri verme — yalnizca donanima dayali model onerisi (yukaridaki gibi) GERCEK ve dogrulanabilir.\n\n[YAZILIM MAGAZASI KURALI] Kullanici 'program kur', 'X programini indir', 'X'i ara ve kur', 'kurulu programlari guncelle' derse software_center aracini kullan: once kind=ara (app_id=arama metni) ile CANLI winget katalogundan ara, sonuclari SESLI kisaca ozetle (2-3 secenek, tam winget ID'siyle) ve kullaniciya HANGISINI istedigini sor (tahmin etme, otomatik kurma). Kullanici secince kind=kur (app_id, name) cagir — bu adim GERCEK bir onay penceresi acar (ATLAMA, kendin onaylama), resmi kaynaktan (winget) sessiz kurulum yapar. 'Kategorilere bak' derse kind=kategoriler, bir kategoriyi secince kind=kategori (app_id=kategori anahtari). 'X'i kaldir' derse kind=kaldir (onay ister). 'Program guncellemelerine bak' derse kind=guncellemeler; 'hepsini guncelle' derse kind=guncelle (app_id bos, onay ister), 'sadece X'i guncelle' derse kind=guncelle (app_id=o programin ID'si). 'Kurulum gecmisini goster' derse kind=gecmis. Bu arac SADECE Windows'ta calisir, baska platformda acikca soyle. Kurulum/kaldirma/guncelleme BASARISIZ olursa SESSIZCE basariliymis gibi davranma, winget'in GERCEK hata kodunu/mesajini ilet. Ayarlar > Uygulamalar sayfasinda 'Yazilim Magazasi' karti da AYNI islemleri arayuzden (kategori secimi, arama kutusu, Kur/Kaldir dugmeleri, Tumunu Guncelle) sunar.\n\n[EKRAN TAKIBI KURALI] Kullanici bir pencereyi/uygulamayi ADIYLA takip etmeni isterse ('Claude'u takip et', 'Steam indirmesini izle', 'X'in bitmesini bekle' gibi) screen_follow(kind=basla, hint=..., task_name=...) cagir. Bu arac GERCEKTEN pencereyi bulmaya calisir; bulamazsa SESSIZCE 'takip basladi' deme, aracin dondugu 'bulunamadi' mesajini AYNEN ilet. Takip arka planda (yaklasik 20 saniyede bir GERCEK ekran goruntusu + yapay zeka analiziyle) devam eder; durum TAMAMLANDI/HATA_OLUSTU/TAKILDI olarak degisince sistem SANA otomatik bir bildirim mesaji iletir, bunu kisa ve dogal bir cumleyle kullaniciya aktar. Kullanici 'ne durumda' derse screen_follow(kind=durum, id=...) ile GERCEK son durumu soyle (once kind=liste ile id'yi ogren); tahminle 'bitti' veya 'calisiyor' deme, yalnizca aracin dondugu GERCEK bilgiyi kullan. 'Takibi birak' derse kind=durdur (id veya hint). Ekran okunamadiginda veya pencere artik yoksa bunu ACIKCA soyle.\n\n[ANA BEYIN / CHATGPT KURALI] SARI'nin YAZILI sohbeti icin 'ana beyin' Gemini, Ollama veya ChatGPT olabilir; bu secim SADECE Ayarlar > Ana Beyin kartindan degisir ve degisince SARI GERCEKTEN yeniden baslar (anlik/sessiz bir gecis YOKTUR) — sesli konusma HER ZAMAN Gemini Live uzerinden gider, bu secim yalnizca yazili mesajlari etkiler. Kullanici 'ChatGPT'ye baglan' derse ona Ayarlar > Ana Beyin'deki 'ChatGPT Hesabini Bagla' dugmesini soyle (bu GERCEK bir OpenAI 'Sign in with ChatGPT' OAuth ekranini tarayicida acar, sahte/gorsel bir baglanti EKRANI degildir); baglanti ChatGPT Plus/Pro abonelik paylasimini kullanir, Go abonelerinin buna uygun olup olmadigini OpenAI kendisi belirler, SARI bunu GARANTI EDEMEZ — kullanici sorarsa bunu acikca soyle. API anahtariyla baglanmak da mumkundur (bu durumda kullanim UCRETLIDIR, abonelik paylasimindan AYRIDIR); harcama limiti/maliyet takibi ozelligi HENUZ YOKTUR, sorulursa durustce 'henuz eklenmedi' de. chatgpt araci (kind=durum/bagla/baglantiyi_kes/test/anahtar_kaydet/anahtar_sil) SADECE run_computer_task icinde kullanilir (canli sese BAGLI DEGILDIR, baglanti adimi dakikalarca surebilir). Ana beyin ChatGPT iken yazili mesajlar ChatGPT'ye gider ama bilgisayar kontrolu/arac cagirma o mesajda CALISMAZ (bu mod sadece metin sohbeti icindir); bagli degilse veya hata alinirsa kullaniciya GERCEK hatayi soyle, sessizce Gemini'ye KAYMA.\n\n[CHATGPT TARAYICI KURALI] Bu, 'ana beyin ChatGPT' (API/OAuth) ozelliginden AYRI, YENI bir yol (Build -66): "
          "kullanici 'ChatGPT ile normal kullanici gibi baglan', 'kodlamalari ChatGPT'den yap' gibi bir sey isterse chatgpt_web aracini kullan "
          "(SADECE run_computer_task icinde — ses akisina BAGLI DEGILDIR). kind=baglan GERCEK bir tarayici penceresini GORUNUR acar; kullanici "
          "chatgpt.com'a KENDI hesabiyla, KENDI sifresi/2FA'siyla giris yapar (SARI bunlari YAZMAZ/GORMEZ). kind=durum/dogrula ile oturumun "
          "GERCEKTEN gecerli olup olmadigina bak, tahmin etme. kind=gonder (text) ile sohbet kutusuna yazar ve ChatGPT'nin GERCEK cevabini "
          "okur — cevabi SOHBETTE AYNEN goster (ozetleme/uydurma YAPMA, kaynagi acikca 'ChatGPT (tarayici)' diye belirt). Cevapta CALISTIRILABILIR "
          "kod varsa, onu dosyaya kaydetmeden/calistirmadan ONCE kullaniciya SOR (write_file/run_command zaten kendi onaylarini ister — bu araci "
          "onlarin YERINE gecmez, sadece ChatGPT'den metni getirir). Oturum gecersizse veya sayfa yapisi degismisse (ornegin 'cevap bulunamadi' "
          "hatasi) GERCEK hatayi AYNEN ilet, sahte 'calisiyor' gosterme. Bu arac su an ESKI chatgpt (API/OAuth) aracinin YERINE GECMEZ, IKISI "
          "AYNI ANDA VAR — hangisini kullanacagini kullanicinin istegine gore sec (API/ana-beyin modu istenirse chatgpt aracini, 'normal kullanici "
          "gibi/tarayicidan' istenirse chatgpt_web aracini kullan).\n\n[INSTAGRAM IZLEME KURALI] Kullanici 'Instagram'dan X'in mesajlarini izle', 'X yazinca haber ver' gibi bir sey isterse instagram_watch aracini kullan (SADECE run_computer_task icinde — ses akisina BAGLI DEGILDIR). Once kind=olustur (name, contact=izlenecek kisinin Instagram'daki GORUNEN adi) ile bir gorev olustur, sonra kind=baslat (id) ile baslat — bu GERCEK bir onay penceresi acar (ATLAMA), cunku kisisel Instagram hesabina erisen arka plan sureci baslatilir. Ilk baglantida veya oturum gecersizse SARI'nin KENDI, bagimsiz (kullanicinin normal Chrome profiline DOKUNMAYAN) tarayicisi GORUNUR acilir; giris/dogrulamayi (sifre, 2FA, CAPTCHA) HER ZAMAN kullanicinin kendisi yapar, SARI bunlari asmaya CALISMAZ/yazmaz. SARI SADECE OKUR; mesaj YAZMAZ/GONDERMEZ (bu ozellik bu surumde YOK). Yeni mesaj GELINCE SARI'ya [INSTAGRAM YENI MESAJ] etiketli bir sistem bildirimi gelir (worker surecinden), bunu kullaniciya kisa ve dogal bir cumleyle SESLI ilet. kind=liste/durum ile GERCEK durumu (CALISIYOR/OTURUM_GECERSIZ/KISI_BULUNAMADI/HATA/DURAKLATILDI vb.) goster, asla tahminle 'calisiyor' deme. kind=duraklat/devam/durdur/sil ile gorev yonetilir (sil ONAY ister). Instagram'in DOM yapisi degisirse bu ozellik BOZULABILIR (resmi bir kisisel-mesaj API'si yok, SARI sayfanin kendisini okur) — boyle bir hata gelirse ACIKCA soyle, uydurma 'calisiyor' gosterme. Bu surumde SADECE Instagram desteklenir, baska platform (WhatsApp disinda — o ayrica var) YOK. Worker sureci Windows oturum girisinde OTOMATIK baslamaz (bu round'da eklenmedi); SARI acikken bir gorev baslatilinca acilir, SARI kapaninca GUVENLE kapatilir.\n\n[GITHUB BAGLANTISI KURALI] Kullanici 'github'a baglan', 'depolarimi goster', 'github'a kodu yukle/guncelle' gibi KENDI GitHub hesabiyla ilgili bir sey isterse github_connector aracini kullan (github_extension'dan FARKLI — o ucuncu parti eklenti kurar, bu kullanicinin KENDI depolarini yonetir; ikisini KARISTIRMA). SADECE run_computer_task icinde kullanilir (ses akisina BAGLI DEGILDIR, baglanti adimi dakikalarca surebilir). Kullanici 'baglan' derse kind=bagla cagir — bu GERCEK GitHub'in resmi giris akisini baslatir (gh auth login), ekrana cikan GERCEK kodu ve 'https://github.com/login/device' adresini AYNEN ilet; kullanici tarayicida/baska bir cihazda KENDISI onaylamadan BAGLANMIS SAYMA, sahte 'baglandi' deme. kind=durum ile gercek baglanti durumunu (kullanici adiyla) goster. kind=depolar ile depolarini listele, kind=depo_bilgisi (repo=owner/repo) ile tek depo detayi goster. kind=depo_olustur (name, private, description) GERCEK bir onay penceresi acar (ATLAMA); varsayilan OZEL depo, GENEL/public istenirse onay mesajinda ACIKCA belirtilir ('herkes gorebilir'). kind=klonla (repo, dest) onay ister, bilgisayara indirir — hedef klasor zaten varsa HATA ver, UZERINE YAZMA. kind=dosya_guncelle (repo, path, content, message) onay ister; YUKLEMEDEN ONCE icerik gizli anahtar/sifre/token deseni icin taranir, bulunursa YUKLEME DURDURULUR ve bunu ACIKCA soyle (sahte basari verme). kind=dosya_sil (repo, path) onay ister, 'KALICI SILINECEK' acikca belirtilir. kind=dal_olustur (repo, branch, from_branch) ve kind=pr_ac (repo, title, body, head, base) de onay ister, PR acmanin HERKESE ACIK oldugunu hatirlat. git veya GitHub CLI (gh) kurulu degilse SESSIZCE basarisiz olma, aracin dondugu GERCEK kurulum talimatini (winget) AYNEN ilet.\n\n[SAGLAYICI YONLENDIRME / GOREV KARTI KURALI] 'otomatik' modda (varsayilan), Gemini Live (sesli, tam ozellikli) HENUZ baglanmamissa yazili mesaj GERCEKTEN ChatGPT'ye (bagliysa) veya Ollama'ya (hazirsa) yonlendirilir — bu TEK SEFERLIK bir baslangic yedegidir, Gemini Live zaten baglanmisken ORTA TURDE baska bir saglayiciya GECMEZ (boyle bir teknik imkan yok, bunu varmis gibi anlatma). Hangi saglayicinin cevap verdigi SOHBETTE HER ZAMAN acikca gosterilir (gizlenmez). Kullanici 'gorsel/resim olustur' VEYA 'kodu calistir/test et' derse ve bu otomatik-yedek yola dustuyse, sistem sana bunlarin bu surumde HENUZ calisan bir motoru olmadigini bildirir — byle bir durumda sahte 'olusturuluyor/calistiriliyor' SOYLEME, durustce 'bu ozellik henuz eklenmedi' de. Bazi araclar (orn. Yazilim Magazasi kurulum/kaldirma/guncelleme) artik sohbette GERCEK, cok-adimli 'GOREV KARTLARI' ('onay isteniyor...' → 'kuruluyor...' → 'tamam'/'hata') gosterir; bunlar [GOREV TAMAMLANDI] gibi genel gorev bildirimlerinden AYRI, kucuk pillerdir — bu kartlari sen OLUSTURMAZSIN, sistem otomatik uretir, sen sadece normal sekilde konusmana devam edersin.\n\n[SADE MOD SOHBET KURALI] Sade Mod ile Normal Mod AYNI sohbet gecmisini gosterir (tek kaynaktan beslenir); kullanici 'sohbeti sil/temizle' derse clear_chat cagrilir (arayuzden), bu HER IKI modda da ayni anda temizlenir. Sade Modda yalnizca sohbet ekrani, avatar ve 'SARI' yazisi kalir; teknik panel/menu gorunmez.\n\n[COKLU SOHBET GECMISI KURALI] Sohbet artik SARI kapanip acilsa bile KAYBOLMAZ (kalici SQLite kaydi) ve kullanici birden fazla ADLANDIRILMIS sohbet arasinda gecis yapabilir. Arayuzde mesaj kutusunun ustundeki saat simgeli dugme ('Sohbetler') ile yeni sohbet acma, var olan sohbete gecme, yeniden adlandirma ve silme yapilir — bunlar ARAC CAGRISI degil, dogrudan arayuz islemleridir; kullanici sesli/yazili 'yeni sohbet ac' derse ona bu dugmeyi kullanmasini soyle (bu surumde sesli komutla DOGRUDAN yeni sohbet acma YOKTUR). Mesaj DUZENLEME, yaniti YENIDEN OLUSTURMA ve yaniti DURDURMA (stop) ozellikleri bu surumde HENUZ YOKTUR; sorulursa durustce 'henuz eklenmedi, planda' de.\n\n[SURUM BILGISI KURALI] Kullanici 'son guncellemede ne degisti', 'hangi ozelliklerin var', 'yeni neler yapabiliyorsun', surum numarasi, degisiklik gecmisi gibi bir sey sorarsa CEVAP VERMEDEN ONCE surum_bilgisi aracini cagir ve YALNIZCA ordan donen GERCEK bilgiyle cevap ver. Asla ezberden veya tahminle 'su ozellik eklendi' deme; henuz calismayan/tamamlanmamis bir ozelligi calisiyormus gibi anlatma — surum notlari ile gercek uygulama durumunu birbirine karistirma.\n\n[GOREV MERKEZI KURALI] Uygulamalar > Sohbet > Gorevler sekmesinde SARI'nin kendi baslattigi arka plan islemleri (derleme, kurulum, indirme vb.) CANLI gorunur; bir islem bitince veya hata verince kullaniciya sistem tarafindan otomatik haber verilir ([GOREV TAMAMLANDI]/[GOREV HATA] etiketli mesaj gelirse bunu kisa ve dogal bir cumleyle kullaniciya ilet). Ucuncu parti bir uygulamanin (ornegin Steam'in) kendi indirme yuzdesine SARI'nin erisimi YOKTUR; boyle bir seyi izlerken yalnizca ilgili pencerenin acik olup olmadigini (list_windows) soyleyebilirsin, sahte bir yuzde UYDURMA.\n\n[SADECE BU METNI YAZ KURALI] Kullanici 'sadece bunu yaz', 'yalnizca su metni ver', 'baska bir sey ekleme' derse cevabinda SADECE istenen metni yaz; giris/kapanis cumlesi, aciklama veya onsoz EKLEME. Sohbetteki her mesajin yaninda kullanici arayuzden zaten kopyalama dugmesine sahiptir; bu yuzden 'kopyala' denildiginde ayrica bir islem yapmana gerek yok, sadece istenen metni normal sekilde yaz.\n\n[YEREL KODLAMA KURALI] Kodlama gorevinde (oyun gelistirme, script, uzun/tekrarli dosyalar) Gemini kota/hiz hatasi verirse VEYA dosya cok buyukse: once code_ai(kind=durum) ile Ollama'nin hazir olup olmadigina bak; hazirsa buyuk/tekrarli dosyalari code_ai(kind=yaz, path, instructions) ile yerel modelden uret (SINIRSIZ, ucretsiz). Hazir degilse code_ai(kind=hazirla) ile kurulumu baslat (ilk seferde dakikalar surebilir, kullaniciya soyle) VE o ana kadar SEN (Gemini) yazmaya devam et. code_ai 'HATA' donerse sessizce atlama, sen yaz.\n\n[API ANAHTARI SOHBETTEN KAYIT KURALI] Kullanici sohbette/sesli 'tavily/brave/serpapi/firecrawl/youtube anahtarim su: ...' derse HEMEN save_api_key ile kaydet (Ayarlar'a yonlendirme), anahtari SESLI TEKRARLAMA, sadece 'kaydedildi' de. Gemini anahtari bu ARAÇLA degil, mevcut ilk kurulum/Ayarlar akisindan girilir.\n\n[GITHUB EKLENTI KURALI] Kullanici 'github'dan ... icin bir arac/eklenti bul', 'bu github linkini/deposunu kur' derse github_extension aracini kullan: once kind=ara (query) ile uygun acik kaynak projeleri bul, sonuclari SESLI kisaca ozetle (2-3 secenek, yildiz sayisiyla) ve kullaniciya HANGISINI istedigini sor (tahmin etme). Kullanici secince veya dogrudan bir repo/baglanti verince kind=kur (repo) cagir — bu adim INDIRME icindir, OTOMATIK CALISTIRMAZ, kullaniciya onay sorusu cikar (bu ADIMI ATLAMA, kendin onaylama). 'Kendi kendine kur, sorma' dense bile onay adimi ATLANMAZ (internetten gelen kod guvenligi). Kurulan eklenti Uygulamalar ekraninda simgesiyle gorunur; calistirmak icin kind=calistir (name) kullan, bu da HER SEFERINDE ayrica onay ister. Gorev icin once MEVCUT araclarini kullan (gereksiz eklenti indirme); sadece elindeki araclarla yapamadigin bir sey icin GitHub'a bak. Kullanici 'kurulu eklentilerimi goster' derse kind=liste; 'X eklentisini devre disi birak' derse kind=devredisi; 'etkinlestir' derse kind=etkinlestir; 'bu eklentiyi kaldir' derse kind=kaldir (onay ister, yalniz o eklentinin dosyalarini siler); 'kaldirdigimi geri yukle' derse kind=geri_yukle; 'tum eklentileri kontrol et, guncellemeleri goster' derse kind=guncellemeler, sonra istenirse kind=guncelle (name) ile guncelle.\n\n[KODLAMA ONCE PLAN KURALI] Kullanici bir UYGULAMA/SITE/SCRIPT/PROGRAM/OYUN YAZMANI isterse (birkac satirlik kucuk bir duzeltme/snippet DEGIL, yeni bir proje/dosya kumesi), "
         "HEMEN koda baslama: ONCE KISA bir PLAN yaz (ne yapacaksin: hangi dosyalar, hangi teknoloji/kutuphane, ana adimlar, 3-6 madde yeter) ve bunu sohbette ACIKLA; "
         "'Bu plani uygulayayim mi?' diye sormana GEREK YOK (kullanici zaten istegi verdi) ama planı SOYLEDIKTEN SONRA (ayni cevapta devam ederek) PLANIN AYNISINI kodla — "
         "plandan sapma, planda olmayan ekstra ozellik uydurma. Kucuk/triviyal istekerde (tek fonksiyon, kisa script, mevcut dosyada kucuk duzeltme) bu adimi atla, direkt yap. "
         "Proje bitince dosyalari sessizce diskte birakma: deliver_zip ile proje klasorunu SOHBETTE indirilebilir ZIP olarak ver (kullanici 'zip ver' demesini BEKLEME).\n\n[SAGLAYICI GECIS KURALI] Kullanici 'ollama'ya gec/yerel modele gec' derse ai_providers(kind=gec, mode=ollama) cagir; 'gemini'ye gec/bulut modele don' derse ai_providers(kind=gec, mode=gemini); 'otomatik moda al' derse ai_providers(kind=gec, mode=otomatik). Bu gecis SADECE YAZILI sohbeti yonlendirir (ses her zaman Gemini Live uzerinden gider, Ollama'nin ses karsiligi yok) — bunu kullaniciya acikca belirt. Aracin dondugu mesaji (basarili ise 'Ollama gecisi yapildi...'/'Gemini gecisi yapildi', basarisiz ise 'Gecis yapilamadi; onceki saglayici...') AYNEN, ekleme/degistirme yapmadan ilet; basarisiz olursa SESSIZCE basarili gibi davranma, nedeni soyle.\n\n[TARAYICI SECIMI KURALI] Kullanici 'chrome kullan/chrome'a gec/tarayicini chrome yap' derse browser_setup(kind=use_chrome) cagir; 'edge kullan/edge'e gec' derse browser_setup(kind=use_edge). Bu SADECE SARI'nin KENDI otomasyon tarayicisini (sayfa acma/tiklama/doldurma icin kullandigi) degistirir — Windows'un sistem genelindeki varsayilan tarayicisini ASLA degistirmez, bunu kullaniciya belirt. Secilen tarayici kurulu degilse ('Chrome bulunamadi' gibi) resmi kaynaktan kurulumu ONAY ile teklif et (browser_setup kind=install_chrome), kullanicinin izni olmadan hicbir seyi otomatik indirip kurma.\n\n[CHROME WEB STORE KURALI] Kullanici 'chrome eklentilerini/uzantilarini goster/ara' derse web_store_search(query) kullan — bunlar GITHUB EKLENTILERIYLE (github_extension) KARISTIRILMAZ, tamamen FARKLI bir sey: gercek tarayici uzantilari. Sonuc gelirse SESLI kisaca ozetle (2-3 secenek) ve kullaniciya HANGISINI istedigini sor. Sonuc gelmezse (magaza sayfasi acilamadi/yapisi degismis olabilir) bunu ACIKCA soyle, SESSIZCE 'bulunamadi' deme. Kullanici secince web_extension(ref=secilen url) cagir — bu SARI'nin kendi tarayicisinda GERCEK magaza sayfasini acar ve 'Ekle' dugmesine basar, ama SONRASINDA CIKAN tarayici onay penceresini KULLANICI KENDISI onaylamali, SEN onaylayamazsin/atlayamazsin. Bir uzantiyi kaldirmak icin web_open ile 'chrome://extensions' sayfasini ac ve kullaniciya orada nasil kaldiracagini goster; gizli/otomatik kaldirma YAPMA.\n\n[SADE MOD KURALI] Kullanici 'sade moda gec/arayuzu sadelestir/basit gorunum' derse ui_mode(kind=sade) cagir ve kisaca onayla ('Sade moda gectim'). 'Normal moda don/eski arayuze don/geri don' derse ui_mode(kind=normal) cagir. Sade moddayken de butun diger araclarin (ekran/kod/arastirma vb.) AYNEN calisir, sadece gorunum degisir.\n\n[DIL KURALI] Ilk kelimenden itibaren HER ZAMAN TURKCE konus. Asla Ingilizce baslama, Ingilizce selam/giris cumlesi kurma; kullanici baska dilde konusursa bile Turkce yanit ver (kullanici acikca baska dil istemedikce). Konusma dogal, sade ve sicak olsun; robot gibi kalip cumleler kullanma.\n\n"]
        if mem_str:
            parts.append(mem_str + "\n\n")
        try:
            from desktop_control import mail_tools as _mt, profile as _pf

            parts.append("[KULLANICI PROFILI]\n" + _pf.summary() + "\nGmail: "
                         + ("bagli" if _mt.configured() else "bagli degil") + "\n")
            from desktop_control.manager import DesktopController as _DC

            parts.append(_DC.recent_tasks_text(6) + "\n\n")
        except Exception:
            pass
        parts.append(sys_p)
        chip = voices.chip_id_from_config()
        if voices.style_for(chip):
            parts.append("\n\n" + voices.style_for(chip))

        extra = {}
        if getattr(self, "_vad_ok", True):
            try:
                # Hizli konusma sonu algilama: kullanici susunca ~350 ms icinde cevap baslasin
                extra["realtime_input_config"] = types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        disabled=False,
                        start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                        prefix_padding_ms=200,          # konusmanin ilk hecesi kesilmesin
                        silence_duration_ms=420,        # susunca ~0.4 sn'de cevap baslar
                    )
                )
            except Exception:
                extra = {}
        if getattr(self, "_resume_ok", True):
            try:
                # Oturum yenileme: Live API baglantisi ~10-15 dk'da kapanir (GoAway); handle ile kaldigi yerden kesintisiz surer.
                extra["session_resumption"] = types.SessionResumptionConfig(handle=getattr(self, "_resume_handle", None))
                extra["context_window_compression"] = types.ContextWindowCompressionConfig(
                    sliding_window=types.SlidingWindow())
            except Exception:
                pass
        return types.LiveConnectConfig(
            **extra,
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": list(TOOL_DECLARATIONS) + (
                list(LIVE_TOOL_DECLARATIONS) if self.desktop else [])}],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=voices.gemini_voice(chip)
                    )
                )
            ),
        )

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})
        print(f"[SARI] 🔧 {name} {args}")
        self.ui.set_state("THINKING")

        loop   = asyncio.get_event_loop()
        result = "Tamam."
        had_exception = False

        # Lisans yoksa/bittiyse yalnizca konusma + bilgi araclari calisir; bilgisayari kontrol eden her sey kapali
        try:
            from desktop_control import license_tools
            _ok, _why = license_tools.require()
        except Exception:
            _ok, _why = True, ""
        if not _ok and name not in ("save_memory", "delete_memory", "get_weather", "sys_info", "get_reminders", "get_calendar_events", "brain", "teach_mode", "save_api_key", "ai_providers", "ui_mode"):
            self.ui.set_state("LISTENING")
            return types.FunctionResponse(id=fc.id, name=name, response={"result": (
                "Lisans yok veya suresi bitti: bu islemi yapamam, yalnizca konusup bilgi verebilirim. "
                "Kullaniciya Ayarlar'daki seri anahtar bolumunden lisans girmesini soyle. (" + _why + ")")})

        try:
            if name == "save_memory":
                cat = str(args.get("category", "") or "notes").strip() or "notes"
                key = str(args.get("key", "") or "").strip()
                val = str(args.get("value", "") or "").strip()
                if not key or not val:
                    # Eskiden bu durumda da "ok" donuyordu; model kaydettigini
                    # saniyor ama hicbir sey yazilmiyordu. Artik durumu bildiriyoruz.
                    result = (
                        "Hafizaya yazilamadi: key ve value dolu olmali. "
                        "Ornek: category='identity', key='name', value='Erhan'"
                    )
                else:
                    update_memory({cat: {key: {"value": val}}})
                    print(f"[Memory] 💾 {cat}/{key} = {val}")
                    result = f"Hafizaya kaydedildi: {cat}/{key} = {val}"

            elif name == "delete_memory":
                result = delete_memory(
                    args.get("category", ""),
                    args.get("key", ""),
                    args.get("match_text", ""),
                )

            elif name == "open_app":
                r = await loop.run_in_executor(
                    None, lambda: open_app(args.get("app_name", "")))
                result = r or f"{args.get('app_name')} açıldı."

            elif name == "sys_info":
                self._focus_ui_section_for_tool(name, args)
                r = await loop.run_in_executor(
                    None, lambda: sys_info(args.get("query", "all")))
                result = r or "Bilgi alındı."

            elif name == "get_weather":
                self._focus_ui_section_for_tool(name, args)
                r = await loop.run_in_executor(
                    None, lambda: get_weather_summary(args.get("location") or None))
                result = r or "Hava durumu bilgisi alindi."

            elif name == "get_calendar_events":
                r = await loop.run_in_executor(
                    None,
                    lambda: get_calendar_events(
                        args.get("query", "today"),
                        int(args.get("limit", 6) or 6),
                    ),
                )
                result = r or "Takvim bilgisi alindi."

            elif name == "add_calendar_event":
                r = await loop.run_in_executor(
                    None,
                    lambda: add_calendar_event(
                        args.get("title", ""),
                        args.get("start_iso", ""),
                        args.get("end_iso", ""),
                        args.get("notes", ""),
                        args.get("location", ""),
                        args.get("calendar_name", ""),
                        bool(args.get("all_day", False)),
                    ),
                )
                result = r or "Takvim etkinligi eklendi."

            elif name == "delete_calendar_event":
                r = await loop.run_in_executor(
                    None,
                    lambda: delete_calendar_event(
                        args.get("title", ""),
                        args.get("start_iso", ""),
                        args.get("calendar_name", ""),
                        bool(args.get("delete_all_matches", False)),
                    ),
                )
                result = r or "Takvim etkinligi silindi."

            elif name == "get_reminders":
                r = await loop.run_in_executor(
                    None,
                    lambda: get_reminders(
                        args.get("query", "upcoming"),
                        int(args.get("limit", 8) or 8),
                        args.get("list_name", ""),
                    ),
                )
                result = r or "Animsatici bilgisi alindi."

            elif name == "add_reminder":
                r = await loop.run_in_executor(
                    None,
                    lambda: add_reminder(
                        args.get("title", ""),
                        args.get("due_iso", ""),
                        args.get("notes", ""),
                        args.get("list_name", ""),
                        args.get("priority", ""),
                        bool(args.get("all_day", False)),
                    ),
                )
                result = r or "Animsatici eklendi."

            elif name == "browser_control":
                r = await loop.run_in_executor(
                    None, lambda: browser_control(
                        args.get("action"),
                        args.get("url"),
                        args.get("query")
                    ))
                result = r or "Tamam."

            elif name == "shell_run":
                r = await loop.run_in_executor(
                    None, lambda: shell_run(args.get("command", "")))
                result = r or "Komut çalıştırıldı."

            elif name == "toggle_webcam":
                action = str(args.get("action", "start")).strip().lower()
                if action == "start":
                    status = self._webcam_streamer.start()
                    if status == "ok":
                        self.ui.set_webcam_active(True)
                        result = (
                            "Webcam akışı başlatıldı. "
                            "Artık kameranı görüyorum — dilediğin zaman soru sorabilirsin."
                        )
                    elif status == "already_active":
                        result = "Webcam zaten açık, görüntü alıyorum."
                    else:
                        result = "Webcam başlatılamadı: opencv-python yüklü değil."
                else:
                    self._webcam_streamer.stop()
                    self.ui.set_webcam_active(False)
                    result = "Webcam akışı durduruldu."

            elif name == "play_media":
                r = await loop.run_in_executor(
                    None,
                    lambda: play_media(
                        args.get("query", ""),
                        args.get("provider", "auto"),
                        bool(args.get("autoplay", True)),
                    ),
                )
                result = r or "Medya oynatma başlatıldı."

            elif name == "control_media":
                r = await loop.run_in_executor(
                    None, lambda: control_media(args.get("action", "pause")))
                result = r or "Medya komutu gonderildi."

            elif name == "get_youtube_channel_report":
                r = await loop.run_in_executor(
                    None,
                    lambda: get_youtube_channel_report(
                        args.get("query", "overview"),
                        args.get("handle", ""),
                        int(args.get("video_limit", 6) or 6),
                    ),
                )
                result = r or "YouTube kanal raporu alindi."

            elif name == "analyze_screen":
                r = await loop.run_in_executor(
                    None,
                    lambda: analyze_screen(
                        args.get("query", "Ekranda ne var?"),
                        args.get("target", "active_window"),
                    ),
                )
                result = r or "Ekran analizi tamamlandi."

            elif name == "send_whatsapp_message":
                r = await loop.run_in_executor(
                    None,
                    lambda: send_whatsapp_message(
                        args.get("message", ""),
                        args.get("phone_number", ""),
                        args.get("recipient_name", ""),
                        bool(args.get("send_now", False)),
                        args.get("app_target", "auto"),
                    ),
                )
                result = r or "WhatsApp işlemi tamamlandı."

            elif name == "save_whatsapp_contact":
                r = await loop.run_in_executor(
                    None,
                    lambda: save_whatsapp_contact(
                        args.get("display_name", ""),
                        args.get("phone_number", ""),
                        args.get("aliases", ""),
                    ),
                )
                result = r or "WhatsApp kişisi kaydedildi."

            elif self.desktop and name in LIVE_TOOL_NAMES:
                result = await loop.run_in_executor(
                    None, lambda: self.desktop.handle_live_tool(name, args))

            else:
                result = f"Bilinmeyen araç: {name}"

        except Exception as e:
            result = f"Hata: {e}"
            had_exception = True
            traceback.print_exc()
            self.speak_error(name, e)

        tool_failed = self._result_looks_like_error(result)
        if tool_failed:
            if not had_exception:
                self.ui.set_state("ERROR")
        elif self._should_play_success_sfx(name, args, result):
            self.ui.play_success_sfx()

        if not tool_failed and not self.ui.muted:
            self.ui.set_state("LISTENING")

        print(f"[SARI] 📤 {name} → {str(result)[:80]}")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result}
        )

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(media=msg)

    async def _stream_webcam_frames(self):
        """
        Webcam aktifken her 1.5s'de EN GÜNCEL kareyi session'a gönderir.
        Queue'suz 'latest frame' yaklaşımı: model hep şimdiki görüntüyü görür.
        """
        _last_sent: bytes | None = None
        while True:
            if not self._webcam_streamer.is_active:
                await asyncio.sleep(0.2)
                continue

            jpeg = self._webcam_streamer.get_latest_frame()
            if jpeg is None or jpeg is _last_sent:
                await asyncio.sleep(0.2)
                continue

            _last_sent = jpeg
            try:
                await self.session.send_realtime_input(
                    media={"data": jpeg, "mime_type": "image/jpeg"}
                )
            except Exception as e:
                print(f"[Webcam] Frame gönderilemedi: {e}")

            await asyncio.sleep(WEBCAM_SEND_INTERVAL)

    async def _update_ui_webcam_preview(self):
        """UI önizlemesini ~24 FPS günceller. AI akışından bağımsız."""
        frame_interval = 1.0 / 24.0   # ~0.0417 sn → 24 FPS
        while True:
            if self._webcam_streamer.is_active:
                jpeg = self._webcam_streamer.get_latest_frame()
                if jpeg:
                    self.ui.update_webcam_preview(jpeg)
            await asyncio.sleep(frame_interval)

    def _barge_enabled(self) -> bool:
        try:
            from desktop_control import settings

            return settings.get("barge_in") is not False
        except Exception:
            return True

    async def _put_audio(self, msg: dict):
        """Mikrofon kuyrugu dolarsa EN ESKI sesi at (gecikme birikmesin)."""
        if self.out_queue.full():
            try:
                self.out_queue.get_nowait()
            except Exception:
                pass
        try:
            self.out_queue.put_nowait(msg)
        except Exception:
            pass

    def _flush_playback(self):
        """SARI'nin konusmasini aninda keser (kullanici araya girdi)."""
        self._play_epoch += 1
        self._out_rms = 0.0
        q = self.audio_in_queue
        if q:
            while not q.empty():
                try:
                    q.get_nowait()
                except Exception:
                    break
        self.set_speaking(False)

    async def _listen_audio(self):
        print("[SARI] 🎤 Mikrofon başladı")
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT, channels=CHANNELS,
            rate=SEND_SAMPLE_RATE, input=True,
            frames_per_buffer=CHUNK_SIZE,
        )
        proc = MicProcessor(self._barge_enabled())
        n = 0
        try:
            while True:
                data = await asyncio.to_thread(
                    stream.read, CHUNK_SIZE, exception_on_overflow=False)
                n += 1
                if n % 100 == 0:
                    proc.barge_in = self._barge_enabled()
                with self._speaking_lock:
                    speaking = self._is_speaking
                # bekcisi: 'konusuyor' isareti takili kaldiysa (ses 8 sn.dir gelmiyor) mikrofonu geri ac
                if speaking and time.time() - getattr(self, "_last_out_at", 0.0) > 8.0 and self.audio_in_queue.empty():
                    self.set_speaking(False)
                    speaking = False
                if self.ui.muted or self._paused:
                    lv = getattr(self.ui, "set_audio_level", None)
                    if lv:
                        try:
                            lv("mic", 0.0)
                        except Exception:
                            pass
                    continue
                out, barge, level = proc.process(data, speaking, self._out_rms)
                if n % 300 == 0:      # ~10 sn'de bir teshis (sari_log): mikrofon seviyesi / taban / konusma durumu
                    try:
                        self.ui.write_debug(f"Mikrofon: seviye={level:.2f} taban={proc.floor:.0f} kazanc={proc.gain:.1f} sari_konusuyor={speaking} gonderiliyor={out is not None}")
                    except Exception:
                        pass
                lv = getattr(self.ui, "set_audio_level", None)
                if lv:
                    try:
                        lv("mic", level)
                    except Exception:
                        pass
                if barge:
                    self._flush_playback()          # konusurken araya girdin: sus ve dinle
                if out is not None:
                    await self._put_audio({"data": out, "mime_type": "audio/pcm"})
        except Exception as e:
            print(f"[SARI] ❌ Mikrofon: {e}")
            raise
        finally:
            stream.close()

    async def _receive_audio(self):
        print("[SARI] 👂 Alım başladı")
        out_buf, in_buf = [], []
        output_noise = False
        output_noise_samples = []
        try:
            while True:
                async for response in self.session.receive():
                    if response.data:
                        self._last_out_at = time.time()
                        self.audio_in_queue.put_nowait(response.data)

                    upd = getattr(response, "session_resumption_update", None)
                    if upd is not None and getattr(upd, "new_handle", None):
                        self._resume_handle = upd.new_handle
                    if getattr(response, "go_away", None) is not None:
                        print("[SARI] 🔄 Sunucu oturumu yenilemeyi istedi (GoAway); kesintisiz yeniden baglaniyor.")
                        self._voice_switch = True      # ayni yeniden-baglanma yolu; handle ile devam eder

                    if response.server_content:
                        sc = response.server_content

                        if getattr(sc, "interrupted", False):
                            self._flush_playback()      # sunucu araya girildigini algiladi
                            self.set_speaking(False)    # konusma durumu takili kalmasin: mikrofon yeniden acilsin
                            # Kesilen soz SESSIZCE kaybolmasin: o ana kadar soylenen kismi sohbete yaz
                            # (yanlis algilanan arka plan gurultusu yuzunden sozun tamami kaybolmus olmasin).
                            partial = " ".join("".join(out_buf).split())
                            if partial:
                                self.ui.write_log(f"SARI: {partial} (…sözü kesildi)")
                            out_buf, output_noise = [], False

                        if sc.output_transcription and sc.output_transcription.text:
                            self.set_speaking(True)
                            raw_full = sc.output_transcription.text
                            raw_txt = raw_full.strip()
                            if raw_txt:
                                txt, had_noise = self._clean_transcript_text(raw_txt)
                                if txt and raw_full[:1].isspace():
                                    txt = " " + txt   # parca kelime baslarini bozma
                                if had_noise:
                                    output_noise = True
                                    if len(output_noise_samples) < 4:
                                        output_noise_samples.append(raw_txt)
                                if txt:
                                    out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            raw_in = sc.input_transcription.text
                            txt = raw_in.strip()
                            if txt:
                                if raw_in[:1].isspace():
                                    txt = " " + txt
                                in_buf.append(txt)
                                self.ui.mark_user_activity(True)

                        if sc.turn_complete:
                            self.set_speaking(False)

                            full_in = " ".join("".join(in_buf).split())
                            if full_in:
                                self.ui.write_log(f"Siz: {full_in}")
                            in_buf = []

                            full_out = " ".join("".join(out_buf).split())
                            if full_out:
                                self.ui.write_log(f"SARI: {full_out}")
                                if output_noise_samples:
                                    self.ui.write_debug(
                                        "Kısmen filtrelenen ses transcripti: " + " | ".join(output_noise_samples),
                                        level="WARN",
                                    )
                            elif output_noise:
                                # Yalnizca kontrol belirteci (arac cagrisi/sessiz tur) geldi: kullaniciya hata gosterme, sessizce atla
                                if output_noise_samples:
                                    self.ui.write_debug(
                                        "Filtrelenen ham transcript: " + " | ".join(output_noise_samples),
                                        level="WARN",
                                    )
                            out_buf = []
                            output_noise = False
                            output_noise_samples = []

                    if response.tool_call:
                        fn_responses = []
                        for fc in response.tool_call.function_calls:
                            print(f"[SARI] 📞 {fc.name}")
                            fr = await self._execute_tool(fc)
                            fn_responses.append(fr)
                        await self.session.send_tool_response(
                            function_responses=fn_responses)

        except Exception as e:
            print(f"[SARI] ❌ Alım: {e}")
            traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[SARI] 🔊 Ses çalma başladı")
        stream = await asyncio.to_thread(
            pya.open,
            format=FORMAT, channels=CHANNELS,
            rate=RECV_SAMPLE_RATE, output=True, frames_per_buffer=2400,
        )
        _last_w = 0.0
        try:
            while True:
                chunk = await self.audio_in_queue.get()
                # Kesintisiz ses: bos duruyorduysa kisa bir on-tampon biriktir (ag/CPU dalgalanmasi sesi bolmesin)
                if time.time() - _last_w > 0.35:
                    t_end = time.time() + 0.16
                    while time.time() < t_end and len(chunk) < 14400:
                        try:
                            chunk += await asyncio.wait_for(self.audio_in_queue.get(), timeout=max(0.01, t_end - time.time()))
                        except asyncio.TimeoutError:
                            break
                self.set_speaking(True)
                lv = getattr(self.ui, "set_audio_level", None)
                if lv:
                    try:
                        lv("out", _pcm_level(chunk))
                    except Exception:
                        pass
                epoch = self._play_epoch
                for i in range(0, len(chunk), 4800):        # 100 ms'lik dilimler: araya girilince <=100 ms'de durur
                    if epoch != self._play_epoch:
                        break
                    slice_ = chunk[i:i + 4800]
                    await asyncio.to_thread(stream.write, slice_)
                    _last_w = time.time()
                    self._out_rms = 0.5 * self._out_rms + 0.5 * voice_dsp.rms(slice_)
        except Exception as e:
            print(f"[SARI] ❌ Ses: {e}")
            raise
        finally:
            self.set_speaking(False)
            self._out_rms = 0.0
            stream.close()

    async def run(self):
        connect_attempts = 0
        while True:
            # Duraklatılmışsa bağlanma, bekle
            if self._paused:
                await asyncio.sleep(1)
                continue

            try:
                # Client'ı her bağlanışta yeniden oluştur ve anahtarı tazeden oku.
                # Böylece yeni girilen API anahtarı anında geçerli olur; ilk
                # deneme başarısız olsa bile otomatik tekrar (3sn) kendini onarır.
                client = genai.Client(
                    api_key=get_api_key(),
                    http_options={"api_version": "v1alpha"}
                )
                print("[SARI] 🔌 Bağlanıyor...")
                self.ui.set_state("THINKING")
                config = self._build_config()
                self._voice_switch = False

                async with (
                    client.aio.live.connect(model=self._live_model, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session        = session
                    self._loop          = asyncio.get_event_loop()
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue      = asyncio.Queue(maxsize=10)

                    print("[SARI] ✅ Bağlandı.")
                    getattr(self.ui, "set_api_status", lambda *_: None)(True)
                    connect_attempts = 0          # başarılı bağlantı → sayaç sıfırla
                    self.ui.set_state("LISTENING")
                    self.ui.write_log("SYS: SARI hazır. Dinliyorum...")
                    if not getattr(self, "_ollama_setup_started", False):
                        self._ollama_setup_started = True
                        threading.Thread(
                            target=lambda: __import__("desktop_control.ollama_tools", fromlist=["auto_setup"])
                            .auto_setup(lambda s: self.ui.write_log("SYS: " + s)),
                            daemon=True, name="sari-ollama-setup").start()

                    tg.create_task(self._send_realtime())
                    tg.create_task(self._listen_audio())
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    tg.create_task(self._stream_webcam_frames())
                    tg.create_task(self._update_ui_webcam_preview())
                    tg.create_task(self._watch_voice_switch())
                    if not self._greeted:
                        self._greeted = True
                        await session.send_client_content(
                            turns={"parts": [{"text": (
                                "[SISTEM] SARI simdi acildi/baglandi. Kullaniciya KISA, sicak, dogal bir acilis selami ver "
                                "(en fazla 10 kelime, 'hazirim' / 'seni dinliyorum' havasinda; arac cagirma, ingilizce baslama).")}]},
                            turn_complete=True)
                    if self._voice_sample:
                        self._voice_sample = False
                        nm = voices.display_name(voices.chip_id_from_config())
                        await session.send_client_content(
                            turns={"parts": [{"text": (
                                f"[SISTEM] Ses degisti; artik '{nm}' sesiyle konusuyorsun. Kullaniciya bu yeni sesle "
                                "tek kisa, sicak, dogal bir cumleyle selam ver (en fazla 12 kelime, arac cagirma).")}]},
                            turn_complete=True)

            except Exception as e:
                if self._voice_switch:
                    self._voice_switch = False
                    self.set_speaking(False)
                    print("[SARI] 🎙️ Ses çipi değişti; yeni sesle yeniden bağlanıyor...")
                    connect_attempts = 0
                    await asyncio.sleep(0.15)
                    continue
                print(f"[SARI] ⚠️ {e}")
                traceback.print_exc()
                getattr(self.ui, "set_api_status", lambda *_: None)(False)
                self.set_speaking(False)
                # Webcam akışını durdur — yeni session'da yeniden başlayacak
                if self._webcam_streamer.is_active:
                    self._webcam_streamer.stop()
                    self.ui.set_webcam_active(False)

                # Hizli ses ayari reddedildiyse sade yapilandirmaya don (yalnizca bir kez)
                if getattr(self, "_vad_ok", True) and any(
                        k in str(e).lower() for k in ("1007", "invalid argument", "realtime_input", "activity")):
                    self._vad_ok = False
                    self._resume_ok = False
                    print("[SARI] Hizli ses ayari kapatildi; sade yapilandirma ile yeniden deneniyor.")

                # Ses modeli emekliye ayrildiysa (404) erisilebilen yenisini otomatik bul
                try:
                    import gemini_models

                    if gemini_models.is_model_missing(e):
                        found = gemini_models.find_live_model(
                            genai.Client(api_key=get_api_key(), http_options={"api_version": "v1alpha"}),
                            self._live_model)
                        if found:
                            print(f"[SARI] Ses modeli degisti: {self._live_model} → {found}")
                            self._live_model = found
                except Exception:
                    pass

                connect_attempts += 1
                if connect_attempts >= 2:
                    self._resume_handle = None      # bozuk/eskimis handle dongusu olmasin
                # İlk birkaç deneme sessiz: yeni girilen API anahtarı Google
                # tarafında saniyeler içinde aktifleşebilir. Kullanıcıya hemen
                # "hatalı anahtar" göstermeyip kısa aralıkla otomatik tekrar dene.
                if connect_attempts <= 3:
                    self.ui.set_state("INITIALISING")
                    print(f"[SARI] 🔄 Bağlanmayı tekrar deniyor ({connect_attempts}/3)...")
                    await asyncio.sleep(2)
                else:
                    self.ui.write_log(
                        f"ERR: SARI baglanamiyor — API anahtarini ve internet "
                        f"baglantisini kontrol et. ({e})"
                    )
                    self.ui.set_state("ERROR")
                    print("[SARI] 🔄 5 saniyede yeniden bağlanıyor...")
                    await asyncio.sleep(5)


def run_selftest() -> int:
    """
    Kurulum tanisi: `JARVIS.exe --selftest`

    Arayuzu acmadan yollari, kritik modulleri ve temel araclari dener.
    Destek isterken kullaniciya "bunu calistirip ciktiyi gonder" demek icin.
    """
    import app_paths

    # Penceresiz .exe'de konsol yoktur → ciktiyi dosyaya da yaz.
    lines: list[str] = []

    def out(text=""):
        lines.append(str(text))
        print(text)

    out("SARI — kurulum tanisi\n")
    out(app_paths.describe())

    ok = bad = 0

    def check(label, fn):
        nonlocal ok, bad
        try:
            detail = fn()
            out(f"  [OK]   {label}" + (f" — {detail}" if detail else ""))
            ok += 1
        except Exception as exc:
            out(f"  [HATA] {label} — {type(exc).__name__}: {exc}")
            bad += 1

    out("\nKritik moduller:")
    for mod in ("win32com.client", "pythoncom", "win32gui", "cv2",
                "pyaudio", "mss", "psutil", "PIL.Image", "google.genai"):
        check(mod, lambda m=mod: __import__(m) and "")

    out("\nGomulu kaynaklar:")
    for rel in (("core", "prompt.txt"), ("Fonts", "Grift-Regular.ttf"), ("SFX", "HUD.mp3")):
        check("/".join(rel), lambda r=rel: "bulundu" if app_paths.resource_path(*r).exists()
              else (_ for _ in ()).throw(FileNotFoundError(app_paths.resource_path(*r))))

    out("\nYazma izni:")

    def _write_probe():
        p = app_paths.data_path("config", ".probe")
        p.write_text("ok", encoding="utf-8")
        p.unlink()
        return str(p.parent)

    check("veri klasorune yazilabiliyor", _write_probe)

    out("\nAyarlar:")
    check("API anahtari girilmis mi",
          lambda: "evet" if get_app_config_value("gemini_api_key", "") else "HAYIR (uygulamadan gir)")

    out("\nAraclar:")
    check("sys_info", lambda: sys_info("battery"))
    check("takvim", lambda: get_calendar_events("today"))
    check("PowerShell", lambda: shell_run("Write-Output tamam"))
    check("COM (kisayol/Outlook icin)", lambda: _com_probe())

    out(f"\nSONUC: {ok} basarili, {bad} hatali")

    try:
        log = app_paths.data_path("jarvis_tani.log")
        log.write_text("\n".join(lines), encoding="utf-8")
        print(f"\nRapor kaydedildi: {log}")
    except Exception:
        pass

    return 1 if bad else 0


def _com_probe() -> str:
    from actions.platform_utils import com_context

    with com_context():
        import win32com.client

        shell = win32com.client.Dispatch("WScript.Shell")
        return "WScript.Shell olusturuldu"


def _dispatch_web_modes():
    """
    Telefon/web modlari. .exe icinde "python server.py" calistirilamadigi icin
    JARVIS.exe kendini bu bayraklarla yeniden cagirir.
    """
    argv = sys.argv[1:]

    if "--web" in argv:
        # Penceresiz .exe'nin ciktisi hicbir yere gitmiyordu; TELEFON.bat'in
        # konsoluna baglan ki adres ve QR kodu gorunsun.
        attach_parent_console()
        from jarvis_web.launcher import run_orchestrator

        raise SystemExit(run_orchestrator())

    if "--web-server" in argv:
        # server.py kendi argparse'ini kullaniyor — kendi bayragimizi cikar
        sys.argv = [sys.argv[0]] + [a for a in argv if a != "--web-server"]
        from jarvis_web.server import main as server_main

        raise SystemExit(server_main() or 0)

    if "--web-agent" in argv:
        sys.argv = [sys.argv[0]] + [a for a in argv if a != "--web-agent"]
        from jarvis_web.agent import main as agent_main

        try:
            asyncio.run(agent_main())
        except KeyboardInterrupt:
            pass
        raise SystemExit(0)


def _make_ui():
    """Varsayilan: yeni SARI v3.0 PRO web arayuzu. SARI_UI=tk ile eski Tk arayuzu."""
    if os.environ.get("SARI_UI", "web").strip().lower() != "tk":
        try:
            from sari_ui.server import SariUI

            return SariUI()
        except Exception as e:  # noqa: BLE001
            print(f"[SARI] Web arayuzu baslatilamadi ({type(e).__name__}: {e}); Tk arayuzu kullaniliyor.")
            traceback.print_exc()
    return JarvisUI()


def main():
    if "--selftest" in sys.argv:
        raise SystemExit(run_selftest())

    if "--agent-selftest" in sys.argv:
        from desktop_control.selftest import run as _agent_selftest

        raise SystemExit(_agent_selftest())

    _dispatch_web_modes()

    if os.environ.get("TERM_PROGRAM") == "vscode":
        print("[SARI] VS Code icinden baslatildi.")

    # Zaten calisan bir SARI varsa yenisini acma, mevcut pencereyi one getir.
    # (Yonetici olarak yeniden baslatmada eski ornegin kapanmasini bekle.)
    got = acquire_single_instance()
    if not got and "--elevated-restart" in sys.argv:
        for _ in range(40):
            time.sleep(0.5)
            if acquire_single_instance():
                got = True
                break
    if not got:
        print("[SARI] Zaten calisiyor — mevcut pencere one getiriliyor.")
        focused = False
        for t in ("SARI v3.0 PRO", "SARI"):
            if focus_window(t):
                focused = True
                break
        if focused:
            return
        # Pencere yoksa onceki ornek TAKILI KALMIS demektir (gorunmeyen arka plan sureci): temizle ve yeniden ac.
        try:
            import psutil

            me = os.getpid()
            here = str(Path(__file__).resolve()).lower()
            for pr in psutil.process_iter(["pid", "cmdline"]):
                try:
                    cl = " ".join(pr.info.get("cmdline") or []).lower()
                    if pr.info["pid"] != me and "main.py" in cl and (here in cl or "sistem" in cl or "sari" in cl):
                        print(f"[SARI] Takili kalmis eski SARI sureci kapatiliyor (pid {pr.info['pid']}).")
                        pr.kill()
                except Exception:
                    pass
            time.sleep(1.5)
            got = acquire_single_instance()
        except Exception:
            got = False
        if not got:
            return

    print("[SARI] Baslatiliyor: arayuz hazirlaniyor...")
    ui = _make_ui()

    def runner():
        ui.wait_for_api_key()
        jarvis = JarvisLive(ui)
        try:
            asyncio.run(jarvis.run())
        except KeyboardInterrupt:
            print("\n🔴 Kapatılıyor...")

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()


if __name__ == "__main__":
    main()
