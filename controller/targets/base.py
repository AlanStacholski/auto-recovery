"""Interface comum para todo tipo de alvo (Docker, Linux, Windows, VMware...).

Cada driver implementa as mesmas operações, então o painel e o motor de caos
tratam todos os alvos da mesma forma.
"""
import subprocess
import urllib.request
from abc import ABC, abstractmethod


class TargetError(Exception):
    pass


def run(cmd: list[str], timeout: int = 30, input: str | None = None) -> str:
    """Executa um comando e devolve stdout; lança TargetError em caso de falha."""
    try:
        p = subprocess.run(cmd, input=input, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TargetError(str(e)) from e
    if p.returncode != 0:
        raise TargetError((p.stderr or p.stdout).strip() or f"exit {p.returncode}")
    return p.stdout.strip()


class Target(ABC):
    type_name = "base"
    # ações que o painel pode mostrar para este tipo
    actions = ("start", "stop", "restart", "pause", "resume", "kill")

    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.health_url = cfg.get("health_url")

    # ---- estado -------------------------------------------------------
    @abstractmethod
    def status(self) -> str:
        """running | paused | stopped | restarting | unknown"""

    def healthy(self) -> bool:
        if not self.health_url:
            return self.status() == "running"
        try:
            with urllib.request.urlopen(self.health_url, timeout=2) as r:
                return 200 <= r.status < 300
        except Exception:
            return False

    # ---- ciclo de vida ------------------------------------------------
    @abstractmethod
    def start(self): ...
    @abstractmethod
    def stop(self): ...
    @abstractmethod
    def restart(self): ...
    @abstractmethod
    def pause(self): ...
    @abstractmethod
    def resume(self): ...
    @abstractmethod
    def kill(self):
        """Falha abrupta (o que o caos injeta). Deve permitir o auto-restart agir."""

    # ---- auto-restart -------------------------------------------------
    # True  = a plataforma religa sozinha (Docker restart policy, systemd Restart=)
    # False = o motor faz o papel de watchdog (VMs: Hyper-V, VMware)
    native_auto_restart = True

    @abstractmethod
    def get_auto_restart(self) -> bool: ...
    @abstractmethod
    def set_auto_restart(self, enabled: bool): ...


class WatchdogTarget(Target):
    """Base para alvos sem auto-restart nativo: o flag fica no motor."""
    native_auto_restart = False

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self._watchdog = bool(cfg.get("auto_restart", True))

    def get_auto_restart(self):
        return self._watchdog

    def set_auto_restart(self, enabled):
        self._watchdog = bool(enabled)
