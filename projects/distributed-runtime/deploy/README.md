# Neural Systems Co-Design Lab Control Plane Deployment

Deploy the Neural Systems Co-Design Lab control plane on one dedicated Linux host that runs the workspace, Docker Engine, and Caddy. The service manages Docker coordinator and worker containers through the host Docker CLI; it must run as a restricted service account that is permitted to access Docker.

## Prerequisites

- Ubuntu or another systemd-based Linux host with Docker Engine and the Compose plugin.
- A DNS name such as `drt.example.com` pointing to the host.
- Caddy installed on the host and ports 80/443 reachable for certificate issuance.
- A GitHub OAuth application with callback URL `https://drt.example.com/api/v1/auth/callback`.
- The workspace checked out at `/opt/drt`, with `.venv`, managed tools, and frontend assets built.

## Install

1. Create the `drt` service account, grant it Docker access, and make it own `/opt/drt`.
2. Copy `control-plane.env.example` to `/etc/drt-control-plane.env`; set a real domain, OAuth credentials, strong session secret, and GitHub allowlist.
3. Install `drt-control-plane.service` to `/etc/systemd/system/`, then run `systemctl daemon-reload` and `systemctl enable --now drt-control-plane`.
4. Install `Caddyfile`, set `DRT_DOMAIN`, reload Caddy, and allow only SSH plus HTTPS through the firewall.
5. Run `drt doctor`, then open the configured HTTPS URL and sign in with an allowlisted GitHub account.

## Backup And Recovery

Back up `/opt/drt/.tools/control-plane`, `/opt/drt/.tools/runtime-reports`, and `/opt/drt/projects/distributed-runtime/scenarios/custom` daily. Stop the service before restoring the SQLite database. Completed jobs are historical records only; a job that is active during a restart must be treated as interrupted and launched again deliberately.

## Safety Model

The public service binds only to loopback. Caddy owns TLS. GitHub OAuth controls access, all state-changing API requests require a same-origin CSRF token, the action catalogue is fixed in code, and Docker Compose projects are unique per job and always removed after completion or cancellation.
