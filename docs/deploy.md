# Deploy

Three ways, all running `greenlight serve` (web UI + poller) on port 8767. Ready-made files are
in [`deploy/systemd/`](https://github.com/jwklijnsma/greenlight/tree/main/deploy/systemd).

| | Files | Best for |
|---|---|---|
| **Podman Quadlet** (rootless) | `greenlight.container`, `greenlight.env.example` | RHEL / Fedora, auto-updates from GHCR |
| **systemd service** (venv) | `greenlight.service`, `greenlight.env.example` | a Proxmox LXC or VM without containers |
| **Docker** | `Dockerfile` / `ghcr.io/jwklijnsma/greenlight` | anything with Docker |

Tokens never go in `config.yaml`: podman secrets (Quadlet) or the root-only env file (service).

## Podman Quadlet

```bash
openssl rand -hex 24 | tr -d '\n' | podman secret create greenlight-token -
printf '%s' 'github_pat_…' | podman secret create greenlight-github -
# GitLab: printf '%s' 'glpat-…' | podman secret create greenlight-gitlab -  (and uncomment its Secret= line)

mkdir -p ~/.config/containers/systemd ~/.config/greenlight
cp deploy/systemd/greenlight.container ~/.config/containers/systemd/
install -m 600 deploy/systemd/greenlight.env.example ~/.config/greenlight/greenlight.env
$EDITOR ~/.config/greenlight/greenlight.env      # repos, model, OLLAMA_HOST

systemctl --user daemon-reload && systemctl --user start greenlight
loginctl enable-linger "$USER"                           # keep running without a login
systemctl --user enable --now podman-auto-update.timer   # daily image updates
```

Open `http://localhost:8767/?token=<token>`; the token again:
`podman secret inspect --showsecret --format '{{.SecretData}}' greenlight-token`.
Logs: `journalctl --user -u greenlight -f`.

!!! note "Ollama on the same host"
    The container reaches it at `host.containers.internal`; Ollama must listen on more than
    127.0.0.1: `systemctl edit ollama` → `Environment=OLLAMA_HOST=0.0.0.0`. Ollama on other
    machines (your V620 / RTX boxes): set `OLLAMA_HOST=http://192.168.1.206:11434,http://192.168.1.177:11434`
    in the env file.

## systemd service (no container)

```bash
sudo useradd --system --create-home --home-dir /var/lib/greenlight --shell /usr/sbin/nologin greenlight
sudo python3 -m venv /opt/greenlight
sudo /opt/greenlight/bin/pip install "greenlight[lint] @ git+https://github.com/jwklijnsma/greenlight"

sudo install -d -m 750 -o root -g greenlight /etc/greenlight
sudo install -m 640 -o root -g greenlight deploy/systemd/greenlight.env.example /etc/greenlight/greenlight.env
sudoedit /etc/greenlight/greenlight.env     # repos, model, OLLAMA_HOST + GREENLIGHT_WEB_TOKEN, GITHUB_TOKEN

sudo install -m 644 deploy/systemd/greenlight.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now greenlight
journalctl -u greenlight -f
```

The unit runs as the `greenlight` user with `ProtectSystem=strict`, `ProtectHome`,
`PrivateTmp`, and only `/var/lib/greenlight` writable (runs, state, clones). A full
`/etc/greenlight/config.yaml` is picked up automatically. No UI wanted? Change `ExecStart` to
`/opt/greenlight/bin/greenlight daemon`.

Update: `sudo /opt/greenlight/bin/pip install -U "greenlight[lint] @ git+https://github.com/jwklijnsma/greenlight" && sudo systemctl restart greenlight`.

## Docker

```bash
docker run -d --name greenlight --restart unless-stopped -p 127.0.0.1:8767:8767 \
  --add-host=host.docker.internal:host-gateway \
  -e GREENLIGHT_WEB_TOKEN="$(openssl rand -hex 24)" \
  -e GITHUB_TOKEN=github_pat_… -e GREENLIGHT_GITHUB_REPOS=owner/name \
  -v greenlight-data:/home/greenlight/.cache/greenlight ghcr.io/jwklijnsma/greenlight
```

Mount a config with `-v ./config.yaml:/etc/greenlight/config.yaml:ro`. The image runs as UID
1000 with GID 0 and works with OpenShift's random UIDs.

## Going live

Leave push off for the first days and read the comments it posts. Then switch on push in the
UI to try it, and set `GREENLIGHT_PUSH=true` (or `push: true`) to make it stick.
