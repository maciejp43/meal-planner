# Connect Instinct

Open https://meal-planner-delta-livid.vercel.app/site/instinct.html while signed in
with the owner's Google account. Create a key. The complete secret is shown only
once; copy it directly into Instinct's secure credential storage. The planner stores
only its hash. Revoking the key immediately disables its agent API access.

Send the following message after storing the credential (never include the secret
in this file, source control, a URL or ordinary chat):

> Połącz się z moim planerem: https://meal-planner-delta-livid.vercel.app.
> Klucz API masz w bezpiecznym magazynie danych dostępowych. Używaj nagłówka
> Authorization: Bearer <klucz>.
>
> Na początku KAŻDEGO zadania dotyczącego jedzenia pobierz GET
> https://meal-planner-delta-livid.vercel.app/api/agent/context.
> To aktualne źródło instrukcji i kontraktu API. Nie polegaj wyłącznie na pamięci.
>
> Obsługuj polecenia „zrób mi zakupy”, „co mam do jedzenia”, „odebrałem zakupy”,
> „zrobiłem shake”, „zjadłem obiad” i „zostało mi 200 g”. Domyślnie planuj na 4 dni,
> ale dopasuj długość i posiłki do mojego polecenia. Korzystaj z obliczeń strony.
> Gdy nie możesz czegoś ustalić z danych i moich preferencji, zapytaj mnie.
>
> Wypełniaj koszyk Frisco wyłącznie z listy online i kończ przed płatnością.
> Zapisuj zamówienie, odbiór zakupów, gotowanie i jedzenie jako osobne zdarzenia.
> Przy ponowieniu zapisu używaj dokładnie tego samego request_id i żądania.
>
> Najpierw sprawdź połączenie przez odczyt context oraz meals. Potwierdź, że masz
> dostęp i rozumiesz instrukcje. Test połączenia ma być tylko odczytem.

The signed-in Instinct page also contains this setup message and a copy button.
The integration is an HTTPS JSON API, not an MCP server. The context response
contains all paths, field types, mutation metadata requirements and error semantics.
A client can use these endpoints directly; no local server or computer is required.

# Operator notes

Agent data is stored in the existing transactional Postgres JSON documents:
agent_state.json (dated plans, prepared batches, orders, event history and request
ledger) and agent_access.json (credential hashes and revocation metadata). They are
initialized lazily on the first write. Existing production stock is not migrated or
replaced on deploy. Partial amounts become authoritative when a receipt, correction
or exact cooking action records them. Pantry items retain purchase pack metadata.

GET /api/agent/context is the entry point. All agent routes require a valid bearer
key or the owner browser session. Keys cannot access exports, raw documents,
legacy write endpoints, Google session management or key administration. Owner-only
key management routes use Google cookies and the existing same-origin checks.

All mutation endpoints require instruction_version, state_version and request_id.
The whole request, endpoint and result participate in deduplication. Successful IDs
are retained; uncertain network retries must reuse the identical body. On a known
409 stale_state rejection, re-read and revalidate before making a new request. A
409 business blocker means no stock mutation occurred. Responses with ask_user=true
require a user decision; technical validation errors may be corrected by the agent.

Undo restores only affected records and refuses to overwrite later conflicting
changes. Prepared batches preserve the recipe snapshot used at cooking time. API
writes and their ledger entries commit atomically under the existing database lock.
Four days is only the template endpoint's default. Plans can contain up to 1000
arbitrary dated entries and need not contain every meal type. Nutrition completeness
does not gate ingredient calculations. Explicit stock forms and units are retained;
no fuzzy product matching or inferred gram/millilitre conversion occurs.

Tests: MEAL_CLOUD_TEST_ENV=.env.production.local /tmp/meal-host-env/bin/python checks/run.py
The cloud checks create and drop isolated schemas; no test receipts or stock changes
are sent to the live owner's inventory. Instinct's own end-to-end Frisco execution
requires the user to connect its account and credential; it is not tested by this repo.
