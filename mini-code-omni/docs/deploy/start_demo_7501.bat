@echo off
rem One-click TASK 02 demo: starts the visible isolated simulator window,
rem the omni-branch client on 7501 and drives TASK 02 through 7501.
title LENEO L-01 - Omni 7501 demo (TASK 02)
cd /d D:\project_ai\mini_code_omni\docs\deploy
python -X utf8 omni_demo_7501.py %*
echo.
echo Demo finished. This console shows the per-step log; close it when done.
pause
