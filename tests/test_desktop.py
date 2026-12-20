import os
import subprocess
import sys

import pytest

from jobquest import desktop

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop features")


def test_desktop_shortcut_points_at_jobquest(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "_desktop_dir", lambda: tmp_path)  # never touch the real desktop
    path = desktop.create_shortcut()
    assert path == tmp_path / "JobQuest.lnk" and path.exists()
    script = "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK); $s.TargetPath + '|' + $s.Arguments"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                         env={**os.environ, "LNK": str(path)}).stdout.strip()  # fmt: skip
    target, args = out.split("|", 1)
    assert target.lower().endswith("pythonw.exe") and args.endswith('JobQuest.pyw"')  # source checkout launches the .pyw
    assert desktop.status()["shortcut"]["exists"] is True


def test_pointer_needs_a_tray():
    assert desktop.point_to_tray() == {"supported": False, "shown": False, "hidden": False, "autohide": False, "edge": "bottom"}
