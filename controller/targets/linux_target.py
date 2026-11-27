"""Servidor Linux controlado via systemd.

Transportes:
  - wsl: executa `wsl -d <distro> -u root -- bash -c ...` (laboratório local)
  - ssh: executa `ssh user@host ...` (servidores reais; exige chave SSH configurada)
"""
import shlex

from .base import Target, TargetError, run

DROPIN_DIR = "/etc/systemd/system/{svc}.service.d"
DROPIN = DROPIN_DIR + "/auto-restart.conf"


class LinuxTarget(Target):
    type_name = "linux"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.service = cfg["service"]
        self.transport = cfg.get("transport", "wsl")
        self.distro = cfg.get("distro", "Ubuntu")
        self.host = cfg.get("host")
        self.user = cfg.get("user", "root")

    def sh(self, script: str, timeout=30) -> str:
        if self.transport == "wsl":
            cmd = ["wsl", "-d", self.distro, "-u", "root", "--", "bash", "-s"]
        elif self.transport == "ssh":
            cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                   f"{self.user}@{self.host}", "bash -s"]
        else:
            raise TargetError(f"transporte desconhecido: {self.transport}")
        # script via stdin: evita problemas de aspas do wsl.exe/ssh
        return run(cmd, timeout=timeout, input=script)

    def _ctl(self, *args):
        q = shlex.quote(self.service)
        return self.sh(f"systemctl {' '.join(args)} {q}")

    def status(self):
        q = shlex.quote(self.service)
        try:
            out = self.sh(
                f"s=$(systemctl is-active {q}); pid=$(systemctl show -p MainPID --value {q}); "
                f"st=$( [ \"$pid\" != 0 ] && ps -o stat= -p $pid ); echo \"$s|$st\"\n",
                timeout=15)
        except Exception:
            return "unknown"
        state, _, stat = out.partition("|")
        if state == "active":
            return "paused" if stat.strip().startswith("T") else "running"
        if state in ("activating", "reloading", "deactivating"):
            return "restarting"
        if state in ("inactive", "failed"):
            return "stopped"
        return "unknown"

    def start(self):   self._ctl("start")
    def stop(self):    self._ctl("stop")                 # parada manual: systemd NÃO reinicia
    def restart(self): self._ctl("restart")
    def pause(self):   self._ctl("kill", "-s", "SIGSTOP")
    def resume(self):  self._ctl("kill", "-s", "SIGCONT")
    def kill(self):    self._ctl("kill", "-s", "SIGKILL")  # falha: systemd reinicia se Restart=always

    def get_auto_restart(self):
        try:
            return self._ctl("show", "-p", "Restart", "--value") not in ("", "no")
        except Exception:
            return False

    def set_auto_restart(self, enabled):
        q = shlex.quote(self.service)
        d = DROPIN_DIR.format(svc=self.service)
        f = DROPIN.format(svc=self.service)
        policy = "always" if enabled else "no"
        self.sh(
            f"mkdir -p {shlex.quote(d)} && printf '[Service]\\nRestart={policy}\\nRestartSec=2\\n' > {shlex.quote(f)} "
            f"&& systemctl daemon-reload && systemctl is-active {q} >/dev/null; true")
