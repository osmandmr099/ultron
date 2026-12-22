!macro addFolderMenu KEY
  ${if} $LANGUAGE == 1055
    WriteRegStr HKCU "Software\Classes\${KEY}\shell\Ultron" "" "Ultron ile aç"
  ${else}
    WriteRegStr HKCU "Software\Classes\${KEY}\shell\Ultron" "" "Open with Ultron"
  ${endif}
  WriteRegStr HKCU "Software\Classes\${KEY}\shell\Ultron" "Icon" "$INSTDIR\Ultron.exe"
  WriteRegStr HKCU "Software\Classes\${KEY}\shell\Ultron\command" "" '"$INSTDIR\Ultron.exe" --open-folder "%V"'
!macroend

!macro customInstall
  !insertmacro addFolderMenu "Directory"
  !insertmacro addFolderMenu "Directory\Background"
!macroend

!macro customUnInstall
  DeleteRegKey HKCU "Software\Classes\Directory\shell\Ultron"
  DeleteRegKey HKCU "Software\Classes\Directory\Background\shell\Ultron"
!macroend
