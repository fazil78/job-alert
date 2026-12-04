"""Where the GitHub token lives (NFR2): never in settings or the repo.

Order: the JOBALERT_GITHUB_TOKEN environment variable (the cloud check gets it from GitHub),
then the system keychain via the optional `keyring` package (macOS Keychain, Linux Secret
Service), then a file only this user can read (Linux without Secret Service).
"""
import os
import stat
from pathlib import Path

SERVICE, ACCOUNT = "job-alert", "github-token"
ENV = "JOBALERT_GITHUB_TOKEN"
FALLBACK = Path.home() / ".config" / "job-alert" / "token"

try:
    import keyring
except ImportError:      # optional: pip install jobalert[keychain]
    keyring = None


class SecretStore:
    def get_token(self):
        if os.environ.get(ENV):
            return os.environ[ENV]
        if keyring:
            try:
                value = keyring.get_password(SERVICE, ACCOUNT)
                if value:
                    return value
            except Exception:
                pass
        return FALLBACK.read_text().strip() if FALLBACK.exists() else None

    def set_token(self, token):
        if keyring:
            try:
                keyring.set_password(SERVICE, ACCOUNT, token)
                return "keychain"
            except Exception:
                pass
        FALLBACK.parent.mkdir(parents=True, exist_ok=True)
        FALLBACK.write_text(token)
        FALLBACK.chmod(stat.S_IRUSR | stat.S_IWUSR)
        return "file"

    def delete_token(self):
        if keyring:
            try:
                keyring.delete_password(SERVICE, ACCOUNT)
            except Exception:
                pass
        if FALLBACK.exists():
            FALLBACK.unlink()
