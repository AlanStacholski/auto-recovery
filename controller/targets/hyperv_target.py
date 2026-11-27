"""VM Hyper-V controlada pelos cmdlets do módulo Hyper-V.

Local (o controller roda no próprio host Hyper-V) ou remoto via
Invoke-Command -ComputerName (WinRM; a conta do controller precisa de permissão).
"""
from .base import WatchdogTarget, run

STATES = {
    "Running": "running",
    "Paused": "paused",
    "Saved": "paused",
    "Off": "stopped",
    "Starting": "restarting",
    "Stopping": "restarting",
    "Saving": "restarting",
    "Pausing": "restarting",
    "Resuming": "restarting",
    "Reset": "restarting",
}


def ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


class HyperVTarget(WatchdogTarget):
    type_name = "hyperv"

    def __init__(self, name, cfg, runner=run):
        super().__init__(name, cfg)
        self.vm = cfg["vm"]
        self.host = cfg.get("host")          # None = host local
        self._run = runner

    def ps(self, body: str, timeout=60) -> str:
        script = f"$ErrorActionPreference='Stop'; $vm={ps_quote(self.vm)}; {body}"
        if self.host:
            script = (f"Invoke-Command -ComputerName {ps_quote(self.host)} "
                      f"-ScriptBlock {{ {script} }}")
        return self._run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         timeout=timeout)

    def status(self):
        try:
            s = self.ps("(Get-VM -Name $vm).State.ToString()", timeout=20)
        except Exception:
            return "unknown"
        return STATES.get(s.strip(), "unknown")

    def start(self):   self.ps("Start-VM -Name $vm")
    def stop(self):    self.ps("Stop-VM -Name $vm -Force")                # desligamento do SO convidado
    def restart(self): self.ps("Restart-VM -Name $vm -Force")
    def pause(self):   self.ps("Suspend-VM -Name $vm")
    def resume(self):  self.ps("Resume-VM -Name $vm")
    def kill(self):    self.ps("Stop-VM -Name $vm -TurnOff -Force")       # "puxar o cabo"
