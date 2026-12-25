# Deployment

**This computer.** `start.sh` or `start.bat`. It listens on 127.0.0.1 only.

**Docker.** `docker compose up --build -d`. Runs as an unprivileged user with a read-only file system and is published on this computer only. Data lives in the `izzat-data` volume.

**On a network.** Do all of these first:
1. Create a user in `SET`, so that sign-in is on.
2. Put it behind a reverse proxy with HTTPS.
3. Set `IZZAT_ALLOWED_HOSTS` to the name people will type.

It has not been load-tested or independently security-reviewed. Do not put it on the open internet.

**Backups.** Automatic every 12 hours into `data/backups`, seven kept. Copy the `data` folder, with `master.key`, somewhere else as well. To restore, stop the server and replace `izzat.db`.

**Desktop.** Install it from the browser menu ("Install page as app") for its own window. A signed native package has not been built.

**Updates.** Replace the code, delete `frontend/dist`, start again.
