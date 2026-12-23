"""
Desktop shortcut for Glass HUD's UI, for someone who isn't comfortable
opening a terminal. Uses PowerShell's own WScript.Shell COM object —
no new Python dependency, no icon-generation step, just a .lnk file
pointing at `pythonw -m glasshud.ui` (pythonw, not python, so no
console window flashes up behind the glass window).
"""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path


class ShortcutError(Exception):
    pass


def create_windows_desktop_shortcut(name: str = "Glass HUD") -> Path:
    """Creates <Desktop>/<name>.lnk and returns its path. Raises
    ShortcutError (never a raw subprocess/OS exception) on any failure,
    with a message a non-technical user could act on."""
    if platform.system() != "Windows":
        raise ShortcutError(
            "Desktop shortcuts are only implemented for Windows right now — "
            "on another OS, create a launcher for `python -m glasshud.ui` by hand."
        )

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        # Still works, just flashes a console window briefly — better than
        # refusing outright over a cosmetic issue.
        pythonw = Path(sys.executable)

    # Ask Windows itself where Desktop actually is, rather than assuming
    # <home>/Desktop — that assumption breaks whenever Desktop is redirected
    # (OneDrive's "Backup known folders", a non-English locale, a sysadmin
    # policy), and the shortcut would then be created somewhere the user
    # never looks. [Environment]::GetFolderPath resolves all of those cases.
    script = (
        "$desktop = [Environment]::GetFolderPath('Desktop')\n"
        f'$target = Join-Path $desktop "{name}.lnk"\n'
        '$shell = New-Object -ComObject WScript.Shell\n'
        '$shortcut = $shell.CreateShortcut($target)\n'
        f'$shortcut.TargetPath = "{pythonw}"\n'
        '$shortcut.Arguments = "-m glasshud.ui"\n'
        f'$shortcut.WorkingDirectory = "{Path.home()}"\n'
        '$shortcut.Description = "Glass HUD - local AI shell"\n'
        '$shortcut.Save()\n'
        'Write-Output $target\n'
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise ShortcutError(
            result.stderr.strip() or "powershell reported a failure creating the shortcut"
        )
    target_line = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    if not target_line:
        raise ShortcutError(
            "powershell didn't report where it put the shortcut — "
            "it may not have been created."
        )
    return Path(target_line)
