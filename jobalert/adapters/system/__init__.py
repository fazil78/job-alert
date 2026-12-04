"""
The computer itself: where Job Alert is installed, its schedule and its on-demand web server.

    paths.py     Install: the folders, and install.json (port, version)
    mac.py       launchd agents and the Dock app
    linux.py     systemd user units and the app-menu entry
    ports.py     finding a free local port; recognising our own server
    lock.py      only one check at a time
"""
import sys

from .paths import Install


def manager(install):
    """The schedule manager for this computer."""
    if sys.platform == "darwin":
        from .mac import MacManager
        return MacManager(install)
    if sys.platform.startswith("linux"):
        from .linux import LinuxManager
        return LinuxManager(install)
    raise SystemExit("Job Alert runs on macOS and Linux.")


__all__ = ["Install", "manager"]
