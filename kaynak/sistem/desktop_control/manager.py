"""
DesktopController: sesli Gemini (Live) oturumu ile Desktop Control Engine arasindaki kopru.

  * Gorevi arka plan is parcaciginda calistirir (ses akisi bloklanmaz)
  * Onay/soru pencerelerini Tk arayuzunde gosterir
  * Ilerlemeyi arayuz gunlugune yazar, onemli olaylari sesli bildirir
  * Gorev gecmisini SQLite'a kaydeder; kullanici gorur/siler
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from . import env_loader, power_tools, safety, settings, store, toolset
from .agent import AgentEngine, GeminiAdapter, TaskResult
from .context import ToolContext, default_workspace

SAY_MIN_INTERVAL = 12.0   # sesli bilgilendirmeler arasi asgari sure (sn)


class DesktopController:
    def __init__(self, ui, speak: Callable[[str], None] | None = None):
        """
        ui    : JarvisUI (root, write_log, set_state ...) — None olabilir (test)
        speak : Gemini Live oturumuna metin enjekte eden geri cagri; model bunu sesli soyler
        """
        env_loader.load_env()
        self.ui = ui
        self._speak = speak
        self._thread: threading.Thread | None = None
        self._tasks: dict[str, dict] = {}            # calisan gorevler (ayni anda birden fazla)
        self._lock = threading.Lock()
        self._goal = ""
        self._started = 0.0
        try:
            from . import screen_watch

            screen_watch.get().ensure_started()          # surekli ekran izleme
        except Exception:
            pass
        self._recent: list[str] = []
        self._last_say = 0.0
        self._ui_hidden = False
        self._hidden = False
        self._adapter = GeminiAdapter(self._api_key)
        try:
            n = store.mark_stale_running_as_interrupted()
            if n:
                threading.Timer(3.0, lambda: self._log(
                    f"EROAI kapanirken {n} gorev yarim kalmisti; otomatik olarak GUVENLE devam "
                    "ettirilemez (islem gercekten sonlanmisti), bu yuzden 'yarim kaldi' olarak "
                    "isaretlendi — Komut Gecmisi'nde gorebilirsin, istersen ayni gorevi tekrar ver."
                )).start()
        except Exception:
            pass
        try:        # daha once 'calistir' birakilmis Instagram izleme gorevleri varsa worker surecini geri getir
            from . import ig_tasks

            ig_tasks.BackgroundTaskManager().restore_tasks()
        except Exception:
            pass
        self._seed_identity()
        try:        # GitHub'dan yeni surum var mi (otomatik kurulum SADECE "Tam Yetki" acikken; yoksa haber verir)
            from . import updater

            def _notify_only(msg, build):
                getattr(self.ui, "write_log", lambda *_: None)("SYS: " + msg + " Üst çubuktaki “Güncelle” düğmesine bas.")
                try:
                    self.ui.bus.publish("update", {"build": build})
                except Exception:
                    pass
                if self._speak:
                    try:
                        self._speak("[SISTEM] EROAI icin yeni bir guncelleme var (surum " + build + "). Kullaniciya kisaca, dogal sekilde sesli soyle: yeni guncelleme geldi, ust cubuktaki Guncelle dugmesine basarsa kurulur. Baska bir sey yapma.")
                    except Exception:
                        pass

            def _auto_apply(info, build):
                log = lambda m: getattr(self.ui, "write_log", lambda *_: None)("SYS: " + m)
                ok, amsg = updater.apply(info, log=log)
                if ok:
                    log(amsg + " Yeniden baslatiliyor...")
                    if self._speak:
                        try:
                            self._speak("[SISTEM] EROAI kendini otomatik olarak surum " + build + "'ye guncelledi "
                                         "(Tam Yetki acik oldugu icin sormadan kuruldu) ve simdi yeniden baslayacak. "
                                         "Kullaniciya kisaca, dogal sekilde haber ver.")
                        except Exception:
                            pass
                    updater.restart()
                else:
                    getattr(self.ui, "write_log", lambda *_: None)("ERR: Otomatik guncelleme basarisiz: " + amsg)
                    # otomatik kurulum basarisiz oldu — en azindan manuel yola dusur
                    _notify_only(f"Yeni EROAI sürümü var: {build}.", build)

            def _upd(msg, build="", info=None):
                if getattr(self, "_upd_said", "") == build:
                    return
                self._upd_said = build
                # "Tam Yetki" (auto_approve_all/full_control) GERCEKTEN acikken, kullanicinin
                # bu konuda zaten verdigi genel onayi kullanip sormadan kur; kapaliysa (varsayilan)
                # guncelleme hala GERI DONMESI ZOR bir sistem degisikligi oldugu icin sadece haber ver.
                if info and safety.full_control_allows("EROAI guncellenecek ve yeniden baslayacak"):
                    getattr(self.ui, "write_log", lambda *_: None)(
                        f"SYS: Yeni surum bulundu ({build}); Tam Yetki acik oldugu icin otomatik kuruluyor...")
                    threading.Thread(target=_auto_apply, args=(info, build), daemon=True, name="sari-auto-update").start()
                    return
                _notify_only(msg, build)
            updater.start_background(_upd)
        except Exception:
            pass
        try:        # reklam engelleyici (uBlock Origin Lite) arka planda hazirlanir; bir sonraki tarayici acilisinda yuklenir
            from . import browser_boost

            if not (browser_boost.ubol_dir() / "manifest.json").is_file():
                _t = threading.Timer(25.0, lambda: browser_boost.download_ubol())
                _t.daemon = True
                _t.start()
        except Exception:
            pass
        try:
            from .scheduler import Scheduler

            Scheduler(self).start()                          # zamanli isler + Gmail izleme
        except Exception:
            pass
        safety.set_confirm_handler(self._confirm_dialog)
        safety.set_ask_handler(self._ask_dialog)
        safety.start_hotkey_watcher()
        try:
            power_tools.start_hidden_hotkey(lambda: self.set_hidden(not self._hidden))
        except Exception:
            pass
        if settings.get("hidden_mode"):
            threading.Timer(4.0, lambda: self.set_hidden(True)).start()

    # -- API anahtari: mevcut sistem (api_keys.json) veya .env ----------
    @staticmethod
    def _api_key() -> str:
        try:
            from app_config import get_app_config_value

            key = str(get_app_config_value("gemini_api_key", "") or "").strip()
            if key:
                return key
        except Exception:
            pass
        return env_loader.env_api_key()

    @staticmethod
    def _seed_identity() -> None:
        """Asistanin adi ve tasarimcisi kalici hafizada her zaman bilinsin."""
        try:
            from memory.memory_manager import load_memory, update_memory

            mem = load_memory() or {}
            ident = mem.get("identity", {}) if isinstance(mem, dict) else {}
            seed = {}
            if "asistan_adi" not in ident:
                seed["asistan_adi"] = {"value": "EROAI"}
            if "tasarimci" not in ident:
                seed["tasarimci"] = {"value": "ERHAN YAMAN (asistani tasarlayan ve gelistiren kisi)"}
            if "name" not in ident and "hitap" not in ident:
                seed["name"] = {"value": "Erhan Yaman"}
            if seed:
                update_memory({"identity": seed})
        except Exception:
            pass

    @staticmethod
    def _remember_in_json(result_status: str, goal: str, summary: str) -> None:
        """Gorev sonucunu mevcut kalici hafizaya (memory.json) da yaz → sonraki konusmalarda hatirlanir."""
        try:
            from memory.memory_manager import update_memory

            when = time.strftime("%d.%m.%Y %H:%M")
            update_memory({"notes": {"son_bilgisayar_gorevi": {
                "value": f"{when} [{result_status}] {goal[:120]} → {summary[:220]}"}}})
        except Exception:
            pass

    # -- durum -----------------------------------------------------------
    @property
    def running(self) -> bool:
        with self._lock:
            return any(t["thread"].is_alive() for t in self._tasks.values())

    def _active_tasks(self) -> list[dict]:
        with self._lock:
            return [t for t in self._tasks.values() if t["thread"].is_alive()]

    # -- Live oturumundan gelen arac cagrilari ---------------------------
    def handle_live_tool(self, name: str, args: dict) -> str:
        if name == "run_computer_task":
            return self.start_task(str(args.get("goal", "")), int(args.get("max_steps") or 60))
        if name == "restart_as_admin":
            from eroai_ui import api

            r = api.elevate(self.ui, {})
            return r.get("message") or r.get("error") or "Tamam."
        if name in ("see_windows", "look_at_window", "screenshot_all", "screen_activity"):
            from .context import ToolContext

            ctx = ToolContext(task_id=None, say=lambda m: None, before_gui=lambda: None, log=self._log,
                              vision_ask=self._vision_ask, ui=self.ui, step=self._step)
            return toolset.dispatch(ctx, name, args).text
        if name.startswith("web_"):
            from .context import ToolContext

            ctx = ToolContext(task_id=None, say=lambda m: None, before_gui=lambda: None, log=self._log,
                              vision_ask=self._vision_ask, ui=self.ui, step=self._step)
            try:
                self.ui.pulse_badge(4.0)
            except Exception:
                pass
            return toolset.dispatch(ctx, name, args).text
        if name in ("computer_type", "computer_keys", "computer_youtube", "computer_click", "computer_look",
                    "computer_open_url"):
            return self._direct_input(name, args)
        if name in ("mail", "schedule", "profile", "browser_setup", "app_launch", "registry", "fullscreen", "download", "media_control", "brain",
                    "make_image", "make_document", "make_audio", "teach_mode", "compare_listings", "code_ai", "save_api_key", "ai_providers",
                    "github_extension"):
            from .context import ToolContext

            ctx = ToolContext(task_id=None, say=lambda m: None, before_gui=lambda: None, log=self._log,
                              vision_ask=self._vision_ask, ui=self.ui, step=self._step)
            return toolset.dispatch(ctx, name, args).text
        if name == "set_ui_option":
            from eroai_ui import customize

            try:
                return customize.set_option(self.ui, str(args.get("option", "")), str(args.get("value", "")))
            except ValueError as e:
                return f"Hata: {e}"
        if name in ("set_voice", "rename_voice"):
            import voices

            try:
                if name == "set_voice":
                    chip = voices.select(str(args.get("ref", "")))
                    cb = getattr(self.ui, "on_voice_change", None)
                    if cb:
                        cb(True)
                    return f"Ses çipi '{voices.display_name(chip)}' takıldı; ses şimdi değişiyor."
                chip = voices.resolve(str(args.get("ref", "")))
                nm = voices.rename(chip, str(args.get("name", "")))
                return f"Çip adı '{nm}' oldu."
            except ValueError as e:
                return f"Hata: {e}"
        if name == "set_hidden_mode":
            return self.set_hidden(bool(args.get("hidden", True)))
        if name == "set_full_control":
            return self.set_full_control(bool(args.get("enabled", True)))
        if name == "stop_computer_task":
            return self.stop_task()
        if name == "computer_task_status":
            return self.status()
        if name == "computer_task_history":
            return self.history(int(args.get("limit") or 8), str(args.get("query", "")))
        if name == "clear_computer_history":
            r = store.clear_history(bool(args.get("include_notes", False)))
            return f"Silindi: {r['tasks']} gorev, {r['audit']} islem kaydi" + (f", {r['notes']} not." if r["notes"] else ".")
        return f"Bilinmeyen arac: {name}"

    # -- gizli mod / Tam Kontrol -----------------------------------------
    def set_hidden(self, hidden: bool) -> str:
        """Pencereyi gizler/gosterir; EROAI arka planda dinlemeye ve calismaya devam eder."""
        self._hidden = bool(hidden)
        settings.set_value("hidden_mode", self._hidden)
        if self._hidden:
            n = power_tools.hide_windows()
            if not n and self.ui:
                try:
                    self.ui.root.withdraw()
                    n = 1
                except Exception:
                    pass
            msg = ("Gizli moddayim; arka planda calisiyorum. Geri gelmek icin Ctrl+Alt+F11 veya 'goster' de."
                   if n else "Pencere bulunamadi; gizlenemedi.")
        else:
            n = power_tools.show_windows()
            if self.ui:
                self._on_ui(lambda: (self.ui.root.deiconify(), self.ui.root.lift()))
            msg = "Pencere gosterildi."
        self._push_state()
        return msg

    def set_full_control(self, enabled: bool) -> str:
        settings.set_value("full_control", bool(enabled))
        self._push_state()
        return ("Tam Kontrol ACIK: siradan islemleri sormadan yaparim; guvenlik ayari, sifre/odeme, silme ve kapatma yine sorulur."
                if enabled else "Tam Kontrol KAPALI: onay gerektiren her islemi sana soracagim.")

    def _push_state(self) -> None:
        try:
            if self.ui and hasattr(self.ui, "push_settings"):
                self.ui.push_settings()
        except Exception:
            pass

    def _direct_input(self, name: str, args: dict) -> str:
        """Ajan dongusunu beklemeden aninda: yaz / tus / tikla / YouTube / oku / adres ac."""
        from .context import ToolContext

        try:
            self.ui.pulse_badge(6.0)          # fare yaninda EROAI rozeti
        except Exception:
            pass
        ctx = ToolContext(task_id=None, say=lambda m: None, before_gui=lambda: None, log=self._log,
                          vision_ask=self._vision_ask, ui=self.ui, step=self._step)
        if not self.running:
            safety.clear_stop()
        self._before_gui()                       # EROAI penceresi odagi birakir → onceki pencere aktif olur
        time.sleep(0.25)
        try:
            if name == "computer_type":
                res = toolset.dispatch(ctx, "type_text", {"text": args.get("text", ""),
                                                          "press_enter": bool(args.get("press_enter", False))})
            elif name == "computer_keys":
                res = toolset.dispatch(ctx, "press_keys", {"keys": args.get("keys", ""),
                                                           "repeat": args.get("repeat", 1)})
            elif name == "computer_youtube":
                res = toolset.dispatch(ctx, "youtube_control", {"action": args.get("action", "")})
            elif name == "computer_click":
                res = toolset.dispatch(ctx, "click_element", {"description": args.get("description", ""),
                                                              "clicks": 2 if args.get("double") else 1})
            elif name == "computer_look":
                res = toolset.dispatch(ctx, "read_screen", {"question": args.get("question", "")})
            else:
                res = toolset.dispatch(ctx, "chrome_open_url", {"url": args.get("url", ""),
                                                                "new_tab": bool(args.get("new_tab", False))})
        finally:
            threading.Timer(1.5, self._restore_ui).start()
        return res.text

    MAX_PARALLEL = 10

    CATEGORIES = (        # (kimlik, etiket, renk, anahtar kelimeler) — ilk eslesen kazanir
        ("mail", "E-posta", "#4aa3ff", ("mail", "e-posta", "eposta", "gmail", "gelen kutu", "spam")),
        ("mesaj", "Mesaj", "#37d67a", ("whatsapp", "wp ", "telegram", "instagram", "mesaj at", "dm ")),
        ("kod", "Kodlama", "#b077ff", ("kod", "proje", "github", "python", "uygulama yaz", "site yap", "program yaz", "unity", "visual studio")),
        ("sistem", "Sistem", "#ff8a3d", ("defender", "windows", "surucu", "sürücü", "temizle", "kaldir", "kaldır", "ayar", "virus", "virüs", "driver")),
        ("dosya", "Dosya", "#2fd1c5", ("dosya", "klasor", "klasör", "zip", "drive", "indir", "yukle", "yükle")),
        ("tasarim", "Tasarım", "#ff5fa8", ("tasarim", "tasarım", "gorsel", "görsel", "logo", "arayuz", "arayüz", "video")),
        ("web", "Web", "#e8e04a", ("ara", "youtube", "site", "internet", "tarayici", "tarayıcı", "web")),
    )

    @classmethod
    def categorize(cls, goal: str) -> dict:
        low = (goal or "").lower()
        for cid, label, color, words in cls.CATEGORIES:
            if any(w in low for w in words):
                return {"cat": cid, "label": label, "color": color}
        return {"cat": "genel", "label": "Genel", "color": ""}

    def _publish_tasks(self) -> None:
        """Calisan gorevlerin listesini ve baskin rengini arayuze gonderir (renk is turune gore degisir)."""
        try:
            bus = getattr(self.ui, "bus", None)
            if bus is None:
                return
            alive = sorted(self._active_tasks(), key=lambda t: t["started"])
            bus.publish("tasks_live", {"items": [{"goal": t["goal"][:70], **t.get("meta", {})} for t in alive],
                                      "color": (alive[-1].get("meta", {}).get("color", "") if alive else "")})
        except Exception:
            pass

    def _start_agent(self, goal: str, max_steps: int = 60) -> str:
        """Hizli yolu atlayarak dogrudan ajan dongusunu baslatir."""
        saved = self._skip_fast
        self._skip_fast = True
        try:
            return self.start_task(goal, max_steps)
        finally:
            self._skip_fast = saved

    _skip_fast = False

    def start_task(self, goal: str, max_steps: int = 60) -> str:
        goal = (goal or "").strip()
        if not goal:
            return "Hata: gorev tarifi bos."
        from . import fast_intents, license_tools

        ok_lic, why = license_tools.require()
        if not ok_lic:
            return "Hata: " + why + " Kullaniciya Ayarlar > Lisans ve guncelleme bolumunden seri anahtar girmesini soyle."
        fast = None if self._skip_fast else fast_intents.match(goal)
        if fast:
            threading.Thread(target=self._run_fast, args=(goal, fast, max_steps), daemon=True, name="sari-fast").start()
            return "Hizli komut calisiyor; sonucu birazdan sana bildirecegim. Kullaniciya kisaca 'yapiyorum' de."
        dup = self._recent_duplicate(goal)
        if dup:
            return dup
        if not self._api_key():
            return "Hata: Gemini API anahtari tanimli degil."
        with self._lock:
            alive = [t for t in self._tasks.values() if t["thread"].is_alive()]
            if any(t["goal"].lower() == goal.lower() for t in alive):
                return "Bu gorev zaten calisiyor."
            if len(alive) >= self.MAX_PARALLEL:
                return (f"Ayni anda en fazla {self.MAX_PARALLEL} gorev calisir; once biri bitsin veya 'dur' de. "
                        "Calisanlar: " + " | ".join(t["goal"][:50] for t in alive))
            if not alive:
                safety.clear_stop()
            key = f"t{int(time.time() * 1000)}-{len(self._tasks)}-{threading.get_ident() % 997}"
            while key in self._tasks:
                key += "x"
            max_steps = max(5, min(int(max_steps or 60), 150))
            rec = {"goal": goal, "started": time.time(), "recent": [], "key": key, "meta": self.categorize(goal)}
            rec["thread"] = threading.Thread(target=self._run_task, args=(goal, max_steps, key),
                                             daemon=True, name=f"sari-task-{key}")
            self._tasks[key] = rec
            self._goal, self._started, self._thread = goal, rec["started"], rec["thread"]
            rec["thread"].start()
            n = len(alive) + 1
        self._publish_tasks()
        return ("Gorev baslatildi, arka planda calisiyor" + (f" (su an {n} gorev paralel)" if n > 1 else "") +
                ". Kullaniciya kisaca basladigini soyle; bitince sana sistem bildirimi gelecek. "
                "Acil durdurma: 'dur' demek veya Ctrl+Alt+F12.")

    _RECENT: dict = {}

    def _recent_duplicate(self, goal: str) -> str:
        """Ayni gorevin kendi kendine tekrar baslamasini engeller (model ayni isi art arda verirse)."""
        from .fast_intents import fold

        key, now = fold(goal)[:120], time.time()
        for k in [k for k, v in self._RECENT.items() if now - v > 180]:
            self._RECENT.pop(k, None)
        last = self._RECENT.get(key)
        if last and now - last < 90:
            return ("Bu gorevi az once zaten verdin/yaptim (90 sn icinde ayni gorev tekrar baslatilmaz). "
                    "Sonucu 'computer_task_status' ile gor; kullanici ACIKCA tekrar istemediyse tekrar baslatma.")
        self._RECENT[key] = now
        return ""

    def _run_fast(self, goal: str, fast: dict, max_steps: int) -> None:
        from .context import ToolContext

        task_id = store.start_task(goal)
        ctx = ToolContext(task_id=task_id, workspace=default_workspace(), say=lambda m: None, before_gui=lambda: None,
                          log=self._log, vision_ask=self._vision_ask, ui=self.ui, step=self._step)
        try:
            if fast["tool"] == "ui_window":
                act = {"maximize": "maximize", "min": "min"}.get(fast["args"].get("action"), "max")
                self.ui.window_action(act)
                text, ok = fast["label"] + ".", True
            else:
                text = toolset.dispatch(ctx, fast["tool"], dict(fast["args"])).text
                low = text.lower()
                ok = not low.startswith(("hata", "reddedildi")) and not any(k in low for k in ("acilamadi", "bulunamad", "hatasi", "kullanilamiyor"))
                if fast["tool"] in ("web_window", "fullscreen"):
                    ok = "dogrulandi" in low                 # pencere durumu tarayicidan geri okunup dogrulanmadiysa basari sayilmaz
        except safety.TaskStopped:
            text, ok = "Durduruldu.", False
        except Exception as e:  # noqa: BLE001
            text, ok = f"Hata: {type(e).__name__}: {e}", False
        if not ok and fast.get("fallback"):
            store.finish_task(task_id, "failed", "hizli yol olmadi; ajana devredildi", 1)
            self._RECENT.pop(__import__("desktop_control.fast_intents", fromlist=["fold"]).fold(goal)[:120], None)
            self._log(f"Hizli yol olmadi ({text[:80]}); ayrintili ajan basliyor.")
            self._start_agent(goal, max_steps)
            return
        store.finish_task(task_id, "done" if ok else "failed", text[:400], 1)
        self._remember_in_json("done" if ok else "failed", goal, text)
        self._log(f"Hizli komut {'tamam' if ok else 'basarisiz'}: {text[:300]}")
        self._notify_live(f"[GOREV SONUCU: {'TAMAMLANDI' if ok else 'BASARISIZ'}] Gorev: {goal[:120]}\nSonuc: {text[:700]}\n"
                          "Kullaniciya kisa ve dogal sesli bildir.")

    def stop_task(self) -> str:
        if not self.running:
            return "Calisan bir gorev yok."
        safety.request_stop()
        return "Durdurma istendi; calisan tum gorevler birkac saniye icinde duracak."

    def status(self) -> str:
        alive = self._active_tasks()
        if not alive:
            last = store.recent_tasks(1)
            if last:
                t = last[0]
                return f"Calisan gorev yok. Son gorev [{t['status']}]: {t['goal'][:80]} → {(t['summary'] or '')[:200]}"
            return "Calisan gorev yok."
        out = []
        for t in alive:
            out.append(f"Calisiyor ({int(time.time() - t['started'])} sn): {t['goal'][:100]}\nSon adimlar:\n" +
                       "\n".join(t["recent"][-4:]))
        return "\n\n".join(out)

    @staticmethod
    def history(limit: int = 8, query: str = "") -> str:
        rows = store.recent_tasks(max(1, min(limit, 30)), query)
        if not rows:
            return "Kayitli gorev yok."
        out = []
        for t in rows:
            when = time.strftime("%d.%m %H:%M", time.localtime(t["started"] or 0))
            out.append(f"{when} [{t['status']}] {t['goal'][:80]} → {(t['summary'] or '')[:140]}")
        return "\n".join(out)

    # -- gorev is parcacigi ---------------------------------------------
    def _log(self, text: str, key: str | None = None) -> None:
        self._recent.append(text)
        self._recent = self._recent[-30:]
        rec = self._tasks.get(key or "")
        if rec is not None:
            rec["recent"].append(text)
            rec["recent"][:] = rec["recent"][-30:]
        if self.ui:
            try:
                self.ui.write_log(f"SYS: {text}")
            except Exception:
                pass

    def _step(self, title: str, state: str = "calisiyor", pct: int | None = None) -> None:
        """Build -55: GOREV KARTI. _log gibi ses/gorev gecmisine KARISMAZ (ayri bir ToolContext.step
        alanindan gelir) — sadece sohbette kucuk bir ilerleme kartina yazilir.
        Build -65: 'pct' (0-100) verilirse GERCEK yuzde ilerlemesi de karta eklenir."""
        st = state if state in ("calisiyor", "tamam", "hata") else "calisiyor"
        suffix = ""
        if pct is not None:
            try:
                suffix = ":" + str(max(0, min(100, int(pct))))
            except (TypeError, ValueError):
                suffix = ""
        if self.ui:
            try:
                self.ui.write_log(f"ADIM[{st}{suffix}]: {title}")
            except Exception:
                pass

    def _say(self, text: str, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_say < SAY_MIN_INTERVAL:
            self._log(f"(bilgi) {text}")
            return
        self._last_say = now
        self._notify_live(f"[GOREV ILERLEMESI — kullaniciya cok kisa, dogal bir cumleyle sesli ilet] {text}")

    def _notify_live(self, text: str) -> None:
        if self._speak:
            try:
                self._speak(text)
            except Exception:
                pass

    def _before_gui(self) -> None:
        """Ilk ekran isleminden once JARVIS penceresini simge durumuna al (ekrani kapatmasin)."""
        if self._ui_hidden or not self.ui or self._hidden:      # gizli modda pencereyle oynama
            return
        self._ui_hidden = True
        self._on_ui(lambda: self.ui.root.iconify())
        time.sleep(0.6)

    def _restore_ui(self) -> None:
        if self.running:
            return          # baska gorevler suruyor: pencereyi en son biten geri getirir
        if self._ui_hidden and self.ui and not self._hidden:
            self._on_ui(lambda: (self.ui.root.deiconify(), self.ui.root.lift()))
        self._ui_hidden = False

    def _on_ui(self, fn: Callable[[], object]) -> None:
        try:
            self.ui.root.after(0, fn)
        except Exception:
            pass

    def _run_task(self, goal: str, max_steps: int, key: str = "") -> None:
        task_id = store.start_task(goal)
        getattr(self.ui, "set_task_running", lambda *_: None)(True)
        ctx = ToolContext(task_id=task_id, workspace=default_workspace(),
                          say=lambda m: self._say(m), before_gui=self._before_gui,
                          log=lambda t: self._log(t, key), vision_ask=self._vision_ask, ui=self.ui, step=self._step)
        if self.ui:
            try:
                self.ui.set_state("THINKING")
            except Exception:
                pass
        self._log(f"Gorev basladi: {goal[:120]}")
        try:
            result = AgentEngine(self._adapter).run(goal, ctx, max_steps=max_steps, extra_context=self._memory_text(), max_seconds=min(1200, max(360, max_steps * 8)))
        except Exception as e:  # noqa: BLE001
            result = TaskResult(False, f"Beklenmeyen hata: {type(e).__name__}: {e}", "error", 0)
        finally:
            with self._lock:
                rec = self._tasks.get(key)
                if rec is not None:
                    rec["thread"] = threading.Thread()      # bitti (baslatilmamis thread = canli degil)
                others = any(t["thread"].is_alive() for k, t in self._tasks.items() if k != key)
                self._tasks.pop(key, None)
            self._publish_tasks()
            if not others:
                self._restore_ui()
                safety.clear_stop()
                getattr(self.ui, "set_task_running", lambda *_: None)(False)

        if result.status != "done":
            from .fast_intents import fold
            self._RECENT.pop(fold(goal)[:120], None)       # basarisiz is tekrar denenebilir
        store.finish_task(task_id, result.status, result.summary, result.steps)
        self._remember_in_json(result.status, goal, result.summary)
        self._log(f"Gorev {result.status}: {result.summary[:200]}")
        if self.ui:
            try:
                self.ui.set_state("LISTENING")
            except Exception:
                pass
        label = {"done": "TAMAMLANDI", "failed": "BASARISIZ", "stopped": "DURDURULDU",
                 "max_steps": "ADIM SINIRI", "error": "HATA"}.get(result.status, result.status.upper())
        self._notify_live(
            f"[GOREV SONUCU: {label}] Gorev: {goal[:150]}\nSonuc: {result.summary[:700]}\n"
            "Kullaniciya sonucu kisa ve net sesli bildir; sorun varsa ne yapilabilecegini soyle.")

    def _vision_ask(self, prompt: str, images: list) -> str:
        """Gorsel analiz: ayni Gemini baglantisi/anahtari; JSON istenirse JSON modu."""
        want_json = "JSON" in prompt
        return self._adapter.ask(prompt, images, json_mode=want_json)

    @staticmethod
    def _memory_text() -> str:
        """Mevcut JARVIS kalici hafizasini (isim, tercihler) ajana da ver."""
        try:
            from memory.memory_manager import format_memory_for_prompt, load_memory

            txt = format_memory_for_prompt(load_memory()) or ""
        except Exception:
            txt = ""
        try:
            apps = power_tools.learned_apps_text(12)
            if apps:
                txt += f"\nOgrenilen/sik acilan programlar: {apps}"
        except Exception:
            pass
        try:
            from . import mail_tools, profile

            txt += "\nKullanici profili: " + profile.summary()
            txt += "\nGmail: " + ("bagli (" + mail_tools._addr() + ")" if mail_tools.configured() else "bagli degil")
        except Exception:
            pass
        txt += DesktopController.recent_tasks_text()
        return txt

    @staticmethod
    def recent_tasks_text(n: int = 8) -> str:
        """SON GOREVLER: unutkanlik olmasin diye gecmis isler ve sonuclari her ajan/oturum baglamina eklenir."""
        try:
            rows = store.recent_tasks(n)
        except Exception:
            return ""
        if not rows:
            return ""
        lines = [f"- [{r['status']}] {r['goal'][:90]} -> {(r.get('summary') or '')[:110]}" for r in rows]
        return "\nSON GOREVLER (tekrarlama, sonuclardan yararlan):\n" + "\n".join(lines)

    # -- onay / soru pencereleri (Tk ana is parcaciginda) ---------------
    def _on_ui_wait(self, fn: Callable[[], object], timeout: float = 180.0):
        if not self.ui:
            return None
        ev, box = threading.Event(), {}

        def run():
            try:
                box["v"] = fn()
            except Exception:
                box["v"] = None
            ev.set()

        self.ui.root.after(0, run)
        ev.wait(timeout)
        return box.get("v")

    def _confirm_dialog(self, title: str, message: str) -> bool:
        if not self.ui:
            return False
        self._say("Onayina ihtiyacim var, ekrandaki pencereyi kontrol eder misin?", force=True)
        if hasattr(self.ui, "ask_confirm"):
            if self._hidden:
                self.set_hidden(False)
            return bool(self.ui.ask_confirm(title, message, 180.0))

        def show():
            from tkinter import messagebox

            self.ui.root.deiconify()
            self.ui.root.lift()
            self.ui.root.attributes("-topmost", True)
            try:
                return bool(messagebox.askyesno(title, message, icon="warning", parent=self.ui.root))
            finally:
                self.ui.root.attributes("-topmost", False)

        return bool(self._on_ui_wait(show))

    def _ask_dialog(self, question: str) -> str:
        if not self.ui:
            return ""
        self._say("Sana bir sorum var, ekrandaki pencereye bakar misin?", force=True)
        if hasattr(self.ui, "ask_text"):
            if self._hidden:
                self.set_hidden(False)
            return str(self.ui.ask_text(question, 180.0) or "")

        def show():
            from tkinter import simpledialog

            self.ui.root.deiconify()
            self.ui.root.lift()
            self.ui.root.attributes("-topmost", True)
            try:
                return simpledialog.askstring("EROAI", question, parent=self.ui.root) or ""
            finally:
                self.ui.root.attributes("-topmost", False)

        return str(self._on_ui_wait(show) or "")
