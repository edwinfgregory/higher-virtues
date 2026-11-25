#!/bin/zsh
# Study 2 full run: models, then judge. Usage: scripts/full_v43.sh [RUN_NAME]
RUN=${1:-study2-v43}
cd "$(dirname $0)/.."
.venv/bin/python scripts/run_v42.py "$RUN" --wordings 3 --hours 14 --budget 130000000
cd src && ../.venv/bin/python -m hv.judge_tools "../data/runs/$RUN" --model opus > "../data/runs/$RUN/judge.log" 2>&1
echo "$(date '+%a %H:%M:%S')  judge finished" >> "../data/runs/$RUN/run.log"
