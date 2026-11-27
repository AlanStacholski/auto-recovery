#!/usr/bin/env bash
# Cria o serviço systemd "chaos-linux-app" (alvo Linux de laboratório) no WSL.
# Uso (no Windows):  wsl -d Ubuntu -u root -- bash wsl/setup_linux_target.sh [porta]
set -euo pipefail
PORT="${1:-18001}"

mkdir -p /opt/chaos-linux-app
cat > /opt/chaos-linux-app/app.py <<EOF
import json, socket
PORT = ${PORT}
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok" if self.path == "/health" else "alive",
                           "hostname": socket.gethostname()}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
EOF

cat > /etc/systemd/system/chaos-linux-app.service <<'EOF'
[Unit]
Description=auto-recovery lab target (HTTP)
After=network.target
# sem limite de reinícios: o caos derruba muitas vezes
StartLimitIntervalSec=0

[Service]
ExecStart=/usr/bin/python3 /opt/chaos-linux-app/app.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable chaos-linux-app
systemctl restart chaos-linux-app
systemctl is-active chaos-linux-app
