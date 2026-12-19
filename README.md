# NCC College Management Platform — Render Fixed Edition

A single-college NCC public website and protected management portal. This edition includes the original portal features plus a Render-ready Gunicorn start command, health endpoint, persistent-disk path configuration, and protected delivery of internal media.

## Features

- Public homepage, public activity feed, activity detail pages, and public event list.
- Public activity posts with multiple image/video attachments; internal posts are hidden from public visitors.
- Cadet self-registration with pending approval; ANO/Admin can approve, reject, or suspend accounts.
- Roles: College Admin, ANO/CTO, SUO, JUO, and Cadet.
- SUO/JUO publishing permission can be granted individually by ANO/Admin.
- Role-aware dashboard, cadet search, events, attendance, notices, achievements, and personal records.
- CSV cadet export and audit log.
- Password hashing, CSRF validation, secure session cookie settings, and basic security response headers.
- SQLite database and local media storage with configurable paths.
- Gunicorn for Render production hosting; Waitress remains available for local Windows use.
- `/healthz` endpoint for host health checks.

## Local setup — Windows PowerShell

Extract the ZIP. Open PowerShell in the folder that directly contains `app.py` and `requirements.txt`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force .\instance, .\uploads
$env:SECRET_KEY = [guid]::NewGuid().ToString() + [guid]::NewGuid().ToString()
$env:NCC_ADMIN_REG = "ANO001"
$env:NCC_ADMIN_PASSWORD = Read-Host "Create a strong initial ANO password"
$env:COLLEGE_NAME = "PSV College of Engineering and Technology"
$env:NCC_UNIT = "5TN AIR SQN TECH NCC Salem"
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000. Initial ANO registration number is `ANO001`; use the password entered before first launch. The initial ANO account is created only when the database has no users. Changing `NCC_ADMIN_PASSWORD` later does not reset an existing account.

## Render deployment — recommended persistent setup

This repository contains `render.yaml`. To use it:

1. Create a **new GitHub repository** for this fixed edition. Extract this ZIP and upload the contents of the project folder (the files `app.py`, `requirements.txt`, and `render.yaml` must be at the repository root).
2. In Render, choose **New → Blueprint** and connect that GitHub repository.
3. Review the Blueprint resources. The Blueprint creates a Python web service, Gunicorn start command, `/healthz` health check, and a 1 GB persistent disk mounted at `/var/data`.
4. When prompted, set `NCC_ADMIN_PASSWORD` to a strong unique password. Do not put secrets in GitHub or in this README.
5. Deploy. Render will install `requirements.txt` (including Gunicorn) and run the configured start command.
6. Open the generated `onrender.com` URL and sign in with registration number `ANO001` and the password you supplied.

**Important hosting cost/storage note:** Render persistent disks require a paid web service. The included Blueprint uses the Starter plan and a persistent disk so the SQLite database and uploaded photos/videos survive redeploys. If you manually choose Render's Free plan, do not treat its local filesystem as permanent storage; the database and uploads can be lost on restart/redeploy. For a free demonstration, use sample data only and do not enter real cadet personal information.

### If deploying manually instead of using Blueprint

- Runtime: Python 3
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT app:app`
- Health check path: `/healthz`
- Environment variables:
  - `SECRET_KEY`: generate a long random secret in Render
  - `COOKIE_SECURE`: `1`
  - `NCC_ADMIN_REG`: `ANO001`
  - `NCC_ADMIN_PASSWORD`: a strong initial password
  - `COLLEGE_NAME`: `PSV College of Engineering and Technology`
  - `NCC_UNIT`: `5TN AIR SQN TECH NCC Salem`
  - `NCC_DATABASE_PATH`: `/var/data/ncc_portal.db`
  - `NCC_UPLOAD_DIR`: `/var/data/uploads`
- Attach a persistent disk mounted at `/var/data` (at least 1 GB to start).

## Roles and permissions

- **College Admin / ANO:** approve cadets, manage staff, content, events, attendance, notices, achievements, reports, and audit history.
- **SUO / JUO:** access management workflows; publishing requires an individual permission grant from ANO/Admin.
- **Cadet:** access personal records, notices, and profile after approval.
- **Public visitor:** view published public posts, their media, and public events only.
- New cadet registrations remain pending until approved by ANO/Admin.

## Backups and operations

Back up the SQLite database (`/var/data/ncc_portal.db`) and uploads directory (`/var/data/uploads`) together. Test restoring backups before relying on the system. Keep a separate copy of critical records. Avoid deleting the disk or database when redeploying.

## Production readiness and limitations

This is a deployable project foundation, not a security-certified or officially endorsed NCC system. Before real institutional use, arrange independent security testing, privacy/legal review, consent and media approval procedures, malware scanning for uploads, backup/restore drills, monitoring, and documented account recovery. It does not currently include email/SMS, password reset, MFA, certificate PDF generation, payments, video transcoding/CDN, or a native Android app. Obtain permission before publishing identifiable cadet photos/videos and avoid exposing sensitive personal data.
