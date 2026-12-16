"""
Uyandirma kelimesi (wake-word) dinleyicisi -- varsayilan olarak "eroai" kelimesini
duyunca tetiklenir. Bulut tabanli konusma tanima kullanir (internet baglantisi gerekir,
API anahtari GEREKMEZ -- SpeechRecognition'in ucretsiz Google Web Speech ucu).

Build -76: JARVIS V3 acik kaynak projesinden EROAI'ye uyarlandi (kullanici istegiyle).
Tamamen opsiyonel ve VARSAYILAN OLARAK KAPALI -- Ayarlar'dan acilir (bkz. desktop_control/settings.py
"wake_word_enabled"). Acildiginda KENDI mikrofon akisini kullanir; bu, EROAI'nin ana Gemini
Live ses akisindan AYRI bir akistir (ayni mikrofonu paylasirlar). Cogu Windows sisteminde
(WASAPI paylasimli mod) bu sorunsuz calisir, ama gercek donanimda test edilemedi (sandbox
kisitlamasi) -- ses cakismasi/gecikme yasanirsa Ayarlar'dan kapatilabilir.

Tamamen yerel calistirmak icin farkli bir motorla degistirilebilir.
"""
import threading

try:
    import speech_recognition as sr
    _SR_OK = True
except Exception:  # noqa: BLE001 -- paket kurulu degilse ozellik sessizce kapali kalir
    sr = None
    _SR_OK = False

DEFAULT_WAKE_WORD = "eroai"


class WakeWordListener:
    """
    Arka planda sürekli mikrofonu dinler.
    Uyandirma kelimesi duyulunca, sonrasındaki konuşmayı yakalar
    ve on_wake(text) callback'ini çağırır (EROAI'nin normal metin-komut
    islem hattina -- JarvisLive._on_text_command -- yonlendirilir).
    """

    def __init__(self, on_wake, ui, wake_word: str = DEFAULT_WAKE_WORD):
        self.on_wake = on_wake
        self.ui = ui
        self.wake_word = (wake_word or DEFAULT_WAKE_WORD).strip().lower()
        self._thread = None
        self._running = False
        self.recognizer = None
        if _SR_OK:
            self.recognizer = sr.Recognizer()
            self.recognizer.energy_threshold = 300
            self.recognizer.dynamic_energy_threshold = True

    @staticmethod
    def available() -> bool:
        return _SR_OK

    def start(self):
        if not _SR_OK:
            try:
                self.ui.write_log(
                    "SYS: Uyandirma kelimesi ozelligi icin 'SpeechRecognition'/'pyaudio' "
                    "paketleri kurulu degil; ozellik kapali kaldi."
                )
            except Exception:
                pass
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="eroai-wakeword")
        self._thread.start()
        print(f"[WakeWord] Dinleniyor... '{self.wake_word}' diyerek başlatın.")

    def stop(self):
        self._running = False

    def _loop(self):
        import time

        while self._running:
            # Ana Gemini Live akisi zaten aktif/dinliyorken (mikrofon susturulu DEGILken)
            # bu akis mikrofonu ACMAZ -- iki akis ayni anda ayni cihazi tutmaya calismaz.
            # Sadece EROAI SUSTURULMUSKEN (ui.muted) mikrofonu kisa sureligine acip
            # uyandirma kelimesini dinler.
            if not getattr(self.ui, "muted", False):
                time.sleep(0.3)
                continue
            try:
                with sr.Microphone() as source:
                    try:
                        self.recognizer.adjust_for_ambient_noise(source, duration=0.3)
                    except Exception:
                        pass
                    try:
                        audio = self.recognizer.listen(source, timeout=5, phrase_time_limit=4)
                    except sr.WaitTimeoutError:
                        continue
            except Exception as e:  # noqa: BLE001 -- mikrofon acilamadi (cihaz yok/mesgul)
                try:
                    self.ui.write_log(f"ERR: Uyandirma kelimesi mikrofonu acilamadi: {e}")
                except Exception:
                    pass
                time.sleep(2.0)
                continue
            try:
                text = self.recognizer.recognize_google(audio, language="tr-TR").lower()
                print(f"[WakeWord] Duyuldu: {text}")
                if self.wake_word in text:
                    after = text.split(self.wake_word, 1)[-1].strip()
                    if len(after) > 3:
                        self.on_wake(after)
                    else:
                        try:
                            self.ui.write_log("SYS: Evet?")
                            self.ui.set_state("LISTENING")
                        except Exception:
                            pass
                        try:
                            with sr.Microphone() as source2:
                                audio2 = self.recognizer.listen(source2, timeout=6, phrase_time_limit=8)
                            cmd = self.recognizer.recognize_google(audio2, language="tr-TR")
                            if cmd.strip():
                                self.on_wake(cmd.strip())
                        except (sr.WaitTimeoutError, sr.UnknownValueError):
                            pass
            except sr.UnknownValueError:
                pass
            except Exception as e:  # noqa: BLE001
                print(f"[WakeWord] Hata: {e}")
