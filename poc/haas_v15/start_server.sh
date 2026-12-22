#!/usr/bin/env bash
cd /home/shuhei2441/repo/voice-paste/.claude/worktrees/poc-transcription-haas-ja-v1-5/haas_server/src || exit 1
export HF_HOME=$HOME/.cache/huggingface HOME=/home/shuhei2441/poc-haas-v15/home
exec /home/shuhei2441/poc-haas-v15/env/.venv/bin/python -m haas_server.main 47999 third-intelligence/Haas-ja-v1.5 auto cuda
