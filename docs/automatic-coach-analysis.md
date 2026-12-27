# Automatic Coach OS analysis

The `Coach OS analysis` GitHub Actions workflow is separate from `Garmin sync`.
It polls Supabase every 15 minutes, selects recent activities whose detail data is
available, asks the Claude API for a Swedish training report, and inserts a
`kind = pass` row into `public.coach_messages`. The existing database trigger
should then deliver the Coach OS push notification.

## Required GitHub Actions secrets

Add these under **Settings → Secrets and variables → Actions → Secrets**:

- `SUPABASE_URL`: the existing Supabase project URL.
- `SUPABASE_SECRET_KEY`: the backend Supabase secret key (`sb_secret_...`), not the publishable key.
- `ANTHROPIC_API_KEY`: a Claude Console Developer API key with available API credits.

Optional repository variable under **Settings → Secrets and variables → Actions → Variables**:

- `CLAUDE_MODEL`: model ID available to the Console organization. Defaults to `claude-sonnet-4-5-20250929`.

Do not put any secret in source code or commit it to GitHub. Never reuse the browser's
publishable Supabase key for this worker.

## Safe rollout

1. Merge this change after review.
2. Add the three required secrets before running the workflow.
3. Optionally set `CLAUDE_MODEL` to a model available in your Console.
4. Open **Actions → Coach OS analysis → Run workflow** to test once.
5. Confirm one new row in `public.coach_messages` and that the existing push
   trigger sends a notification. Push notifications on iPhone require Coach OS
   to be added to the Home Screen and notifications to be enabled.

The worker only analyzes activities from the last seven days, requires
`has_details = true`, processes at most five sessions per run, and checks for an
existing `kind = pass` report before calling Claude. It does not modify
`app.py`, Garmin authentication, or the existing `garmin-sync.yml` workflow.
It does not retroactively analyze older activities outside that seven-day window.
