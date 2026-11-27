from .base import Target, run


class DockerTarget(Target):
    """Container Docker controlado pela CLI `docker`."""
    type_name = "docker"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.container = cfg["container"]
        # crash: mata os processos de dentro (exige `init: true`) -> Docker trata como falha e reinicia
        # signal: `docker kill` -> Docker moderno trata como parada MANUAL e não reinicia
        self.kill_mode = cfg.get("kill_mode", "crash")

    def _d(self, *args, timeout=30):
        return run(["docker", *args], timeout=timeout)

    def status(self):
        try:
            s = self._d("inspect", "--format", "{{.State.Status}}", self.container, timeout=10)
        except Exception:
            return "unknown"
        return {"exited": "stopped", "created": "stopped", "dead": "stopped"}.get(s, s)

    def start(self):   self._d("start", self.container)
    def stop(self):    self._d("stop", self.container)       # parada manual: Docker NÃO reinicia
    def restart(self): self._d("restart", self.container)
    def pause(self):   self._d("pause", self.container)
    def resume(self):  self._d("unpause", self.container)
    def kill(self):
        if self.kill_mode == "crash":
            try:
                self._d("exec", self.container, "sh", "-c", "kill -9 -1", timeout=15)
            except Exception:
                pass  # o exec morre junto com o container; o erro é esperado
        else:
            self._d("kill", self.container)

    def get_auto_restart(self):
        try:
            p = self._d("inspect", "--format", "{{.HostConfig.RestartPolicy.Name}}", self.container, timeout=10)
        except Exception:
            return False
        return p not in ("", "no")

    def set_auto_restart(self, enabled):
        self._d("update", "--restart", "always" if enabled else "no", self.container)
