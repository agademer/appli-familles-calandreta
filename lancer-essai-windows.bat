@echo off
chcp 65001 >nul
title Appli Chivalet (essai sur cet ordinateur)
cd /d "%~dp0"
rem Version d'essai : familles inventées, rangées dans le dossier "donnees-essai" (jamais sur le vrai serveur).
set CHIVALET_DONNEES=%~dp0donnees-essai
set CHIVALET_URL=http://127.0.0.1:8000

if not exist ".venv\Scripts\python.exe" (
  echo Premiere fois : installation de l'appli, patientez une minute...
  py -3 -m venv .venv >nul 2>&1 || python -m venv .venv >nul 2>&1
  if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Python n'est pas installe sur cet ordinateur.
    echo Installez-le depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH", puis relancez ce fichier.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || ".venv\Scripts\python.exe" -m pip install --quiet .
  copy /y requirements.txt ".venv\requirements-installe.txt" >nul
)
rem Apres une mise a jour de l'appli : on installe seulement si les composants ont change (rare).
fc /b requirements.txt ".venv\requirements-installe.txt" >nul 2>&1
if errorlevel 1 (
  echo Mise a jour des composants de l'appli, patientez...
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
  copy /y requirements.txt ".venv\requirements-installe.txt" >nul
)
if not exist "%CHIVALET_DONNEES%\chivalet.db" (
  ".venv\Scripts\python.exe" -m chivalet donnees-exemple
)
echo.
echo  L'appli tourne : ne fermez pas cette fenetre. Pour arreter, fermez-la.
echo  Comptes d'essai : voir README.md (mot de passe : essai-chivalet)
echo.
start "" http://127.0.0.1:8000
".venv\Scripts\python.exe" -m chivalet demarrer
pause
