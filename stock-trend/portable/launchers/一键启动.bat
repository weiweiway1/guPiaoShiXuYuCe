@echo off
setlocal
chcp 65001 >nul 2>&1
set "NODE_OPTIONS="
set "NODE_PATH="
if not exist "%~dp0runtime\node.exe" goto missing
if not exist "%~dp0service\server.cjs" goto missing
if not exist "%~dp0service\market.sqlite" goto missing
if not exist "%~dp0service\model.json" goto missing
echo 正在启动本机服务，请保留此窗口。浏览器未自动打开时，请复制下方网址。
set "BROWSER_OPTION="
if "%~1"=="--no-open" set "BROWSER_OPTION=--no-open"
"%~dp0runtime\node.exe" --disable-warning=ExperimentalWarning "%~dp0service\server.cjs" %BROWSER_OPTION%
if errorlevel 1 pause
exit /b
:missing
echo 请先完整解压，检查同级目录中的 runtime 和 service 是否齐全。
pause
exit /b 1
