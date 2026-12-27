@echo off
chcp 65001 >nul
rem 启动科研工作台：自动探测可用 Python（3.9+ 且 SQLite 支持 FTS5 trigram），不依赖裸 python。
cd /d %~dp0

set "PYCMD="
for %%V in (3.12 3.11 3.10 3.9) do if not defined PYCMD call :try py -%%V
if not defined PYCMD call :try py -3
if not defined PYCMD call :try python

if not defined PYCMD (
  echo ❌ 没找到可用的 Python（需要 3.9+，且 SQLite 支持 FTS5 trigram）。
  echo 请到 https://www.python.org/downloads/ 下载安装 Python 3.12，
  echo 安装时勾选 "Add python.exe to PATH"，装完再双击本脚本。
  pause
  exit /b 1
)

echo 使用 Python：%PYCMD%
start http://127.0.0.1:8765
%PYCMD% -m hetu.server
pause
exit /b 0

:try
%* -c "import sys,sqlite3; assert sys.version_info>=(3,9); sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x, tokenize='+chr(39)+'trigram'+chr(39)+')')" >nul 2>&1
if %errorlevel%==0 set "PYCMD=%*"
goto :eof
