# -*- mode: python ; coding: utf-8 -*-
import os

_datas = []
if os.path.exists('app.ico'):
    _datas.append(('app.ico', '.'))
if os.path.exists('assets'):
    _datas.append(('assets', 'assets'))
if os.path.exists('web_ui'):
    _datas.append(('web_ui', 'web_ui'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=_datas,
    hiddenimports=[
        'version',
        'ui_theme',
        'ui_dialogs',
        'ui_main_view',
        'ui_web_bridge',
        'webview',
        'win32_api',
        'layout_engine',
        'lock_manager',
        'overlays',
        'presets',
        'tray_icon',
        'tray_popup',
        'PIL',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageTk',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'numpy',
        'scipy',
        'pandas',
        'matplotlib',
        'psutil',
        'setuptools',
        'pkg_resources',
        'pytest',
        'unittest',
        'pydoc',
        'doctest',
        'xmlrpc',
        'PIL.ImageQt',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ZoneLock',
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
    uac_admin=True,
    icon=['app.ico'] if os.path.exists('app.ico') else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='ZoneLock',
)
