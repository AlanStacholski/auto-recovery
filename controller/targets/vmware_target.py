"""VM VMware (vCenter ou ESXi) controlada pela API vSphere (pyvmomi).

Credenciais SEMPRE por variável de ambiente (nomes configuráveis):
  user_env: VMWARE_USER   password_env: VMWARE_PASSWORD
"""
import os
import ssl
import threading
import time

from .base import TargetError, WatchdogTarget

STATES = {"poweredOn": "running", "poweredOff": "stopped", "suspended": "paused"}


class VMwareTarget(WatchdogTarget):
    type_name = "vmware"

    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.server = cfg["server"]
        self.port = int(cfg.get("port", 443))
        self.vm_name = cfg["vm"]
        self.insecure = bool(cfg.get("insecure", False))   # True só em laboratório
        self.user = os.environ.get(cfg.get("user_env", "VMWARE_USER"), "")
        self.password = os.environ.get(cfg.get("password_env", "VMWARE_PASSWORD"), "")
        self._si = None
        self._vm = None
        self._lock = threading.Lock()

    def _prop(self, obj, path):
        """Lê uma propriedade via PropertyCollector (funciona entre versões de API,
        ao contrário do acesso direto obj.runtime... no pyvmomi 9 contra vSphere antigo)."""
        from pyVmomi import vmodl
        PC = vmodl.query.PropertyCollector
        spec = PC.FilterSpec(objectSet=[PC.ObjectSpec(obj=obj)],
                             propSet=[PC.PropertySpec(type=type(obj), pathSet=[path])])
        res = self._si.content.propertyCollector.RetrieveContents([spec])
        props = res[0].propSet if res else []
        return props[0].val if props else None

    # ---- conexão ------------------------------------------------------
    def _get_vm(self):
        from pyVim.connect import SmartConnect
        from pyVmomi import vim

        with self._lock:
            if self._vm is not None:
                try:
                    self._prop(self._vm, "name")  # sessão ainda válida?
                    return self._vm
                except Exception:
                    self._si = self._vm = None
            ctx = ssl._create_unverified_context() if self.insecure else None
            self._si = SmartConnect(host=self.server, port=self.port, user=self.user,
                                    pwd=self.password, sslContext=ctx)
            content = self._si.RetrieveContent()
            view = content.viewManager.CreateContainerView(content.rootFolder, [vim.VirtualMachine], True)
            try:
                for vm in view.view:
                    if vm.name == self.vm_name:
                        self._vm = vm
                        return vm
            finally:
                view.Destroy()
            raise TargetError(f"VM '{self.vm_name}' não encontrada em {self.server}")

    def _task(self, fn, timeout=120):
        task = fn()
        t0 = time.time()
        while str(self._prop(task, "info.state")) in ("queued", "running"):
            if time.time() - t0 > timeout:
                raise TargetError("tarefa vSphere excedeu o tempo limite")
            time.sleep(0.5)
        state = str(self._prop(task, "info.state"))
        if state != "success":
            err = self._prop(task, "info.error")
            raise TargetError(str(getattr(err, "msg", None) or err or state))

    # ---- estado e ações -----------------------------------------------
    def status(self):
        try:
            vm = self._get_vm()
            return STATES.get(str(self._prop(vm, "runtime.powerState")), "unknown")
        except Exception:
            return "unknown"

    def start(self):
        self._task(self._get_vm().PowerOnVM_Task)

    def stop(self):
        vm = self._get_vm()
        try:
            vm.ShutdownGuest()                     # desligamento limpo (precisa de VMware Tools)
            t0 = time.time()
            while str(self._prop(vm, "runtime.powerState")) != "poweredOff" and time.time() - t0 < 120:
                time.sleep(2)
            if str(self._prop(vm, "runtime.powerState")) == "poweredOff":
                return
        except Exception:
            pass
        self._task(vm.PowerOffVM_Task)             # sem Tools ou timeout: desliga na marra

    def restart(self): self._task(self._get_vm().ResetVM_Task)
    def pause(self):   self._task(self._get_vm().SuspendVM_Task)
    def resume(self):  self._task(self._get_vm().PowerOnVM_Task)
    def kill(self):    self._task(self._get_vm().PowerOffVM_Task)   # "puxar o cabo"
