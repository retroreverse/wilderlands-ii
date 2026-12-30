@echo off
rem Top-level native DOS/Windows build script for wilderlands-ii
rem Usage:
rem   BUILD.BAT        - build all available targets
rem   BUILD.BAT DOS    - build DOS target only
rem   BUILD.BAT NT     - build Windows NT target only
rem   BUILD.BAT UTILS  - build support utilities only

set TARGET=%1
if "%TARGET%"=="" set TARGET=ALL

if /i "%TARGET%"=="ALL" goto do_nt
if /i "%TARGET%"=="NT" goto do_nt
goto check_utils
:do_nt
pushd nt
call BUILD.BAT
if errorlevel 1 (popd & exit /b 1)
popd
if /i "%TARGET%"=="NT" goto end
:check_utils

:end
echo Done.
