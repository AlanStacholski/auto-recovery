"""Testes do driver Hyper-V sem Hyper-V: valida os comandos PowerShell gerados."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "controller"))
from targets.hyperv_target import HyperVTarget  # noqa: E402


class Fake:
    def __init__(self, out="Running"):
        self.out, self.calls = out, []

    def __call__(self, cmd, timeout=60):
        self.calls.append(cmd[-1])
        return self.out


def mk(cfg=None, out="Running"):
    f = Fake(out)
    return HyperVTarget("hv", {"vm": "WEB'01", **(cfg or {})}, runner=f), f


def test_status_mapping():
    for raw, exp in [("Running", "running"), ("Off", "stopped"), ("Paused", "paused"),
                     ("Saved", "paused"), ("Starting", "restarting"), ("???", "unknown")]:
        t, _ = mk(out=raw)
        assert t.status() == exp


def test_actions_and_quoting():
    t, f = mk()
    t.kill(); t.pause(); t.resume(); t.restart(); t.stop(); t.start()
    assert "$vm='WEB''01'" in f.calls[0]               # aspas escapadas
    assert "Stop-VM -Name $vm -TurnOff -Force" in f.calls[0]
    assert "Suspend-VM" in f.calls[1] and "Resume-VM" in f.calls[2]
    assert "Restart-VM" in f.calls[3] and "Stop-VM -Name $vm -Force" in f.calls[4]
    assert "Start-VM" in f.calls[5]


def test_remote_host_uses_invoke_command():
    t, f = mk({"host": "HV01"})
    t.start()
    assert f.calls[0].startswith("Invoke-Command -ComputerName 'HV01'")


def test_watchdog_flag():
    t, _ = mk({"auto_restart": False})
    assert t.native_auto_restart is False and t.get_auto_restart() is False
    t.set_auto_restart(True)
    assert t.get_auto_restart() is True
