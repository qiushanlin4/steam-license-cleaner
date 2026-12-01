# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — builds a single-file ``slc.exe``.

    pyinstaller --clean --noconfirm slc.spec

Output: ``dist/slc.exe`` (Windows) or ``dist/slc`` (Linux/macOS).
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

block_cipher = None

a = Analysis(
    [str(SRC / "slc" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[],
    hiddenimports=["websocket"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "pandas", "numpy", "matplotlib"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="slc",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
