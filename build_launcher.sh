#!/bin/sh
# Makes "Obby Tracker.exe" with whatever obbytracker/icon.ico is there now. Needs: apt-get install mingw-w64
set -e; cd "$(dirname "$0")"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; X=x86_64-w64-mingw32
cat > "$T/a.manifest" <<'M'
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0"><assemblyIdentity type="win32" name="ObbyTracker.App" version="1.0.0.0" processorArchitecture="amd64"/>
<dependency><dependentAssembly><assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="amd64" publicKeyToken="6595b64144ccf1df" language="*"/></dependentAssembly></dependency>
<trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges><requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
<application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings><dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware></windowsSettings></application></assembly>
M
cp obbytracker/icon.ico "$T/icon.ico"
cat > "$T/a.rc" <<'R'
1 ICON "icon.ico"
1 24 "a.manifest"
1 VERSIONINFO
FILEVERSION 1,0,0,0
PRODUCTVERSION 1,0,0,0
FILEOS 0x40004
FILETYPE 1
BEGIN
 BLOCK "StringFileInfo" BEGIN BLOCK "040904B0" BEGIN
  VALUE "FileDescription", "Obby Tracker"
  VALUE "ProductName", "Obby Tracker"
  VALUE "InternalName", "Obby Tracker"
  VALUE "OriginalFilename", "Obby Tracker.exe"
  VALUE "FileVersion", "1.0"
  VALUE "ProductVersion", "1.0"
 END END
 BLOCK "VarFileInfo" BEGIN VALUE "Translation", 0x409, 1200 END
END
R
(cd "$T" && $X-windres a.rc -O coff -o a.o)
$X-gcc -municode -DUNICODE -D_UNICODE -mwindows -Os -s -static -Wall -Wextra -o "Obby Tracker.exe" launcher.c "$T/a.o"
ls -l "Obby Tracker.exe"
