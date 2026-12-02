"""Eastern (America/New_York) dates with no daily email.

On these dates the daily run still builds, commits and publishes the site, but
no daily email is built or sent through Brevo. The check runs in main.py
(nothing is built or held), scripts/send_daily_email.py, send_email.py and
curator.email_sender.send_campaign(). force_email does not override it: to
send on a listed date, remove the date here first.

Add dates as "YYYY-MM-DD" strings, one per line, with a short reason.
"""

EMAIL_SKIP_DATES = frozenset({
    "2026-12-04",  # Special video edition replaces the daily email
})
