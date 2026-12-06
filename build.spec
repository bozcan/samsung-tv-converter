# PyInstaller spec: one-folder build so ffmpeg.exe sits in bin\ next to the app
a = Analysis(
    ["app.py"],
    pathex=["."],
    datas=[("bin/ffmpeg.exe", "bin"), ("bin/ffprobe.exe", "bin")],
    excludes=["tkinter", "unittest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TVConverter", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="TVConverter")
