# Sobe o auto-recovery isolado: stack Docker própria, alvo Linux no WSL e o painel.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Cria o .env a partir do exemplo na primeira execução
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Carrega as portas do .env (o docker compose também lê este arquivo)
Get-Content .env | Where-Object { $_ -match '^\s*([A-Z_]+)=(.*)$' } | ForEach-Object {
    if (-not (Test-Path "env:$($Matches[1])")) { Set-Item "env:$($Matches[1])" $Matches[2].Trim() }
}

Write-Host "1/3 Subindo stack Docker (projeto: $env:COMPOSE_PROJECT_NAME)..."
docker compose up -d --build

Write-Host "2/3 Preparando alvo Linux no WSL (porta $env:AR_LINUX_PORT)..."
wsl -d Ubuntu -u root -- bash wsl/setup_linux_target.sh $env:AR_LINUX_PORT

Write-Host "3/3 Iniciando painel em http://localhost:$env:AR_CONTROLLER_PORT"
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q -r controller\requirements.txt
# Credenciais do simulador vcsim (laboratório). Para vCenter real, defina antes de rodar.
if (-not $env:VMWARE_USER) { $env:VMWARE_USER = "user"; $env:VMWARE_PASSWORD = "pass" }
Set-Location controller
..\.venv\Scripts\python app.py
