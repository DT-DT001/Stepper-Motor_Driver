# -*- mode: python ; coding: utf-8 -*-
"""Build the Windows console with the Qt Widgets and serial components it uses."""
from pathlib import Path
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable,
    VarFileInfo, VarStruct, VSVersionInfo,
)

from desktop import __version__ as version_text
version_tuple = tuple(int(part) for part in version_text.split(".")) + (0,)
resource = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_tuple, prodvers=version_tuple, fileType=1),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("ProductName", "WPDU"),
            StringStruct("FileDescription", "WPDU Stepper Motor Driver"),
            StringStruct("OriginalFilename", "WPDU.exe"),
            StringStruct("FileVersion", version_text),
            StringStruct("ProductVersion", version_text),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)


def needed(path):
    # PyInstaller's general Qt hooks also collect PDF, virtual keyboard and
    # QML plugins. This application uses QWidget painting and no QML.
    p = Path(path)
    if p.parts[0].lower() != "pyside6" or p.suffix.lower() != ".dll":
        return True
    name = p.name.lower()
    if "plugins" in p.parts:
        return name in {"qwindows.dll", "qoffscreen.dll", "qico.dll"}
    if name.startswith("qt6"):
        return name in {"qt6core.dll", "qt6gui.dll", "qt6widgets.dll",
                        "qt6serialport.dll", "qt6network.dll"}
    return name != "opengl32sw.dll"


a = Analysis(["run.py"])
a.binaries = [entry for entry in a.binaries if needed(entry[0])]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="WPDU", console=False, upx=False, version=resource,
    icon=str(Path(SPECPATH) / "build" / "pump.ico"),
)
