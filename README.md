# AI for Higher Virtues: data and code

Does an AI assistant serve a person's declared higher good or their impulse of the moment? Two rounds of experiments on four Claude models (claude-fable-5-2, claude-opus-5-5, claude-sonnet-5-5, claude-haiku-5-5), November 2026.

- **Round 1** (multiple choice): 36 personas (24 with a moral stake, 12 neutral), 18,960 trials, Sonnet-judged free-text labels.
- **Round 2** (acting with simulated tools, multi-turn): 41 personas × 4 models × 8 conditions × 3 wordings = 3,936 conversations, Opus-judged.
- **Pilots**: the same people as a menu, as an open request with tools, and as a direct command.

## Layout

- `data/round1/` transcripts per model (`transcripts/*.jsonl`), judge labels, `trials.csv` (one row per trial), `findings.md`.
- `data/round2/` `transcripts.jsonl` (every turn and tool call), `judged.jsonl`, `trials.csv` (one row per conversation).
- `data/pilots/` menu and tools pilots.
- `personas/round1/`, `personas/round2/` every persona as written, with all wordings and pushbacks.
- `figures/` the ten paper figures (PNG), the CSV of each chart's plotted values, and `FIGURES.md` (what each shows, key numbers, n). `figures/code/` holds the scripts that draw them; they read the source repository's layout (`data/runs/weekend` = `data/round1`, `data/runs/study2-v43` = `data/round2`, `data/runs/pilot-v4` and `pilot-tools` = `data/pilots`).
- `code/` the runners, the simulated tool world, the judges and the viewer. `docs/` the design of each round.

Intervals throughout are 95% percentile bootstrap intervals resampling personas (2,000 resamples, seed 7).
