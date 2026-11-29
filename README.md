# Weekly Insights email · prototype

The email owner drops in the week's assets (positioning brief, blog post, email rules, call transcripts and the
previous email). The app writes the Weekly Insights draft and hands it over with the checks of its own draft, so the
owner can trust it and send it. A thin Marketing OS layer around it shows sources with owners, signals routed to their
owners, and the PMM approval hand-off.

Status: the email app and the Marketing OS layer are built (waves 0 to 4); the full README comes with the memo.
How it works: `docs/design.md`. What it must do: `docs/spec.md`. The "View as" team selector stands in for single
sign-on: it is not access control.

## Set up

```
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS or Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env          # then set GEMINI_API_KEY
```

## Test

```
pytest                          # offline, with the fake provider: no key and no network
pytest -m live                  # opt in: also calls the real model (needs GEMINI_API_KEY)
ruff check . && ruff format --check .
```
