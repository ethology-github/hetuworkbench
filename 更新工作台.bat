@echo off
chcp 65001 >nul
rem 增量更新：先备份本地数据，再 git pull 只更新代码。
rem 初始化设置、收藏、文献库都在本地文件里（已被 .gitignore 排除），pull 不会覆盖。
cd /d %~dp0
rem 同启动脚本：自动探测可用 Python（3.9+ 且 SQLite 支持 FTS5 trigram），不依赖裸 python。
set "PYCMD="
for %%V in (3.12 3.11 3.10 3.9) do if not defined PYCMD call :try py -%%V
if not defined PYCMD call :try py -3
if not defined PYCMD call :try python
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set STAMP=%%i
set BACKUP=data\backup-%STAMP%
mkdir "%BACKUP%" 2>nul
echo 正在备份本地数据到 %BACKUP% ...
for %%f in (config\local.json config\profile.json data\hetu.db data\top_state.json data\wiki_state.json) do if exist %%f copy /y %%f "%BACKUP%\" >nul
for %%d in (data\wiki data\guanlan data\audio) do if exist %%d xcopy /e /i /y %%d "%BACKUP%\%%~nxd" >nul
echo 备份完成。正在拉取新版本（只更新代码）...
git pull --ff-only
if %errorlevel%==0 (
  echo.
  echo 更新完成。你的初始化设置、收藏与文献库已保留。
  echo 请关闭旧的工作台窗口，重新双击「启动工作台.bat」。
  if defined PYCMD (echo 启动时将使用 Python：%PYCMD%) else (echo ⚠️ 没探测到可用的 Python，启动前请先到 https://www.python.org/downloads/ 安装 Python 3.12 并勾选 "Add python.exe to PATH"。)
) else (
  echo.
  echo 更新失败，本地数据未受影响（备份在 %BACKUP%）。
  echo 常见原因：网络不通，或本地改过代码文件导致冲突。
  echo 回退方法：如需恢复数据，把 %BACKUP% 里的文件拷回原位置即可；
  echo 代码冲突可先运行 git stash 再重试本脚本，或联系维护者。
)
pause
exit /b 0

:try
%* -c "import sys,sqlite3; assert sys.version_info>=(3,9); sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x, tokenize='+chr(39)+'trigram'+chr(39)+')')" >nul 2>&1
if %errorlevel%==0 set "PYCMD=%*"
goto :eof
