# Cloudflare Tunnel Setup (Local Machine Hosting)

This guide configures a standalone Cloudflare tunnel. It is not the active
`iLitSite` deployment procedure; use [Deployment Commands](../DEPLOYMENT_COMMANDS.md)
for the scheduled-task workflow and [Operational Recovery](../OPERATIONAL_RECOVERY_GUIDE.md)
for failures.

For the current site deployment, the Windows scheduled task `iLitSite` is the
primary site and tunnel process. After `git pull origin main`, restart it with
`Stop-ScheduledTask iLitSite; Start-ScheduledTask iLitSite`. The
`scripts\refresh_site.ps1` workflow below is only a fallback if that task has
been removed; do not run it while the task is installed.

## Prerequisites

- Domain is active in Cloudflare DNS
- Cloudflare Zero Trust access for your account
- Local project already runs on this machine
- Windows PowerShell

## One-Time Setup

Run from repo root:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_cloudflare_tunnel.ps1 -Hostname your.domain.com -TunnelName aicaselibrary-local -LocalPort 8070
```

What this does:

1. Installs cloudflared with winget if missing.
2. Opens Cloudflare login if needed.
3. Creates (or reuses) a named tunnel.
4. Creates DNS route from hostname to the tunnel.
5. Writes local tunnel config to `.cloudflared/config.yml`.

## Standalone App + Tunnel (Fallback Only)

```powershell
.\scripts\refresh_site.ps1
```

Then open:

- `https://your.domain.com`

`refresh_site.ps1` stops the current local app on port `8000` and any existing
Cloudflare Tunnel process, then starts both again. Leave its terminal open while
the site should be live; press `Ctrl+C` to stop the tunnel and its app process.

For the current deployment, open `https://www.ilit.ca`.

## If API Is Already Running Elsewhere

Use:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_local_with_tunnel.ps1 -SkipApiStart -LocalPort 8070
```

## Notes

- `.cloudflared/` is ignored by Git to avoid committing local tunnel config.
- Tunnel credentials are stored by cloudflared under your user profile.
- If you change local app port, re-run setup with `-LocalPort` so config stays aligned.
