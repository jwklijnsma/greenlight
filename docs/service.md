# Running as a service

```bash
sudo useradd --system --home /opt/greenlight greenlight
sudo git clone https://github.com/jwklijnsma/greenlight /opt/greenlight
cd /opt/greenlight && sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo chown -R greenlight: /opt/greenlight
```

`/etc/greenlight.env` (mode `0600`, owner `greenlight`):

```ini
GITHUB_TOKEN=github_pat_…
GITLAB_TOKEN=glpat-…
```

`/etc/systemd/system/greenlight.service`:

```ini
[Unit]
Description=greenlight - turn red PRs green with a local LLM
After=network-online.target
Wants=network-online.target

[Service]
User=greenlight
WorkingDirectory=/opt/greenlight
EnvironmentFile=/etc/greenlight.env
ExecStart=/opt/greenlight/.venv/bin/python greenlight.py daemon
Restart=on-failure
RestartSec=30
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/greenlight

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now greenlight
journalctl -u greenlight -f
```

Leave `push: false` for the first days and read the comments it posts; then set `push: true`.
