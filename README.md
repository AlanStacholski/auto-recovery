# 🛡️ Resilient System: Chaos & Auto-Recovery

![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?style=for-the-badge&logo=prometheus&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?style=for-the-badge&logo=grafana&logoColor=white)
![PowerShell](https://img.shields.io/badge/PowerShell-5391FE?style=for-the-badge&logo=powershell&logoColor=white)

> *"Robust systems are not those that never fall, but those that get back up on their own before the customer notices."*

This project is a practical implementation of **Chaos Engineering** and **Observability**. The goal is to prove the effectiveness of *Self-Healing* architectures in containerized environments, monitoring metrics in real-time while deliberately injecting critical failures.

---

## ⚡ Why is this project relevant?

Most portfolio projects focus only on application development ("Happy Path"). This project focuses on **Operations and Resilience**, simulating the real world where failures are inevitable.

It demonstrates critical competencies:
1.  **SRE (Site Reliability Engineering) Mindset:** Accept that failure will occur and design the system to handle it automatically.
2.  **DevOps Culture:** It's not enough to "code"; you must ensure the system sustains itself in production without manual intervention at 3 AM.
3.  **Real Observability:** Monitoring isn't just checking if the server is on, but understanding recovery time (MTTR) and endpoint health via data.
4.  **Complex Problem-Solving:** Dealing with native orchestrator behaviors, such as *CrashLoops* and *Exponential Backoff*.

---

## 🧠 The Technical Challenge

The premise seems simple: kill a container and watch it come back. However, in practice, we face the **Exponential Backoff** behavior of Docker.

### The Problem
If a script kills the container repeatedly without pauses, Docker enters protection mode, delaying restart (10s, 20s, 40s...). This generates false negatives in tests and instability in metrics.

### The Solution ("Smart Chaos")
I developed a failure injection script (`smart_chaos.ps1`) that acts as a **chaos-aware orchestrator**:
1.  **Monitors State:** It checks the Docker Daemon before striking.
2.  **Respects the Cycle:** If the container is `restarting` or `exited`, the script waits.
3.  **Surgical Attack:** The `kill` command is only fired when the application is provably healthy (`running`).

---

## 🚀 How to Run

### Prerequisites

* Docker and Docker Compose installed.

### 1. Initialize the Infrastructure

Bring up the application and monitoring stack:

```bash
docker-compose up -d --build

```

### 2. Configure Observability

1. Access Grafana at `http://localhost:13000` (admin/admin).
2. The Prometheus data source and dashboard are provisioned automatically.
3. Import the Dashboard or create a panel with the query: `up{job="chaos_app"}`.

### 3. Start the Chaos

Execute the intelligent script (Windows/PowerShell) that brings down the application randomly:

```powershell
.\smart_chaos.ps1

```

*The terminal will show monitoring logs, the attack, and wait for recovery.*

---

## 📊 Key Metrics

During chaos engineering test execution, the following metrics were observed on the Dashboard:

| Metric | Description | Result |
| --- | --- | --- |
| **Uptime** | Service availability | 99.9% (Immediate recovery) |
| **MTTR** | Mean Time To Recovery | ~3 to 5 seconds |
| **Crash Loops** | Continuous failure cycles | Mitigated by script logic |

---

## 💡 Learnings

1. **Observability is not optional:** Without Prometheus, we wouldn't know the difference between a "network hiccup" and a "dead process".
2. **Graceful Shutdown vs Hard Kill:** Using `docker kill` simulates the worst case (power loss/kernel panic), proving that `restart: always` is an effective last line of defense.
3. **Docker Healthchecks:** Recovery is only considered "complete" when the `/health` endpoint responds with 200 OK, not just when the container starts.

---

## 📂 Project Structure

```text
.
├── main.py            # Victim API (FastAPI)
├── Dockerfile         # Container Definition (with curl for healthcheck)
├── docker-compose.yml # Orchestration and Auto-Recovery
├── prometheus.yml     # Scrape Configuration
├── smart_chaos.ps1    # The Intelligent Chaos Agent
└── README.md          # Documentation

```

---

**Author:** [Alan J Stacholski Júnior]
*Project developed to demonstrate SRE and DevOps competencies.*

---

## 🎛️ Painel de Controle Multi-Alvo (v2)

Um painel web (`http://localhost:18080`) centraliza o caos e o controle de **vários tipos de alvo** com a mesma interface, com o Grafana embutido.

| Função | Docker | Linux (systemd via WSL/SSH) | VMware (vSphere API) | Hyper-V (PowerShell) |
|---|---|---|---|---|
| Iniciar | `docker start` | `systemctl start` | PowerOn | `Start-VM` |
| Parar | `docker stop` | `systemctl stop` | ShutdownGuest → PowerOff | `Stop-VM` |
| Reiniciar | `docker restart` | `systemctl restart` | ResetVM | `Restart-VM` |
| Pausar / Retomar | `pause/unpause` | `SIGSTOP/SIGCONT` | Suspend / PowerOn | `Suspend-VM/Resume-VM` |
| Derrubar (falha) | crash do processo | `SIGKILL` | PowerOff (cabo puxado) | `Stop-VM -TurnOff` |
| Reinício automático | restart policy | `Restart=always/no` | watchdog do motor | watchdog do motor |

> VMware e Hyper-V não religam sozinhos uma VM desligada (HA age em falha de host; `AutomaticStartAction` só no boot). Por isso o motor faz papel de **watchdog**: religa VMs caídas, mas respeita VMs paradas manualmente no painel.

O driver VMware é testado contra o **vcsim** (simulador oficial do vCenter, incluso no `docker-compose`). O driver Hyper-V tem testes em `tests/` (`pytest`) e exige Windows Pro/Server para uso real.

Também é possível pausar/retomar o caos globalmente ou por alvo, e usar **dry-run**. O motor só ataca alvos saudáveis e mede o tempo até a recuperação (`chaos_recovery_seconds`), exportado para o Prometheus.

> Descoberta: no Docker atual, `docker kill` é tratado como parada **manual** e o restart policy não age. Para simular um crash real, o painel mata o processo de dentro do container (com `init: true`).

### Análises e relatórios
- **Análises:** gráficos interativos (tempo de recuperação por incidente, MTTR, disponibilidade e falhas ao longo do tempo) com filtro de período de 15 min a 30 dias e tooltips. Gráficos em SVG puro, sem dependências, com paleta categórica validada para daltonismo.
- **Relatórios:** PDF executivo (`reportlab`) e planilha Excel (`openpyxl`) com gráficos nativos, abas de incidentes e eventos.
- **Histórico:** incidentes e eventos são gravados em SQLite (`data/auto-recovery.db`), então as métricas sobrevivem a reinícios do painel.
- API: `GET /api/history?range=1h`, `GET /api/report.pdf?range=24h`, `GET /api/report.xlsx?range=7d`.

### Testes
```powershell
.\.venv\Scripts\python -m pytest -q tests
```

### Isolamento
O projeto roda numa stack Docker própria (`name: auto-recovery`, rede `auto-recovery-net`, containers `ar-*`) com portas exclusivas definidas em `.env`:

| Serviço | Porta |
|---|---|
| Painel de controle | 18080 |
| App alvo (Docker) | 18000 |
| Alvo Linux (WSL) | 18001 |
| Grafana | 13000 |
| Prometheus | 19090 |
| vcsim (VMware) | 18989 |

### Rodar
```powershell
.\start.ps1
```
Alvos ficam em `controller/config.yaml`. Novos drivers (Windows/WinRM, VMware, Hyper-V, Proxmox) entram em `controller/targets/`.
