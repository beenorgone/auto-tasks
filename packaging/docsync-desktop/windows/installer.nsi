Unicode True
!include "MUI2.nsh"
!ifndef PAYLOAD
!error "PAYLOAD must name the staged Windows application directory"
!endif
!ifndef OUTPUT
!error "OUTPUT must name the installer executable"
!endif
Name "DocSync Kho"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\DocSyncWarehouse\App"
RequestExecutionLevel user
SetCompressor /SOLID lzma
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Set up and open DocSync Kho"
!define MUI_FINISHPAGE_RUN_FUNCTION "StartSetup"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
Section "DocSync Kho"
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}/*"
  CreateDirectory "$SMPROGRAMS\DocSync Kho"
  CreateShortcut "$DESKTOP\DocSync Kho.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\DocSync.ps1"'
  CreateShortcut "$SMPROGRAMS\DocSync Kho\DocSync Kho.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\DocSync.ps1"'
  CreateShortcut "$SMPROGRAMS\DocSync Kho\Connect Chrome Profile.lnk" "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$INSTDIR\DocSync.ps1" -ConnectBrowser'
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DocSyncWarehouse" "DisplayName" "DocSync Kho"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DocSyncWarehouse" "DisplayVersion" "0.2.0"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DocSyncWarehouse" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd
Function StartSetup
  Exec '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\DocSync.ps1" -Setup'
FunctionEnd
Section "Uninstall"
  ; Preserve the dedicated WSL runtime, source logs, documents and credentials.
  Delete "$DESKTOP\DocSync Kho.lnk"
  RMDir /r "$SMPROGRAMS\DocSync Kho"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DocSyncWarehouse"
  Delete "$INSTDIR\DocSync.ps1"
  Delete "$INSTDIR\bootstrap-wsl.sh"
  Delete "$INSTDIR\DocSync-Ubuntu.tar.gz"
  Delete "$INSTDIR\README.md"
  RMDir /r "$INSTDIR\chrome-extension\docsync-sources"
  RMDir "$INSTDIR\chrome-extension"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  MessageBox MB_OK "The app launcher was removed. Your WSL runtime, documents and logs remain in LocalAppData\DocSyncWarehouse. They were not deleted."
SectionEnd
