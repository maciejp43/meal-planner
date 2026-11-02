# Meal planner

Private, single-owner meal planner: recipes, fixed weekly menu, pantry, minimum stock
and shopping lists. Polish UI, Python backend, vanilla HTML/JS.

## Local use

```sh
python3 scripts/serve.py
```

Open http://localhost:8000. Local mode uses atomic `data/*.json` files and needs no
external services. It has no authentication; bind it only to localhost.

## Hosted use

Vercel runs `api/index.py`; Neon Postgres stores all live JSON documents in one
transactional `meal_state` row. Writes lock the row, update the affected documents,
and commit before returning success. Deployments never overwrite hosted data.

Required Vercel environment variables:

- `DATABASE_URL`: automatically supplied by the Neon integration.
- `OWNER_EMAIL`: the only verified Google account allowed access.
- `GOOGLE_CLIENT_ID`: Google OAuth **Web application** client ID. Add the production
  app's exact HTTPS origin to its Authorized JavaScript origins. No client secret
  is needed for the Google Identity Services ID-token flow used here.
- `SESSION_SECRET`: random secret of at least 32 characters.
- `APP_ORIGIN` (optional): exact HTTPS origin allowed to submit browser writes;
  otherwise the current HTTPS request host is used.

Create the Google web client at https://console.cloud.google.com/auth/clients.
Use only the default sign-in scopes. The app verifies signed Google ID tokens,
audience, issuer, verified owner email and nonce before setting a Secure/HttpOnly
session cookie lasting 90 days, renewed on each visit. Missing configuration never enables public access. The login
screen shows that setup is pending until the client ID is configured.

`public/` contains only copied browser assets. `/data/*`, API reads/writes and backup
exports always pass through authentication; no personal JSON is served statically.
Credentials belong in ignored `.env.*` files and Vercel settings, never in Git.

Install hosted dependencies in a virtual environment:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python checks/run.py
```

Provision the database once, then explicitly initialize it:

```sh
vercel env pull .env.production.local --environment production
.venv/bin/python scripts/cloud_admin.py seed
```

`seed` refuses to overwrite existing hosted data. To bring online edits back into
local JSON before using local planning/cart tools:

```sh
.venv/bin/python scripts/cloud_admin.py backup --out /tmp/meal-backup.json
.venv/bin/python scripts/cloud_admin.py pull
```

A logged-in owner may also download `/api/export`. Hosted data is the source of
truth for the online app; editing local JSON or pushing a commit does not overwrite it.
Cart fill and purchase recording remain separately triggered tasks.

## Checks

The normal suite checks arithmetic, purchasing permissions, persisted edits and
Google authentication boundaries. To also verify real Postgres concurrency,
rollback and reseeding, use the opt-in test. It creates and deletes its own isolated
schema, never modifying the app's live table:

```sh
MEAL_CLOUD_TEST_ENV=.env.production.local .venv/bin/python checks/run.py
```

## Pantry

Ingredients are grouped by editable category and marked `Stałe` or `Obiad`.
Click a name or minimum to edit its category, fixed status and target in g/ml/szt.
Unknown targets stay unset. Replenishment buys the greater of the weekly requirement
and minimum stock, less compatible stock on hand. Unchecked `Kup` routes shortages
to personal shopping. Unknown recipe quantities remain explicitly incomplete.
