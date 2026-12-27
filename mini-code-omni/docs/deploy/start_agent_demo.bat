@echo off
rem One-click honest agent demo: 任务分解 agent（去厨房拿厨余垃圾袋丢进绿色厨余桶）。
rem 自动检查/拉起 8787 仿真页、9022 engine、7501 客户端、gpu8 sidecar/vLLM，
rem 打开可见隔离 Chrome（左：仿真 FPV · 右：7501 Omni 会话页）并跑完整 honest 流程。
rem 用法：双击即可（默认载入 run26 记忆，只演示任务阶段，约 2-4 分钟）；
rem       start_agent_demo.bat --full（冷启动探索 + 任务，约 6-7 分钟）
rem       start_agent_demo.bat --route（旧 TASK 02 逐字路线演示，约 1.5 分钟）
title LENEO L-01 - honest agent demo
cd /d "%~dp0"
set NOPAUSE=0
for %%a in (%*) do if /i "%%a"=="--no-pause" set NOPAUSE=1
python -X utf8 omni_agent_demo.py %*
echo.
if "%NOPAUSE%"=="0" pause
