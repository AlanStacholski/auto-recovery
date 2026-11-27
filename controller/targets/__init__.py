from .docker_target import DockerTarget
from .hyperv_target import HyperVTarget
from .linux_target import LinuxTarget
from .vmware_target import VMwareTarget

# Novos drivers (windows, proxmox) entram aqui.
DRIVERS = {
    DockerTarget.type_name: DockerTarget,
    LinuxTarget.type_name: LinuxTarget,
    HyperVTarget.type_name: HyperVTarget,
    VMwareTarget.type_name: VMwareTarget,
}


def build_target(cfg: dict):
    t = cfg["type"]
    if t not in DRIVERS:
        raise ValueError(f"tipo de alvo não suportado: {t}")
    return DRIVERS[t](cfg["name"], cfg)
