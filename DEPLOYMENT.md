# Deploying Recruitment Skills Analysis on a server

This guide covers a small Linux server (the examples use Ubuntu 24.04, but any
modern distribution works). A 1 CPU / 1 GB RAM instance is plenty for a
recruitment team; the LLM analysis runs on the provider's side.

> **Read this first — security.** The app stores candidate CVs (personal
> data). It has optional built-in HTTP Basic sign-in (`APP_PASSWORD`, see
> `.env.example`), but that is one shared password, not user accounts.
> Never expose it directly to the internet: put it behind a reverse proxy
> that provides **HTTPS** (and ideally its own login), bind the app itself
> to `127.0.0.1` so only the proxy can reach it, or keep it on a private
> network/VPN only. Before going live run
> `python3 scripts/deploy_check.py` and `python3 scripts/drills.py`;
> `GET /healthz` is a public health endpoint for load-balancer checks.

## Before you start

- A server you can SSH into, with a domain name (e.g.
  `recruitment.example.com`) whose DNS **A record points at the server**.
  HTTPS certificates require this.
- This source code copied to the server, e.g.:
  ```bash
  scp recruitment-skills-analysis-source.zip you@your-server:~/
  ssh you@your-server
  unzip recruitment-skills-analysis-source.zip
  cd recruitment-skills-analysis
  ```
- Optional: an LLM API key if you want LLM analysis instead of the built-in
  local engine. Configuration lives in a `.env` file:
  ```bash
  cp .env.example .env
  nano .env        # set LLM_API_KEY etc., or leave blank for the local engine
  chmod 600 .env   # it may contain a secret
  ```

## Option A — Docker Compose + Caddy (recommended)

Caddy gives you automatic HTTPS certificates with the least configuration.

```bash
# Install Docker (Ubuntu)
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo usermod -aG docker "$USER"   # log out and back in for this to apply

# Build and start the app (bound to 127.0.0.1:8000 only)
docker compose up -d --build
docker compose ps                 # should show "healthy" after a few seconds
curl http://127.0.0.1:8000/api/monitor
```

Then install Caddy (see https://caddyserver.com/docs/install), set a password,
and put it in front:

```bash
caddy hash-password               # copy the hash it prints
nano deploy/Caddyfile.example     # set your domain and paste the hash
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Visit `https://recruitment.example.com`, log in with the username in the
Caddyfile (`recruitment`) and the password you hashed. Caddy obtains and
renews the HTTPS certificate automatically.

Useful commands:

```bash
docker compose logs -f app        # follow logs
docker compose restart app        # restart
docker compose down               # stop (data survives in the volume)
```

## Option B — Docker Compose + nginx

Same app setup as Option A, but with nginx and Let's Encrypt:

```bash
sudo apt install -y nginx apache2-utils certbot python3-certbot-nginx
sudo htpasswd -c /etc/nginx/.htpasswd-recruitment recruitment
nano deploy/nginx.conf.example    # set your domain
sudo cp deploy/nginx.conf.example /etc/nginx/sites-available/recruitment-skills-analysis
sudo ln -s /etc/nginx/sites-available/recruitment-skills-analysis /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d recruitment.example.com   # adds HTTPS + auto-renewal
```

## Option C — No Docker: Python + systemd

```bash
# Dedicated user, app directory, and data directory
sudo useradd --system --home /opt/recruitment-skills-analysis recruitment
sudo mkdir -p /opt/recruitment-skills-analysis /var/lib/recruitment-skills-analysis
sudo cp -r . /opt/recruitment-skills-analysis/
cd /opt/recruitment-skills-analysis

# Virtual environment with the PDF dependency
sudo apt install -y python3-venv
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt

# Configuration (note HOST=127.0.0.1 so only the proxy can reach the app)
sudo tee /etc/recruitment-skills-analysis.env > /dev/null <<'EOF'
HOST=127.0.0.1
PORT=8000
DATABASE_PATH=/var/lib/recruitment-skills-analysis/recruitment.db
LLM_API_KEY=
LLM_MODEL=gpt-4o-mini
EOF
sudo chmod 600 /etc/recruitment-skills-analysis.env
sudo chown -R recruitment:recruitment /opt/recruitment-skills-analysis /var/lib/recruitment-skills-analysis

# Install and start the service
sudo cp deploy/recruitment-skills-analysis.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now recruitment-skills-analysis
systemctl status recruitment-skills-analysis
curl http://127.0.0.1:8000/api/monitor
```

Then add Caddy or nginx in front exactly as in Option A or B.
Logs: `journalctl -u recruitment-skills-analysis -f`.

## Firewall

Only SSH and the proxy should be reachable from outside. Port 8000 must stay
closed (the app is bound to localhost anyway — this is defence in depth):

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

## Backups

All data lives in one SQLite file. `deploy/backup.sh` makes a consistent
online backup and keeps the 14 most recent:

```bash
chmod +x deploy/backup.sh
./deploy/backup.sh docker ./backups                                     # Docker
./deploy/backup.sh /var/lib/recruitment-skills-analysis/recruitment.db ./backups   # systemd
```

Schedule it nightly with `crontab -e`:

```
15 2 * * * cd /path/to/recruitment-skills-analysis && ./deploy/backup.sh docker ./backups
```

Copy backups off the server (they contain CVs — encrypt them in transit and at
rest). **Restore** by stopping the app, replacing the database file with a
backup, and starting again; for Docker, copy the backup into the volume:

```bash
docker compose down
docker run --rm -v recruitment-skills-analysis_recruitment-data:/data \
  -v "$PWD/backups:/backups" alpine \
  cp /backups/recruitment-YYYYMMDD-HHMMSS.db /data/recruitment.db
docker compose up -d
```

(Check the exact volume name with `docker volume ls` — it is prefixed with
your project directory name.)

## Updating

```bash
./deploy/backup.sh docker ./backups   # always back up first
# replace the source with the new version, keeping your .env, then:
docker compose up -d --build
```

For systemd: replace the files in `/opt/recruitment-skills-analysis`, re-run
`.venv/bin/pip install -r requirements.txt`, then
`sudo systemctl restart recruitment-skills-analysis`.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `curl http://127.0.0.1:8000/api/monitor` fails | App isn't running: `docker compose logs app` or `journalctl -u recruitment-skills-analysis`. |
| Port 8000 already in use | Something else is on 8000. Change `PORT` in `.env` (and the proxy/compose mapping to match). |
| Browser shows 502 Bad Gateway | Proxy can't reach the app — check the app is up and the proxy points at `127.0.0.1:8000`. |
| Upload fails with 413 | Proxy body limit too small. The example configs allow 15 MB; make sure you used them. |
| PDF upload says install pypdf | The image/venv was built before `requirements.txt` was installed. Rebuild (`docker compose up -d --build`) or re-run pip install. |
| Analyses use the local engine unexpectedly | `LLM_API_KEY` isn't set in `.env`, or the LLM call failed and it fell back — check the AI Monitor's engine/model column. |
| HTTPS certificate fails | DNS doesn't point at the server yet, or ports 80/443 are blocked by the firewall. |
| Database permission errors (systemd) | `/var/lib/recruitment-skills-analysis` must be owned by the `recruitment` user. |

## Scaling notes

SQLite and a single app instance suit a small team. Do **not** run multiple
app replicas against the same database file. If usage grows beyond that, the
next step is moving storage to PostgreSQL and adding proper user accounts —
both are code changes, not configuration.
