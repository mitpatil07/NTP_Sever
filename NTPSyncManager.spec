# -*- mode: python ; coding: utf-8 -*-
a = Analysis(['main.py'], pathex=['.'], binaries=[], datas=[], hiddenimports=[],
             hookspath=[], runtime_hooks=[], excludes=['tkinter'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name='NTPSyncManager', debug=False, strip=False,
          upx=False,            # UPX often triggers antivirus warnings
          console=False,        # no black window
          uac_admin=True)       # Windows asks for Administrator automatically
