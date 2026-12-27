# Coach OS automation

Coach OS uses separate workflows so the Garmin sync remains unchanged.

## Automatic jobs

- **Garmin sync:** runs on its existing schedule. After a successful sync, `Coach OS analysis` starts via `workflow_run`; there is no 15-minute polling loop.
- **Pass analysis:** analyzes new activities with details from the recent sync window, skips activities that already have a `kind = pass` report, and processes at most five sessions per run. It compares with up to 90 days of same-sport history and includes the latest historical baseline report when available.
- **Morning check:** scheduled for 08:30 Europe/Stockholm, with a manual `workflow_dispatch` option. It saves a `kind = morgon` report and attempts email delivery.
- **Evening check:** scheduled for 20:30 Europe/Stockholm, with a manual `workflow_dispatch` option. It saves a `kind = kvall` report and attempts email delivery.
- **Historical baseline:** run `Actions → Coach OS historical baseline → Run workflow` to summarize all activities available in `activity_overview` for the previous 120 days. It saves a `kind = vecka` report and attempts email delivery. The report is used as context for future pass analyses.
- **Offline tests:** `Coach OS tests` runs `pytest` on pushes to `main` and pull requests. Tests mock external APIs; they do not prove live Supabase, Claude, Resend, email, push, or Vercel integration.

## Required GitHub Actions secrets

Configure these in **Settings → Secrets and variables → Actions → Secrets**:

- `SUPABASE_URL`
- `SUPABASE_SECRET_KEY` (backend secret key; never the publishable key)
- `ANTHROPIC_API_KEY`
- `RESEND_API_KEY`
- `COACH_EMAIL_TO`
- `COACH_EMAIL_FROM`

Optional repository variable: `CLAUDE_MODEL`. The default is `claude-haiku-4-5-20251001`.

## Manual verification

1. Open the relevant workflow in GitHub Actions and click **Run workflow**.
2. Check the job log for report counts and any upstream errors.
3. Confirm the report appears in Coach OS and email arrives.
4. For push notifications, confirm the live Supabase trigger is configured for the report kinds `pass`, `morgon`, `kvall`, and `vecka`. The repository does not contain the live database trigger configuration, so this must be verified against the deployed database.
5. The Vercel manual-run buttons additionally require `COACH_GITHUB_TOKEN` in the `coach-os` Vercel project's environment variables.

## Guardrails and limitations

- The workflows never read or write `garmin_tokens`.
- The historical baseline only summarizes rows already present in `activity_overview`; it does not fetch new Garmin data.
- The 120-day baseline is limited to 500 activity rows and reports the number of records included. If more than 500 activities exist in the period, pagination should be added before treating it as complete.
- Reports are idempotent by same-day title for morning, evening, and baseline. Manual reruns skip if today's report already exists.
- Email failures are logged separately and do not roll back a saved report.
- Live database schema, push trigger, and end-to-end integrations still require runtime verification.
