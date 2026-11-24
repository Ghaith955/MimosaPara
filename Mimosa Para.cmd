@echo off
rem ============================================================
rem  Mimosa Para - ouverture pour la caisse
rem  Ouvre Mimosa Para dans sa propre fenetre. Le bouton "Imprimer"
rem  d'une facture l'envoie directement a l'imprimante par defaut
rem  de Windows, sans fenetre d'impression.
rem  Changez l'adresse ci-dessous si Mimosa Para tourne sur un autre PC.
rem ============================================================
set URL=http://localhost:8000
set PROFILE=%LOCALAPPDATA%\Mimosa Para\navigateur

set EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe
if not exist "%EDGE%" set EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe
if not exist "%EDGE%" (
  echo Microsoft Edge est introuvable sur ce PC.
  pause
  exit /b 1
)

rem Profil separe : l'impression directe s'applique a cette fenetre seulement,
rem pas au navigateur habituel.
start "" "%EDGE%" --app=%URL% --kiosk-printing --user-data-dir="%PROFILE%" --no-first-run
