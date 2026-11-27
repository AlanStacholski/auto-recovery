"""Motor de caos: um worker por alvo, com a lógica do smart_chaos generalizada.

Só ataca alvo saudável, mede o tempo até a recuperação e espera antes do próximo
ataque (evita o backoff exponencial do Docker / start-limit do systemd).
"""
import random
import threading
import time
from collections import deque
from datetime import datetime

from prometheus_client import Counter, Gauge, Histogram

from targets import build_target

M_UP = Gauge("chaos_target_up", "Alvo saudável (1) ou não (0)", ["target", "type"])
M_AUTO = Gauge("chaos_auto_restart", "Auto-restart ativo", ["target", "type"])
M_CHAOS = Gauge("chaos_enabled", "Caos ativo para o alvo", ["target", "type"])
M_INJ = Counter("chaos_injections_total", "Falhas injetadas", ["target", "type"])
M_FAIL = Counter("chaos_recovery_failures_total", "Alvos que não se recuperaram no tempo limite", ["target", "type"])
M_REC = Histogram("chaos_recovery_seconds", "Tempo até o alvo voltar saudável", ["target", "type"],
                  buckets=(1, 2, 3, 5, 8, 13, 21, 34, 60, 120))
M_LAST = Gauge("chaos_last_recovery_seconds", "Último tempo de recuperação", ["target", "type"])


class Runner:
    def __init__(self, engine, cfg):
        self.engine = engine
        self.t = build_target(cfg)
        self.lbl = dict(target=self.t.name, type=self.t.type_name)
        M_INJ.labels(**self.lbl)   # cria as séries com 0 para o Grafana não mostrar "No data"
        M_FAIL.labels(**self.lbl)
        self.chaos = bool(cfg.get("chaos", True))
        self.interval = int(cfg.get("interval_seconds", engine.defaults["interval_seconds"]))
        self.timeout = int(cfg.get("recovery_timeout_seconds", engine.defaults["recovery_timeout_seconds"]))
        self.lock = threading.Lock()
        self.state = dict(status="unknown", healthy=False, auto_restart=False, phase="idle")
        self.injections = 0
        self.failures = 0
        self.recoveries: list[float] = []
        self.next_attack = 0.0
        self.busy = False
        self.manual_stopped = False   # parada pelo painel: o watchdog não religa
        self._wd_lock = threading.Lock()

    def _watchdog(self, status):
        """Auto-restart para alvos sem suporte nativo (VMs)."""
        if (not self.t.native_auto_restart and status == "stopped"
                and not self.manual_stopped and self.t.get_auto_restart()):
            if not self._wd_lock.acquire(blocking=False):
                return status              # outra thread já está religando
            try:
                if self.t.status() != "stopped":
                    return self.t.status()
                self.engine.log(self.t.name, "watchdog: alvo caído, religando", "warn")
                self.t.start()
                return self.t.status()
            finally:
                self._wd_lock.release()
        return status

    # ---- leitura de estado -------------------------------------------
    def refresh(self):
        st = self._watchdog(self.t.status())
        h =self.t.healthy() if st == "running" else False
        ar = self.t.get_auto_restart()
        self.state.update(status=st, healthy=h, auto_restart=ar)
        M_UP.labels(**self.lbl).set(1 if h else 0)
        M_AUTO.labels(**self.lbl).set(1 if ar else 0)
        M_CHAOS.labels(**self.lbl).set(1 if self.chaos else 0)

    def snapshot(self):
        rec = self.recoveries
        return dict(
            name=self.t.name, type=self.t.type_name, actions=list(self.t.actions),
            native_auto_restart=self.t.native_auto_restart,
            chaos=self.chaos, interval=self.interval, **self.state,
            injections=self.injections, failures=self.failures,
            last_recovery=rec[-1] if rec else None,
            avg_recovery=round(sum(rec) / len(rec), 2) if rec else None,
            next_attack_in=max(0, round(self.next_attack - time.time())) if self.engine.running and self.chaos else None,
        )

    # ---- ações manuais ------------------------------------------------
    def action(self, name: str):
        with self.lock:
            if name == "auto_restart_on":
                self.t.set_auto_restart(True)
            elif name == "auto_restart_off":
                self.t.set_auto_restart(False)
            elif name == "chaos_on":
                self.chaos = True
                self.next_attack = time.time() + self.interval
            elif name == "chaos_off":
                self.chaos = False
            elif name in self.t.actions:
                if name == "kill":
                    self._inject(manual=True)
                    return
                getattr(self.t, name)()
                if name == "stop":
                    self.manual_stopped = True
                elif name in ("start", "restart", "resume"):
                    self.manual_stopped = False
            else:
                raise ValueError(f"ação inválida: {name}")
            self.engine.log(self.t.name, f"ação manual: {name}")
        self.refresh()

    # ---- caos ---------------------------------------------------------
    def _inject(self, manual=False):
        e = self.engine
        tag = "manual" if manual else "caos"
        if e.dry_run:
            e.log(self.t.name, f"[dry-run] falha simulada ({tag})")
            return
        e.log(self.t.name, f"falha injetada ({tag})", "warn")
        t0 = time.time()
        self.t.kill()
        self.injections += 1
        M_INJ.labels(**self.lbl).inc()
        inc = e.storage.open_incident(self.t.name, self.t.type_name, tag, t0)
        self.busy = True
        threading.Thread(target=self._measure, args=(t0, inc), daemon=True).start()

    def _measure(self, t0, inc):
        self.busy = True
        self.state["phase"] = "recovering"
        time.sleep(0.5)
        try:
            while time.time() - t0 < self.timeout:
                self.refresh()
                if self.state["healthy"]:
                    dt = round(time.time() - t0, 2)
                    self.recoveries.append(dt)
                    self.recoveries[:] = self.recoveries[-200:]
                    M_REC.labels(**self.lbl).observe(dt)
                    M_LAST.labels(**self.lbl).set(dt)
                    self.engine.storage.close_incident(inc, "recovered", t0 + dt, dt)
                    self.engine.log(self.t.name, f"recuperado em {dt}s", "ok")
                    return
                time.sleep(0.5)
            self.failures += 1
            self.engine.storage.close_incident(inc, "failed")
            M_FAIL.labels(**self.lbl).inc()
            self.engine.log(self.t.name, f"não recuperou em {self.timeout}s "
                                         f"(auto-restart={'on' if self.state['auto_restart'] else 'off'})", "error")
        finally:
            self.state["phase"] = "idle"
            self.busy = False
            self.next_attack = time.time() + self.interval + random.randint(0, self.interval // 2)

    def loop(self):
        self.next_attack = time.time() + self.interval
        while not self.engine.stopping:
            try:
                if not self.busy:
                    self.refresh()
                    e = self.engine
                    if e.running and self.chaos and time.time() >= self.next_attack:
                        if self.state["status"] == "running" and self.state["healthy"]:
                            with self.lock:
                                self._inject()
                            if e.dry_run:
                                self.next_attack = time.time() + self.interval
                        else:
                            self.state["phase"] = "waiting-healthy"
            except Exception as ex:  # noqa: BLE001
                self.engine.log(self.t.name, f"erro: {ex}", "error")
            time.sleep(2)


class Engine:
    def __init__(self, cfg: dict, storage):
        self.storage = storage
        self.defaults = dict(interval_seconds=30, recovery_timeout_seconds=90) | cfg.get("defaults", {})
        self.dry_run = bool(cfg.get("dry_run", False))
        self.running = False          # caos global começa PARADO
        self.stopping = False
        self.logs = deque(maxlen=300)
        self.runners = {c["name"]: Runner(self, c) for c in cfg["targets"]}

    def log(self, target, msg, level="info"):
        now = time.time()
        self.logs.appendleft(dict(ts=datetime.fromtimestamp(now).strftime("%H:%M:%S"), target=target,
                                  msg=msg, level=level))
        try:
            self.storage.add_event(now, target, level, msg)
        except Exception:  # noqa: BLE001 - log nunca derruba o motor
            pass

    def start(self):
        for r in self.runners.values():
            threading.Thread(target=r.loop, daemon=True).start()
        self.log("motor", "motor iniciado (caos pausado)")

    def set_running(self, on: bool):
        self.running = on
        now = time.time()
        for r in self.runners.values():
            r.next_attack = now + 5
        self.log("motor", "caos retomado" if on else "caos pausado", "warn" if on else "info")

    def snapshot(self):
        return dict(running=self.running, dry_run=self.dry_run,
                    targets=[r.snapshot() for r in self.runners.values()],
                    logs=list(self.logs)[:100])
