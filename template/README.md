# Job Alert data

This private repository holds your Job Alert data: your settings, the jobs found for you,
your statuses and notes. The Job Alert app on your computer keeps it up to date.

- **Emails:** when your computer finds new matching jobs it adds a file under `alerts/`;
  the "Email new job matches" workflow turns it into an issue that mentions you, and GitHub
  emails you.
- **Cloud check:** once a day, if your computer hasn't checked in the last 12 hours (for example it's
  off), the "Cloud check" workflow checks for jobs here instead.
- **Your data stays yours:** nothing here is shared, and you can delete the repository at any
  time. Secrets (your GitHub token) are never stored here.

Please don't edit these files by hand; use the Job Alert app.
