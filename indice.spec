# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Indice desktop app (onedir), one spec for both systems.
#   macOS:   pyinstaller indice.spec  ->  dist/Indice.app
#   Windows: pyinstaller indice.spec  ->  dist/Indice/
import os
import re
import sys

# Read the version straight from pyproject.toml so the bundle stays in step with it.
with open("pyproject.toml", encoding="utf-8") as _fh:
    VERSION = re.search(r'^version\s*=\s*"([^"]+)"', _fh.read(), re.M).group(1)

# Ship the web UI, knowledge packs and default config next to the frozen package.
datas = [
    ("indice/static", "indice/static"),
    ("indice/profiles", "indice/profiles"),
    ("indice/config.json", "indice"),
]

# uvicorn resolves its loops/protocols lazily, so they must be pulled in by name.
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
]

# Heavy optional engines (ASR, NER, OCR) are not part of the desktop bundle.
excludes = [
    "faster_whisper",
    "ctranslate2",
    "spacy",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "torch",
]

# Use an app icon only if one has already been produced.
_icon_candidates = ["indice.icns", "indice/static/indice.icns"]
icon = next((p for p in _icon_candidates if os.path.exists(p)), None)

a = Analysis(
    ["indice/__main__.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Indice",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Indice",
)

# Wrap the onedir output as Indice.app on macOS only; Windows keeps dist/Indice/.
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Indice.app",
        icon=icon,
        bundle_identifier="com.thedayinfo.indice",
        version=VERSION,
        info_plist={
            "CFBundleShortVersionString": VERSION,
            "NSMicrophoneUsageDescription":
                "Indice utilise le micro pour transcrire un entretien en direct (écran TRANSCRIPTION).",
        },
    )
