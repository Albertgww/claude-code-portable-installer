# PyInstaller spec: builds a single, windowed, standalone ClaudePortable.exe
# Build with:  pyinstaller --clean --noconfirm ClaudePortable.spec

block_cipher = None

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    # Trim modules the app never uses to keep the exe small.
    excludes=["unittest", "pydoc", "pytest", "numpy", "pandas", "matplotlib", "PIL"],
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
    name="ClaudePortable",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,              # UPX increases antivirus false positives.
    runtime_tmpdir=None,    # Extract to the host's %TEMP%, never next to the exe on the USB.
    console=False,          # GUI app, no console window.
    icon="assets/icon.ico",
    version="version_info.txt",
)
