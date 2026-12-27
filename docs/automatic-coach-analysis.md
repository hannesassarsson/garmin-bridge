# Automatic Coach OS analysis

The `Coach OS analysis` GitHub Actions workflow is separate from `Garmin sync`. Every 15 minutes it checks recent activities with complete details, asks a cost-efficient Claude model for a structured Swedish training analysis, saves a `kind = pass` row in `public.coach_messages`, and sends the same report by email through Resend. The existing Supabase trigger should send the Coach OS push notification.

## Required GitHub Actions secrets

Add these under **Settings → Secrets and variables → Actions → Secrets**:

- `SUPABASE_URL`: Supabase project URL.
- `SUPABASE_SECRET_KEY`: backend Supabase secret key, never the publishable key.
- `ANTHROPIC_API_KEY`: Claude Console API key with API credits.
- `RESEND_API_KEY`: Resend API key.
- `COACH_EMAIL_TO`: destination email address.
- `COACH_EMAIL_FROM`: verified sender, such as an address on a domain verified in Resend.

Optional repository variable under **Settings → Secrets and variables → Actions → Variables**:

- `CLAUDE_MODEL`: model ID available to your Claude Console organization. Default is `claude-haiku-4-5-20251001` to keep per-pass analysis economical.

Do not put secrets in source code or commit them to GitHub. Keep all keys in Actions secrets.

## Safe rollout

1. Merge this change after review.
2. Add the required secrets above.
3. Verify the sender domain/address in Resend.
4. Run **Actions → Coach OS analysis → Run workflow** once.
5. Confirm the report appears in `public.coach_messages`, the existing push trigger sends a notification, and the email arrives.

iPhone push notifications require Coach OS to be added to the Home Screen and notifications to be enabled.

## Guardrails and limitations

- The worker does not modify Garmin sync code or the existing `garmin-sync.yml`.
- It only analyzes activities from the last seven days with `has_details = true`.
- It processes at most five sessions per run and skips sessions that already have a `kind = pass` report.
- Missing health metrics are stated as missing rather than invented.
- Email delivery failures are logged separately and do not prevent the Coach OS report/push flow.
- Production Supabase schema and trigger must be verified before enabling; this repository does not contain the live database configuration.
