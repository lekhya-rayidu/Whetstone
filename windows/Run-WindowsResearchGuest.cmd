@echo off
setlocal
pushd "%~dp0" >nul 2>&1
if errorlevel 1 exit /b 1
if defined WHETSTONE_PYTHON (
    "%WHETSTONE_PYTHON%" -B -m training_torch.windows_guest_research run %*
) else (
    py -3.11 -c "import sys" >nul 2>&1
    if errorlevel 1 (
        python.exe -c "import sys; sys.exit(sys.version_info[:2] != (3, 11))" >nul 2>&1
        if errorlevel 1 (
            echo Python 3.11 is required. Set WHETSTONE_PYTHON to the full Python executable path. 1>&2
            popd
            exit /b 1
        )
        python.exe -B -m training_torch.windows_guest_research run %*
    ) else (
        py -3.11 -B -m training_torch.windows_guest_research run %*
    )
)
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
