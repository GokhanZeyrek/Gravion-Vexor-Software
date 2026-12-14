@echo off
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0server.py"
) else (
    where pyw >nul 2>nul
    if %errorlevel%==0 (
        start "" pyw "%~dp0server.py"
    ) else (
        start "" python "%~dp0server.py"
    )
)
