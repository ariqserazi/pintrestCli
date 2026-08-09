@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
set "MODEL_NAME=qwen3-64k"
set "MODELFILE=%PROJECT_DIR%\ollama\Modelfile.qwen3-64k"
set "SKILL_SOURCE=%PROJECT_DIR%\hermes\clipsearch-scout\SKILL.md"
set "PROJECT_URL_PATH=%PROJECT_DIR:\=/%"
set "LOCAL_DATABASE_URL=sqlite:///%PROJECT_URL_PATH%/data/clips.db"
set "LOCAL_DOWNLOAD_ROOT=%PROJECT_DIR%\data\downloads"
if not defined HERMES_HOME set "HERMES_HOME=%LOCALAPPDATA%\hermes"
set "SKILL_DIR=%HERMES_HOME%\skills\clipsearch-scout"
set "CHECK_ONLY=0"

if /I "%~1"=="--help" goto :usage
if /I "%~1"=="-h" goto :usage
if /I "%~1"=="--check" set "CHECK_ONLY=1"
if not "%~1"=="" if not "%CHECK_ONLY%"=="1" goto :bad_option
if not "%~2"=="" goto :bad_option

if not exist "%PROJECT_DIR%\pyproject.toml" goto :missing_project
if not exist "%MODELFILE%" goto :missing_model_file
if not exist "%SKILL_SOURCE%" goto :missing_skill

call :find_hermes
if "%CHECK_ONLY%"=="1" goto :check

echo.
echo ==^> Installing Hermes Agent when needed
if defined HERMES_EXE (
    echo Using %HERMES_EXE%
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "iex (irm https://hermes-agent.nousresearch.com/install.ps1)" || goto :hermes_install_failed
    set "PATH=%HERMES_HOME%\hermes-agent\venv\Scripts;%PATH%"
    call :find_hermes
    if not defined HERMES_EXE goto :hermes_path_failed
)

echo.
echo ==^> Installing Ollama when needed
call :find_ollama
if defined OLLAMA_EXE (
    echo Using %OLLAMA_EXE%
) else (
    where winget.exe >nul 2>&1 || goto :winget_required
    winget install --exact --id Ollama.Ollama --accept-package-agreements --accept-source-agreements || goto :ollama_install_failed
    set "PATH=%LOCALAPPDATA%\Programs\Ollama;%PATH%"
    call :find_ollama
    if not defined OLLAMA_EXE goto :ollama_path_failed
)

echo.
echo ==^> Selecting Python 3.10 or newer
call :find_python
if not defined PYTHON_EXE (
    where winget.exe >nul 2>&1 || goto :winget_required
    winget install --exact --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements || goto :python_install_failed
    call :find_python
    if not defined PYTHON_EXE goto :python_path_failed
)
echo Using %PYTHON_EXE%
"%PYTHON_EXE%" %PYTHON_ARGS% --version

echo.
echo ==^> Creating the ClipSearch Python environment
cd /d "%PROJECT_DIR%"
if not exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    "%PYTHON_EXE%" %PYTHON_ARGS% -m venv "%PROJECT_DIR%\.venv" || goto :venv_failed
)
set "VENV_PYTHON=%PROJECT_DIR%\.venv\Scripts\python.exe"
"%VENV_PYTHON%" -m pip install --upgrade pip setuptools wheel || goto :pip_failed
"%VENV_PYTHON%" -m pip install --editable "%PROJECT_DIR%[hermes]" || goto :pip_failed

if not exist "%PROJECT_DIR%\data" mkdir "%PROJECT_DIR%\data" || goto :copy_failed

echo.
echo ==^> Starting Ollama
call :ollama_ready
if errorlevel 1 (
    start "Ollama for ClipSearch" /B "%OLLAMA_EXE%" serve >"%TEMP%\clipsearch-ollama.log" 2>&1
    call :wait_for_ollama
    if errorlevel 1 goto :ollama_start_failed
)
echo Ollama is ready at http://127.0.0.1:11434

echo.
echo ==^> Creating the %MODEL_NAME% Ollama model
"%OLLAMA_EXE%" pull qwen3:4b-instruct || goto :model_failed
"%OLLAMA_EXE%" create "%MODEL_NAME%" --file "%MODELFILE%" || goto :model_failed

echo.
echo ==^> Installing the ClipSearch Hermes skill
if not exist "%SKILL_DIR%" mkdir "%SKILL_DIR%" || goto :copy_failed
copy /Y "%SKILL_SOURCE%" "%SKILL_DIR%\SKILL.md" >nul || goto :copy_failed

echo.
echo ==^> Configuring Hermes to use local Ollama
call "%HERMES_EXE%" config set model.provider custom || goto :hermes_config_failed
call "%HERMES_EXE%" config set model.base_url http://127.0.0.1:11434/v1 || goto :hermes_config_failed
call "%HERMES_EXE%" config set model.default "%MODEL_NAME%" || goto :hermes_config_failed
call "%HERMES_EXE%" config set model.api_key ollama || goto :hermes_config_failed
call "%HERMES_EXE%" config set model.context_length 65536 || goto :hermes_config_failed
call "%HERMES_EXE%" config set tools.tool_search.enabled auto || goto :hermes_config_failed

echo.
echo ==^> Registering the ClipSearch MCP server
call "%HERMES_EXE%" mcp remove clipsearch >nul 2>&1
echo y| call "%HERMES_EXE%" mcp add clipsearch --command "%PROJECT_DIR%\.venv\Scripts\clipsearch-mcp.exe" --connect-timeout 30 --env "PATH=%PROJECT_DIR%\.venv\Scripts;%PATH%" "PYTHONUNBUFFERED=1" "DATABASE_URL=%LOCAL_DATABASE_URL%" "DOWNLOAD_ROOT=%LOCAL_DOWNLOAD_ROOT%" "OLLAMA_BASE_URL=http://127.0.0.1:11434" "OLLAMA_MODEL=%MODEL_NAME%" || goto :mcp_failed

echo.
echo ==^> Verifying ClipSearch
set "DATABASE_URL=%LOCAL_DATABASE_URL%"
set "DOWNLOAD_ROOT=%LOCAL_DOWNLOAD_ROOT%"
set "OLLAMA_BASE_URL=http://127.0.0.1:11434"
set "OLLAMA_MODEL=%MODEL_NAME%"
"%PROJECT_DIR%\.venv\Scripts\clipsearch.exe" doctor || goto :doctor_failed
call :test_hermes_mcp || goto :mcp_test_failed

echo.
echo Installation complete.
echo.
echo Restart Hermes Desktop or begin a new session, then try:
echo   Find four images of abandoned Japanese shopping malls. Use ClipSearch and
echo   show previews with original source links. Do not download anything.
echo.
echo Run this health check at any time:
echo   install-hermes-windows.bat --check
exit /b 0

:check
echo.
echo ==^> Checking ClipSearch for Hermes
set "CHECK_FAILED=0"
if defined HERMES_EXE (echo Hermes: %HERMES_EXE%) else (echo Hermes: missing & set "CHECK_FAILED=1")
call :find_ollama
if defined OLLAMA_EXE (echo Ollama: %OLLAMA_EXE%) else (echo Ollama: missing & set "CHECK_FAILED=1")
call :find_python
if defined PYTHON_EXE (echo Python: %PYTHON_EXE%) else (echo Python 3.10+: missing & set "CHECK_FAILED=1")
if exist "%PROJECT_DIR%\.venv\Scripts\clipsearch.exe" (echo Virtual environment: ready) else (echo Virtual environment: missing or incomplete & set "CHECK_FAILED=1")
if exist "%SKILL_DIR%\SKILL.md" (echo Hermes skill: ready) else (echo Hermes skill: missing & set "CHECK_FAILED=1")
if defined OLLAMA_EXE (
    call :ollama_ready
    if errorlevel 1 (echo Ollama API: not running & set "CHECK_FAILED=1") else (
        echo Ollama API: ready
        "%OLLAMA_EXE%" show "%MODEL_NAME%" >nul 2>&1
        if errorlevel 1 (echo Ollama model: missing & set "CHECK_FAILED=1") else echo Ollama model: %MODEL_NAME%
    )
)
if defined HERMES_EXE if exist "%PROJECT_DIR%\.venv\Scripts\clipsearch-mcp.exe" (
    call :test_hermes_mcp
    if errorlevel 1 (echo Hermes MCP: not ready & set "CHECK_FAILED=1") else echo Hermes MCP: ready
)
if "%CHECK_FAILED%"=="1" goto :check_failed
echo.
echo ClipSearch is ready for Hermes Agent.
exit /b 0

:find_hermes
set "HERMES_EXE="
for /f "delims=" %%I in ('where hermes 2^>nul') do if not defined HERMES_EXE set "HERMES_EXE=%%I"
if not defined HERMES_EXE if exist "%HERMES_HOME%\hermes-agent\venv\Scripts\hermes.exe" set "HERMES_EXE=%HERMES_HOME%\hermes-agent\venv\Scripts\hermes.exe"
exit /b 0

:find_ollama
set "OLLAMA_EXE="
for /f "delims=" %%I in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%I"
if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
exit /b 0

:find_python
set "PYTHON_EXE="
set "PYTHON_ARGS="
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3.11 -c "import sys; raise SystemExit(0 if sys.version_info ^>= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        for /f "delims=" %%I in ('where py 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
        set "PYTHON_ARGS=-3.11"
    )
)
if not defined PYTHON_EXE (
    for /f "delims=" %%I in ('where python 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
    if defined PYTHON_EXE (
        "%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info ^>= (3, 10) else 1)" >nul 2>&1
        if errorlevel 1 set "PYTHON_EXE="
    )
)
if not defined PYTHON_EXE if exist "%HERMES_HOME%\hermes-agent\venv\Scripts\python.exe" set "PYTHON_EXE=%HERMES_HOME%\hermes-agent\venv\Scripts\python.exe"
if not defined PYTHON_EXE if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
exit /b 0

:ollama_ready
powershell.exe -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
exit /b %errorlevel%

:wait_for_ollama
for /L %%I in (1,1,30) do (
    call :ollama_ready
    if not errorlevel 1 exit /b 0
    timeout /t 1 /nobreak >nul
)
exit /b 1

:test_hermes_mcp
set "MCP_TEST_FILE=%TEMP%\clipsearch-mcp-test-%RANDOM%.txt"
call "%HERMES_EXE%" mcp test clipsearch >"%MCP_TEST_FILE%" 2>&1
type "%MCP_TEST_FILE%"
findstr /C:"Connected" "%MCP_TEST_FILE%" >nul 2>&1
set "MCP_TEST_RESULT=%errorlevel%"
del /Q "%MCP_TEST_FILE%" >nul 2>&1
exit /b %MCP_TEST_RESULT%

:usage
echo Usage: install-hermes-windows.bat [--check]
echo.
echo Installs and configures ClipSearch for Hermes Agent with local Ollama.
echo.
echo   --check  Verify an existing installation without changing anything.
echo   --help   Show this help.
exit /b 0

:bad_option
echo ERROR: Unknown option. Use --help for usage. 1>&2
exit /b 1
:missing_project
echo ERROR: pyproject.toml was not found beside this installer. 1>&2
exit /b 1
:missing_model_file
echo ERROR: Missing %MODELFILE%. 1>&2
exit /b 1
:missing_skill
echo ERROR: Missing %SKILL_SOURCE%. 1>&2
exit /b 1
:hermes_install_failed
echo ERROR: The Hermes installer failed. 1>&2
exit /b 1
:hermes_path_failed
echo ERROR: Hermes installed but was not found. Open a new Command Prompt and rerun this file. 1>&2
exit /b 1
:winget_required
echo ERROR: winget is required to install missing applications. Install App Installer from Microsoft Store and rerun. 1>&2
exit /b 1
:ollama_install_failed
echo ERROR: Ollama installation failed. 1>&2
exit /b 1
:ollama_path_failed
echo ERROR: Ollama installed but was not found. Open a new Command Prompt and rerun this file. 1>&2
exit /b 1
:python_install_failed
echo ERROR: Python installation failed. 1>&2
exit /b 1
:python_path_failed
echo ERROR: Python installed but was not found. Open a new Command Prompt and rerun this file. 1>&2
exit /b 1
:venv_failed
echo ERROR: Could not create the Python virtual environment. 1>&2
exit /b 1
:pip_failed
echo ERROR: Could not install ClipSearch Python packages. 1>&2
exit /b 1
:copy_failed
echo ERROR: Could not create or copy a project file. 1>&2
exit /b 1
:ollama_start_failed
echo ERROR: Ollama did not start within 30 seconds. Start Ollama manually and rerun. 1>&2
exit /b 1
:model_failed
echo ERROR: Could not download or create the Ollama model. 1>&2
exit /b 1
:hermes_config_failed
echo ERROR: Could not configure Hermes. 1>&2
exit /b 1
:mcp_failed
echo ERROR: Could not register the ClipSearch MCP server. 1>&2
exit /b 1
:doctor_failed
echo ERROR: ClipSearch doctor reported a problem. 1>&2
exit /b 1
:mcp_test_failed
echo ERROR: Hermes could not connect to ClipSearch. 1>&2
exit /b 1
:check_failed
echo.
echo ERROR: The installation is incomplete. Run install-hermes-windows.bat to repair it. 1>&2
exit /b 1
