# PyInstaller build spec. Run build-exe.bat or build-installer.bat (they build the web UI and the
# icon/version assets first: installer/make_assets.py).
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("keyring.backends")
    + collect_submodules("playwright")
    + collect_submodules("ptts")  # the character voices; imported only when a character first speaks
    + collect_submodules("realm")  # the Tavern's realm, built in when JobQuest is shared
    + ["pystray._win32", "numpy"]
)

a = Analysis(
    ["JobQuest.pyw"],
    pathex=["."],
    datas=[
        ("jobquest/static", "jobquest/static"),
        ("jobquest/prompts", "jobquest/prompts"),
        ("jobquest/services/squire/page.js", "jobquest/services/squire"),  # injected into application forms
        # Playwright's driver (Node + its package) for the Squire; it drives the user's installed Edge,
        # so no browser is bundled.
        *collect_data_files("playwright", excludes=["**/__pycache__/**"]),
    ],
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JobQuest",
    console=False,  # tray app: no console window
    icon="installer/assets/jobquest.ico",
    version="installer/assets/version_info.txt",  # name and version shown in Explorer's file properties
)
coll = COLLECT(exe, a.binaries, a.datas, name="JobQuest")
