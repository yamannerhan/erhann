"""Komut/kod calistirma ve arka plan islemleri."""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import safety
from .context import ToolContext

IS_WIN = sys.platform == "win32"
MAX_OUT = 7000

_bg: dict[int, dict] = {}
_bg_lock = threading.Lock()


def _creationflags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def _argv(command: str, shell: str) -> list[str] | str:
    shell = (shell or "powershell").lower()
    if IS_WIN:
        if shell == "cmd":
            return ["cmd.exe", "/d", "/c", command]
        wrapped = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                   "$OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; " + command)
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-Command", wrapped]
    return ["bash", "-lc", command]


def _trim(text: str) -> str:
    text = (text or "").strip()
    if len(text) <= MAX_OUT:
        return text
    half = MAX_OUT // 2
    return text[:half] + f"\n... ({len(text) - MAX_OUT} karakter atlandi) ...\n" + text[-half:]


def run_command(ctx: ToolContext, command: str, shell: str = "powershell", cwd: str = "",
                timeout: int = 60) -> str:
    command = (command or "").strip()
    if not command:
        return "Hata: komut bos."
    risk = safety.classify_command(command)
    workdir = ctx.resolve(cwd) if cwd else ctx.workspace
    safety.gate(ctx.task_id, "run_command", {"command": command, "cwd": str(workdir)}, risk,
                f"Komut calistirilacak:\n{command}\n(klasor: {workdir})")
    if not workdir.is_dir():
        return f"Hata: calisma klasoru yok: {workdir}"
    timeout = max(1, min(int(timeout or 60), 900))
    safety.check_stop()
    proc = subprocess.Popen(
        _argv(command, shell), cwd=str(workdir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
        creationflags=_creationflags(),
    )
    out_chunks: list[str] = []

    def _reader():
        for line in proc.stdout:  # type: ignore[union-attr]
            out_chunks.append(line)

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    deadline = time.time() + timeout
    while proc.poll() is None:
        if safety.STOP_EVENT.is_set():
            _kill_tree(proc.pid)
            t.join(1)
            raise safety.TaskStopped("Komut durduruldu.")
        if time.time() > deadline:
            _kill_tree(proc.pid)
            t.join(1)
            return (f"ZAMAN ASIMI ({timeout}s), komut sonlandirildi.\n" + _trim("".join(out_chunks)) +
                    "\n(Uzun suren islemler icin start_background kullan.)")
        time.sleep(0.1)
    t.join(2)
    out = _trim("".join(out_chunks))
    return f"[cikis kodu {proc.returncode}]\n{out}" if out else f"[cikis kodu {proc.returncode}] (cikti yok)"


def _kill_tree(pid: int) -> None:
    try:
        import psutil

        parent = psutil.Process(pid)
        for ch in parent.children(recursive=True):
            try:
                ch.kill()
            except Exception:
                pass
        parent.kill()
    except Exception:
        try:
            os.kill(pid, 9)
        except Exception:
            pass


def start_background(ctx: ToolContext, command: str, cwd: str = "", shell: str = "powershell") -> str:
    """Sunucu gibi surekli calisan islemi baslatir; cikti log dosyasina yazilir."""
    command = (command or "").strip()
    if not command:
        return "Hata: komut bos."
    risk = safety.classify_command(command)
    workdir = ctx.resolve(cwd) if cwd else ctx.workspace
    safety.gate(ctx.task_id, "start_background", {"command": command, "cwd": str(workdir)}, risk,
                f"Arka planda calistirilacak:\n{command}\n(klasor: {workdir})")
    if not workdir.is_dir():
        return f"Hata: calisma klasoru yok: {workdir}"
    try:
        from app_paths import data_path

        log_path = data_path("logs", f"bg_{int(time.time())}.log")
    except Exception:
        log_path = workdir / f"bg_{int(time.time())}.log"
    logf = open(log_path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        _argv(command, shell), cwd=str(workdir), stdout=logf, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, creationflags=_creationflags(),
    )
    with _bg_lock:
        _bg[proc.pid] = {"proc": proc, "log": log_path, "command": command, "logf": logf}
    ctx.started_pids.append(proc.pid)
    time.sleep(1.5)
    state = "calisiyor" if proc.poll() is None else f"hemen bitti (kod {proc.returncode})"
    return f"pid={proc.pid} {state}. Log: {log_path}\n--- ilk cikti ---\n{tail_log(proc.pid, 25)}"


def tail_log(pid: int, lines: int = 40) -> str:
    with _bg_lock:
        info = _bg.get(int(pid))
    if not info:
        return f"Bu oturumda baslatilmis pid yok: {pid}"
    try:
        info["logf"].flush()
        text = Path(info["log"]).read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return f"Log okunamadi: {e}"
    state = "calisiyor" if info["proc"].poll() is None else f"bitti (kod {info['proc'].returncode})"
    tail = "\n".join(text.splitlines()[-max(1, int(lines)):])
    return f"[{state}]\n{_trim(tail)}"


def stop_background(pid: int) -> str:
    with _bg_lock:
        info = _bg.pop(int(pid), None)
    if not info:
        return f"Bu oturumda baslatilmis pid yok: {pid}"
    _kill_tree(int(pid))
    try:
        info["logf"].close()
    except Exception:
        pass
    return f"Durduruldu: pid={pid}"


def list_background() -> str:
    with _bg_lock:
        rows = [f"pid={p} {'calisiyor' if i['proc'].poll() is None else 'bitti'} | {i['command'][:80]}"
                for p, i in _bg.items()]
    return "\n".join(rows) if rows else "Arka plan islemi yok."


def stop_all_background() -> None:
    with _bg_lock:
        pids = list(_bg)
    for pid in pids:
        stop_background(pid)


atexit.register(stop_all_background)


def open_with_default(ctx: ToolContext, target: str) -> str:
    """Dosya/klasor/URL'yi varsayilan uygulamayla acar."""
    t = (target or "").strip()
    if not t:
        return "Hata: hedef bos."
    if not t.lower().startswith(("http://", "https://")):
        t = str(ctx.resolve(t))
        if not os.path.exists(t):
            return f"Yol yok: {t}"
        if safety.is_executable_name(t):
            safety.gate(ctx.task_id, "open_path", {"target": t},
                        safety.Risk(safety.CONFIRM, "program/betik calistirma"), f"Calistirilacak dosya: {t}")
    from actions.platform_utils import open_path

    ok, msg = open_path(t)
    return msg if msg else ("Acildi." if ok else "Acilamadi.")
