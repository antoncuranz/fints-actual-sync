# Consorsbank Sync

Import Consorsbank credit card transactions into Actual Budget. Each user has their own bank logins, card mappings, and sync runs. Users can share an Actual server while using different budgets and encryption passwords.

## Local development

Copy `.env.example` to `.env` and fill in the environment values. Generate a Fernet key once for a new installation. Keep the previous key when migrating.

```sh
cd backend
uv sync --locked
uv run --no-sync python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Run the full stack with `docker compose up --build`. For local development, set `DEV_USER` to a local username and open [http://localhost:3000](http://localhost:3000). The Actual HTTP API runs separately. Set its URL to an address reachable from the backend container.

The compose database runs PostgreSQL 19 in the `postgres` volume. Data from the earlier PostgreSQL 16 setup stays in the old `pgdata` volume. To keep it, dump it with a `postgres:16` container that mounts `pgdata` at `/var/lib/postgresql/data`, then restore the dump into the new database.

To run the frontend and backend outside containers, start PostgreSQL with `docker compose up -d db`. Set the database host in `.env` to `127.0.0.1` and use a reachable Actual API address. In separate terminals run the following commands.

```sh
cd backend
uv sync --locked
uv run --no-sync uvicorn app.main:create_app --factory --reload
```

```sh
cd frontend
npm ci
npm run dev
```

Vite proxies `/api` to the backend. Set `BACKEND_URL` for a different backend port. Python 3.15 and Node 22.12 or later are supported.

## Users and budgets

Every user authenticated by the proxy can see and select the budgets available to the shared `ACTUAL_API_URL` and `ACTUAL_API_KEY`. Anyone who can sign in can use an unencrypted budget. For an encrypted budget, the user provides its password when choosing an account. The app stores the password encrypted with that user's card mapping and reuses it for later syncs.

The backend serializes its calls to Actual HTTP API because that service switches between budgets in one client. If other applications use Actual HTTP API concurrently, give the sync app its own HTTP API instance connected to the same Actual server. The FinTS product ID is shared and each Consorsbank login has its own saved PIN.

During setup, click **Load bank accounts** to choose an IBAN returned by Consorsbank, or enter the card's IBAN manually. If prompted, approve in the Consorsbank app and click **Check approval**. Select the budget, enter its encryption password if required, and click **Load accounts** to choose the Actual account. **Sync now** fetches the last 30 days. The row menu lets you choose dates for a backfill. Sync approvals can be resumed from the dashboard until they expire; account discovery approvals must be completed in the setup dialog.

## Upgrade from Django

1. Stop the Django deployment and scheduled jobs. Finish or let pending approvals expire, then back up the database and configuration.
2. Keep the same `FERNET_KEY`. Set `MIGRATION_OWNER` to the exact username the auth proxy supplies for the existing operator.
3. For an existing PostgreSQL database, point `DATABASE_URL` at it. The backend runs Alembic during startup and serves requests after the migration commits. The migration keeps connection and mapping IDs, their original ciphertext, and the saved webhook. Pending Django sessions are discarded. Rehearse on a copy before upgrading the live database. Rollback to Django uses the pre-migration backup.
4. For a legacy SQLite database, run `alembic upgrade head` on an empty PostgreSQL database first. Then run `uv run --no-sync python -m app.import_sqlite /absolute/path/to/db.sqlite3` from `backend/` with the same environment. The importer reads the SQLite file without modifying it and preserves IDs and encrypted credentials.
5. Start the new containers behind the auth proxy, sign in as the migration owner, and check that the existing mapping syncs. Configure the scheduled caller as described below before resuming automation.

## Kubernetes

The [app manifests](deploy/app.yaml) expect the `consorsbank-sync` Secret to contain the backend environment variables. Set `BASE_URL` to the public origin and leave `DEV_USER` empty. The backend migrates the schema at startup. Its startup probe gives Alembic time to finish before Kubernetes begins liveness and readiness checks.

Expose the frontend through a trusted OAuth proxy, as in DollarBridge. Configure that proxy to overwrite `X-Auth-Request-Preferred-Username` with the authenticated username and forward it on every request. Restrict direct frontend and API access. The example network policies require the authenticated proxy pods to have the label `consorsbank-sync-access: auth-proxy`. Automation pods in the API namespace can use the label `consorsbank-sync-access: automation` to reach the backend service directly.

The backend serves `/health/live` for process liveness and `/health/ready` for database and schema readiness. The frontend has its own probes for nginx and the built entry point. Forgejo Actions runs Ruff, mypy, PostgreSQL integration tests, and frontend formatting, lint, and build checks before publishing the images. Pull requests from the repository publish `pr-<number>` and `sha-<short commit>` images for the PR head. Fork pull requests build without publishing. Only the default branch updates `latest`.

## Automation and dependency updates

The existing backend route `POST /internal/api/imports/sync-all/` takes an optional `start_date=YYYY-MM-DD` query parameter or URL-encoded form field. Configure `SERVICE_TOKEN` and send it as a bearer token. The response includes per-card results, including `tan_required` with a session ID or `busy` when that login already has a sync in progress.

For a trusted private backend service, `ALLOW_UNAUTHENTICATED_INTERNAL_SYNC=true` allows any client that can reach that service to trigger a sync when `SERVICE_TOKEN` is empty. The frontend proxies only `/api/`, keeping the internal route off the public frontend.

Set `WEBHOOK_URL` to receive an approval notification with a link back to that run. `WEBHOOK_TOKEN` is an optional bearer token for the notification receiver. If `WEBHOOK_URL` is empty, the app uses the migrated webhook configuration where available.

Renovate uses the checked-in [configuration](renovate.json) after the GitHub app is enabled for the repository. The FinTS fork remains pinned for manual review because the app approval flow depends on it.
