@echo off
setlocal
set "REASONING_MODEL=%~dp0..\data\windows_model\windows-qwen-001\reasoning-lora-aligned-001\reasoning-q8_0.gguf"
set "REASONING_SHA256=85aa426aa1e2daf41bb29809e7e4d24b6407624724cc39f12d9a571e3aff9e36"
call "%~dp0Show-WindowsSecurityLab.cmd" --reasoning-prompt direct --reasoning-model "%REASONING_MODEL%" --reasoning-sha256 "%REASONING_SHA256%" %*
set "RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %RESULT%
