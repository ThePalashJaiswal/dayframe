# DAYFRAME

An AI-powered planner for professional work. It takes handwritten notes, typed instructions and text dictated through Wispr Flow, and turns them into a reviewed, date-wise plan you can act on.

**Upload → Interpret → Review → Plan → Execute → Update**

---

## How it works

| Layer | Responsibility |
|---|---|
| **Interpretation (Claude)** | Reads handwriting and text and returns a *change set*: new tasks, updates to existing tasks, notes, conflicts and clarifications. It reports what it found and never decides dates by itself. |
| **Normalisation** | Checks every field. Invalid or past dates are flagged, unknown task IDs are rejected, and nothing is dropped. |
| **Review (you)** | You edit or untick anything before it is saved. Images stay visible for checking. |
| **Scheduler (deterministic)** | Places tasks within your working days, capacity and buffer. It respects deadlines and dependencies, never moves a date you fixed (📌), and flags anything it cannot fit. |
| **Confirm (you)** | You see proposed date changes and confirm them before they are written. |

Why a rule-based scheduler instead of letting the AI schedule: the results are repeatable and testable, and the scheduler can never make up a date. The AI handles the part that needs judgement, which is understanding what you meant.

### One engine for every input
Images, typed text and dictated text all go to `dayframe/ai/engine.py::interpret`. The engine also receives your current active tasks, so instructions like *"Move the marketing review to Friday"* or *"Mark the university proposal as completed"* become **updates**, not duplicates.

### Nothing is silently discarded
Reminders, ideas, context, unmatched instructions, conflicts and clarification questions are saved to **Notes** (shown on the Dashboard).

---

## Project structure

```
dayframe/
├── app.py                      # entry point: page config, password gate, navigation
├── screens/                    # thin page files (one per sidebar item)
├── dayframe/
│   ├── config.py               # secrets / env (never logged)
│   ├── models.py               # Task, Settings, enums
│   ├── sample_data.py          # demo tasks
│   ├── export.py               # CSV, printable agenda, backups
│   ├── db/
│   │   ├── schema.sql          # SQLite schema
│   │   ├── schema_postgres.sql # identical Postgres schema
│   │   ├── database.py         # one adapter: SQLite or Postgres, reconnects, atomic transactions
│   │   └── repository.py       # all reads/writes, audit trail, backup/restore
│   ├── ai/
│   │   ├── prompts.py          # system prompt + structured tool schema
│   │   ├── engine.py           # Claude call (vision + tool use), error handling
│   │   └── demo.py             # rule-based engine for demo mode
│   ├── core/
│   │   ├── images.py           # validation, EXIF rotation, resize, quality warnings
│   │   ├── normalise.py        # raw output → validated ChangeSet
│   │   ├── dedupe.py           # local duplicate safety net
│   │   ├── changes.py          # apply approved ChangeSet
│   │   ├── scheduler.py        # agenda placement + day timeline
│   │   └── dates.py            # time-zone aware dates
│   └── ui/
│       ├── theme.py            # design tokens + CSS
│       ├── components.py       # task rows, edit dialog, schedule preview
│       ├── state.py            # cached DB connection, settings
│       └── views/              # dashboard, plan, agenda, all_tasks, completed, settings
├── scripts/migrate.py          # copy a local .db or JSON backup into Postgres, verified
└── tests/                      # 59 tests, run on both SQLite and a real Postgres server
```

---

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # add your key, or skip for demo mode
streamlit run app.py
```

Without an API key the app runs in **demo mode**. A rule-based parser handles typed text, including updates to existing tasks. Image uploads return *labelled sample tasks* and do not read your image. To try it quickly, go to Settings → **Load sample data**.

### Tests
```bash
pip install pytest
pytest -q                                                    # SQLite
TEST_DATABASE_URL=postgresql://localhost/dayframe_test pytest -q   # + Postgres (use a throwaway database: tests drop its tables)
```
These cover the following: image upload validation, extraction (demo plus a mocked Claude call), typed instructions, combined inputs with duplicate merging, agenda generation, edits to existing tasks, persistence across a browser refresh, dashboard updates, the password gate, and AI failure being reported as a failure.

---

## Storage — why your data survives redeploys

| `DATABASE_URL` in Secrets | Where data lives | Survives restart / redeploy |
|---|---|---|
| Set (Neon Postgres) | Neon's servers | ✅ Yes |
| Not set | Local SQLite file | ❌ No — on Streamlit Cloud the app shows a red warning on every page |

Built-in safeguards:
- **No silent fallback.** If `DATABASE_URL` is set but can't be reached, the app shows "Can't reach your database" with a **Try again** button. It never quietly switches to a temporary local file, so your data can't end up split between two places.
- **Neon sleep handled.** Neon's free plan puts the database to sleep after 5 idle minutes and closes the connection. DAYFRAME reopens it and retries automatically.
- **All-or-nothing saves.** Applying a plan, completing a recurring task and confirming a schedule each save completely or not at all.
- **Credentials never displayed.** Error messages leave out passwords and connection strings.

---

## Deploy: step by step

### 1. Claude API key
At console.anthropic.com, go to **Billing** and add credits. Then go to **API Keys → Create Key** and copy the `sk-ant-…` value.

### 2. Free Neon database (5 min, no card)
1. Sign up at **neon.tech**, using "Continue with GitHub" if you like.
2. **Create project.** Name: `dayframe`. Postgres version: the default. **Region: AWS US East (N. Virginia).** Streamlit Community Cloud servers appear to run in the US, and each page makes several database calls, so putting the database near the *app server* keeps pages fast. Your own location doesn't matter here.
3. On the project dashboard, click **Connect**, keep the defaults and copy the connection string. It starts with `postgresql://` and ends with `sslmode=require`.
4. That's it: DAYFRAME creates its own tables on first start.

### 3. Code on GitHub (private)
```bash
cd dayframe
git init && git add . && git commit -m "DAYFRAME v1"
git branch -M main
git remote add origin https://github.com/<you>/dayframe.git
git push -u origin main
```
Use git or GitHub Desktop rather than browser drag-and-drop, which can skip `.streamlit/` and `.gitignore`. Check that `secrets.toml` is **not** in the repo.

### 4. Create the Streamlit app
1. On **share.streamlit.io**, sign in with GitHub and allow access to private repos.
2. Click **Create app** and fill in: repo `dayframe`, branch `main`, file `app.py`.
3. Open **Advanced settings**, set Python **3.12**, and paste into **Secrets**:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   DAYFRAME_MODEL = "claude-sonnet-5-5"
   APP_PASSWORD = "a-long-password"
   DATABASE_URL = "postgresql://...neon.tech/neondb?sslmode=require"
   ```
4. Click **Deploy**. The first build takes 2–5 minutes.

### 5. Verify (2 min)
- Sign in. The sidebar footer should show **Claude · claude-sonnet-5-5** and **🟢 Neon PostgreSQL (…)**.
- **Settings → Storage** should say *"survives redeploys and restarts"*.
- **Redeploy test:** add one task, go to Manage app → ⋮ → **Reboot app**, sign in again, and check that the task is still there.

### Moving existing data in
- From a **JSON backup**: open Settings → *Restore from a JSON backup* on the new deployment.
- From a **local `.db` file**: `python scripts/migrate.py --from data/dayframe.db --to "<DATABASE_URL>"`. Task numbers, history and settings are kept. Row counts are checked afterwards, and the script refuses to overwrite a database that already has tasks unless you add `--replace`.

### Updating the app later
`git push`. The app rebuilds itself and your data stays in Neon.

### Free-tier limits (Neon, Nov 2026)
1 GB storage per project and 100 compute-hours per month, with the database sleeping after 5 idle minutes. A single person's task planner stays far below both limits. Waking from sleep adds a short delay to the first page load.

**Set `APP_PASSWORD`.** Without it, anyone who has the URL can read your work notes.

---

## Settings
Working days (Mon–Sat by default), working hours, daily task capacity, buffer percentage, default horizon, default task duration, time zone (Asia/Kolkata), Claude model and agenda start date can all be changed in the app without touching code.

## Exports
Tasks CSV · Agenda CSV · Printable daily agenda (HTML, opens the print dialog) · JSON backup (restorable, works across SQLite and Postgres) · raw SQLite file (local mode only).

## Extending
- **Calendar sync:** the scheduler outputs plain `{task_id: date}` assignments, and `day_timeline` produces time slots. Map these to Google or Outlook events in a new `integrations/` module.
- **Different model:** change `DAYFRAME_MODEL` or the value in Settings. Any vision-capable Claude model works.
