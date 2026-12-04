"""The text the app copies for Claude: building a reader for a company the person added (FR11)."""

APP = "https://github.com/fazil78/job-alert"


def reader_prompt(companies, settings):
    names = "\n".join(f"- {c['name']}: {c.get('careers_url') or 'careers page address not known'}" for c in companies)
    where = (f"the private GitHub repository {settings.app.github_repo}" if settings.app.storage == "github"
             else "this computer (Job Alert's data folder)")
    return f"""Help me get Job Alert to read these companies' job pages:
{names}

Job Alert is open source: {APP}. Read CLAUDE.md there first; it explains how readers work and the rules.

For each company:
1. Open its careers page and find where the job list really comes from.
2. If it is a job board Job Alert already reads, tell me the careers page address to add in the app (Companies, Add a company). That needs no new code.
3. If it needs a new reader, write it as CLAUDE.md describes, with a recorded sample and a test.
4. Never work around a site that blocks automated visits. Tell me instead, and I'll check it myself.

My data is in {where}. Don't change anything there without asking me, and never ask for or print my access token."""
