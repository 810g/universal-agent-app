Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!define PRODUCT "Universal Agent App"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\UniversalAgentApp"
Name "${PRODUCT}"
OutFile "../../downloads/Universal-Agent-App-Windows-x64-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Universal Agent App"
RequestExecutionLevel user
Icon "agent.ico"
ShowInstDetails show
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Windows x64 is required." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section "Desktop"
  SetShellVarContext current
  ; Own a fixed application directory, including for silent installations.
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\Universal Agent App"
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "runtime.json"
  File "install-runtime.ps1"
  SetOutPath "$INSTDIR\staging\app"
  File "../../kimi-workbench/*.py"
  File "../../kimi-workbench/style.qss"
  File "../../docs/images/agent.png"
  File "../../LICENSE"
  File "agent.ico"
  SetOutPath "$INSTDIR\staging\app\assets"
  File "../../kimi-workbench/assets/*"
  RMDir /r "$INSTDIR\staging\runtime"
  StrCpy $1 "runtime"
  SetOutPath "$PLUGINSDIR"
  ExecWait '"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -WindowStyle Hidden -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\install-runtime.ps1" -Stage "$INSTDIR\staging"' $0
  StrCmp $0 0 runtime_ok
    Goto failed
  runtime_ok:
  StrCpy $1 "activate"
  ; Switch versions on the same volume so a locked running copy stays usable.
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\previous"
  IfFileExists "$INSTDIR\previous\*.*" failed
  ClearErrors
  IfFileExists "$INSTDIR\current\*.*" 0 activate
  Rename "$INSTDIR\current" "$INSTDIR\previous"
  IfErrors failed
  activate:
  ClearErrors
  Rename "$INSTDIR\staging" "$INSTDIR\current"
  IfErrors 0 installed
  Rename "$INSTDIR\previous" "$INSTDIR\current"
  Goto failed
  installed:
  RMDir /r "$INSTDIR\previous"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\${PRODUCT}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk" "$INSTDIR\current\runtime\pythonw.exe" '-B "$INSTDIR\current\app\app.py"' "$INSTDIR\current\app\agent.ico"
  CreateShortCut "$DESKTOP\${PRODUCT}.lnk" "$INSTDIR\current\runtime\pythonw.exe" '-B "$INSTDIR\current\app\app.py"' "$INSTDIR\current\app\agent.ico"
  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${PRODUCT}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "0.3.0"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\current\app\agent.ico"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  Goto done
  failed:
  SetOutPath "$TEMP"
  RMDir /r "$INSTDIR\staging"
  FileOpen $2 "$TEMP\Universal-Agent-App-stage.log" w
  FileWrite $2 "$1 exit $0"
  FileClose $2
  MessageBox MB_ICONSTOP "Installation failed during $1. See %TEMP%\Universal-Agent-App-setup.log, close the app and retry." /SD IDOK
  SetErrorLevel 1
  Abort
  done:
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\${PRODUCT}.lnk"
  Delete "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk"
  RMDir "$SMPROGRAMS\${PRODUCT}"
  DeleteRegKey HKCU "${REGKEY}"
  RMDir /r "$INSTDIR\current"
  RMDir /r "$INSTDIR\previous"
  RMDir /r "$INSTDIR\staging"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
