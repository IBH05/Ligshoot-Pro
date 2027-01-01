; Lo propio de QuickSnap dentro del instalador de Tauri.

; Espera a que un programa de la carpeta se cierre: mientras siga abierto, no se
; puede escribir en él.
!macro QuickSnapWaitFor file
  ${If} ${FileExists} "${file}"
    StrCpy $R8 0
    ${Do}
      ClearErrors
      FileOpen $R9 "${file}" a
      ${IfNot} ${Errors}
        FileClose $R9
        ${ExitDo}
      ${EndIf}
      IntOp $R8 $R8 + 1
      ${If} $R8 > 80
        Abort "No se pudo cerrar ${file}. Cierra QuickSnap y prueba otra vez."
      ${EndIf}
      Sleep 250
    ${Loop}
  ${EndIf}
!macroend

; La isla, el motor y el corrector se cierran solos al faltar la app.
!macro QuickSnapClose
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  !insertmacro QuickSnapWaitFor "$INSTDIR\isla.exe"
  !insertmacro QuickSnapWaitFor "$INSTDIR\motor\motor.exe"
  !insertmacro QuickSnapWaitFor "$INSTDIR\corrector\runtime\bin\java.exe"
!macroend

; Enteras: los restos de otra versión las estropearían.
!macro QuickSnapRemoveParts
  ${If} ${FileExists} "$INSTDIR\motor\motor.exe"
    RMDir /r "$INSTDIR\motor"
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\corrector\lib\corrector.jar"
    RMDir /r "$INSTDIR\corrector"
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro QuickSnapClose
  !insertmacro QuickSnapRemoveParts
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro QuickSnapClose
  !insertmacro QuickSnapRemoveParts
  ${If} $UpdateMode <> 1
    ; El arranque con Windows, si es el de esta carpeta y no el de otra copia.
    ReadRegStr $R8 HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "QuickSnap Prototipo"
    StrLen $R7 $INSTDIR
    StrCpy $R9 $R8 $R7
    StrCpy $R6 $R8 $R7 1
    ${If} $R9 == $INSTDIR
    ${OrIf} $R6 == $INSTDIR
      DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "QuickSnap Prototipo"
    ${EndIf}
  ${EndIf}
!macroend

; «Eliminar los datos de la aplicación» incluye los modelos de traducción.
!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    SetShellVarContext current
    RMDir /r "$APPDATA\QuickSnap\models"
    RMDir /r "$APPDATA\QuickSnap\lens"
    Delete "$APPDATA\QuickSnap\quicksnap.log*"
    RMDir "$APPDATA\QuickSnap"
  ${EndIf}
!macroend
