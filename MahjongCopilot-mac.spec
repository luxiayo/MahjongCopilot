# -*- mode: python ; coding: utf-8 -*-
# macOS .app build spec for MahjongCopilot
# BUNDLE lays out the .app: exe in Contents/MacOS, libs in Contents/Frameworks.
# Data folders (models/, resources/, custom/browser.yaml, libriichi3p/*.so) are
# copied into Contents/ by scripts/build_mac_app.sh (sub_folder resolves there).
import os

SITE = 'venv/lib/python3.12/site-packages'
ICON = 'build/icon.icns' if os.path.exists('build/icon.icns') else None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        # playwright node driver, resolved at runtime relative to the playwright package
        (f'{SITE}/playwright/driver', 'playwright/driver'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MahjongCopilot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MahjongCopilot',
)

bundle = BUNDLE(
    coll,
    name='MahjongCopilot.app',
    icon=ICON,
    bundle_identifier='com.github.latorc.MahjongCopilot',
)
