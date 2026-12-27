#!/bin/bash
# 独立运行每日看板刷新（可配合 macOS cron / launchd 使用）
set -e
PY="/Applications/DSH Desktop.app/Contents/Resources/office-runtime/primary-runtime/dependencies/python/bin/python3"
ROOT="/Users/zhengwei/Desktop/简历助手"
cd "$ROOT"
"$PY" "$ROOT/work/job_board.py" >> "$ROOT/work/job_board_cron.log" 2>&1
