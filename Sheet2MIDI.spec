"""PyInstaller profile for the standalone Sheet2MIDI desktop application."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_all


project_dir = Path(SPECPATH)

oemer_datas, oemer_binaries, oemer_hiddenimports = collect_all("oemer")

datas = [
    (str(project_dir / "gui" / "assets"), "gui/assets"),
    *oemer_datas,
]

a = Analysis(
    [str(project_dir / "main.py")],
    pathex=[str(project_dir)],
    binaries=oemer_binaries,
    datas=datas,
    hiddenimports=[
        *oemer_hiddenimports,
        "core.omr.oemer_cli",
        "onnxruntime",
        "sklearn",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tensorflow"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Sheet2MIDI",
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
    name="Sheet2MIDI",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Sheet2MIDI.app",
        icon=None,
        bundle_identifier="app.sheet2midi.desktop",
        version="1.0.0",
        info_plist={
            "CFBundleDisplayName": "Sheet2MIDI",
            "NSHighResolutionCapable": True,
            "NSPrincipalClass": "NSApplication",
        },
    )
