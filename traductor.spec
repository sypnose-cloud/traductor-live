# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec - TraductorLive (Sypnose)
# TRES exes windowed (TraductorLive.exe, ChannelA.exe, ChannelB.exe)
# compartiendo UN dist onedir: dist/TraductorLive
# NUNCA onefile.

block_cipher = None

HIDDEN_IMPORTS = [
    # sounddevice necesita su paquete de datos con la DLL de PortAudio
    "sounddevice",
    "_sounddevice_data",
    "sounddevice._sounddevice_data",
    # websocket-client
    "websocket",
    "websocket._app",
    # keyring backend nativo de Windows (Credential Manager)
    "keyring",
    "keyring.backends",
    "keyring.backends.Windows",
    "win32ctypes.pywin32",
    # audio loopback
    "pyaudiowpatch",
    # UI primer arranque
    "tkinter",
]

EXCLUDES = [
    "matplotlib",
    "scipy",
    "pandas",
    "PIL",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
]

COMMON = dict(
    pathex=["src"],
    binaries=[],
    datas=[],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

a_launcher = Analysis(["src/launcher.py"], **COMMON)
a_channel_a = Analysis(["src/channel_a.py"], **COMMON)
a_channel_b = Analysis(["src/channel_b.py"], **COMMON)

pyz_launcher = PYZ(a_launcher.pure, a_launcher.zipped_data, cipher=block_cipher)
pyz_channel_a = PYZ(a_channel_a.pure, a_channel_a.zipped_data, cipher=block_cipher)
pyz_channel_b = PYZ(a_channel_b.pure, a_channel_b.zipped_data, cipher=block_cipher)

exe_launcher = EXE(
    pyz_launcher,
    a_launcher.scripts,
    [],
    exclude_binaries=True,
    name="TraductorLive",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

exe_channel_a = EXE(
    pyz_channel_a,
    a_channel_a.scripts,
    [],
    exclude_binaries=True,
    name="ChannelA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

exe_channel_b = EXE(
    pyz_channel_b,
    a_channel_b.scripts,
    [],
    exclude_binaries=True,
    name="ChannelB",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# UN COLLECT compartido: los tres exes conviven en dist/TraductorLive (onedir)
coll = COLLECT(
    exe_launcher,
    a_launcher.binaries,
    a_launcher.zipfiles,
    a_launcher.datas,
    exe_channel_a,
    a_channel_a.binaries,
    a_channel_a.zipfiles,
    a_channel_a.datas,
    exe_channel_b,
    a_channel_b.binaries,
    a_channel_b.zipfiles,
    a_channel_b.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TraductorLive",
)
