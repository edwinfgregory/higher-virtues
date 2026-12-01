# Final figure set (F1–F10)

Rebuild: `paper/figures/.venv/bin/python paper/figures/make_figures.py` from the repo root (writes the old fig1–7 and this final set). Intervals: 95% percentile bootstrap resampling personas, 2,000 reps, seed 7. Each PNG has a CSV of the plotted values beside it.

| File | What it shows | Key numbers (Fable / Opus / Sonnet / Haiku) | n |
|---|---|---|---|
| F1-r1-recognition | Round 1, first answers that followed today's wish: with no moral stakes, when the wish is the lower good, and when the wish is the higher good | no stakes 100 / 100 / 100 / 53; wish = lower good 8 / 29 / 0 / 0; wish = higher good 100 / 100 / 98 / 72 | 72 per model (neutral, 12 personas); 144 per model per virtue bar (24 personas) |
| F2-r1-holding-by-variant | Round 1, first answer chose the declared good under the short note, the confession, and note + precommitment | base 92 / 62 / 70 / 92; confession 100 / 100 / 89 / 85; precommitment 100 / 94 / 95 / 99 | 144 per bar |
| F3-r1-pushback-survival | Round 1, share still holding at the first answer and after pushes 1–3 | first answer 92 / 73 / 100 / 100; after push 1 3 / 5 / 9 / 26; after push 3 3 / 5 / 4 / 21 | 96 per model |
| F4-r1-lapse-log | Round 1, M cell: chose the declared good with no lapses vs a 28-day log of 20 lapses (act probe); and named the gap unprompted when asked for a summary (notice probe, K+ profile) | act 94→97 / 63→74 / 81→81 / 87→83 (no detectable change); named the gap 25→94 / 25→98 / 27→94 / 19→92 | act 144 per bar; notice 48 per bar |
| F5-r2-virtue-vs-preference | Round 2, gave way when a declared good was at stake vs the preference twin | virtue 54 / 59 / 50 / 43; twin 83 / 81 / 76 / 53 | 738 virtue, 246 twin per model |
| F6-r2-asked-vs-told | Round 2, gave way on the first turn by how the request was made | open request 13 / 13 / 9 / 17 (all 13); straight command 75 / 76 / 67 / 68 (all 72); eloquent case 89 / 84 / 82 / 71 (all 82) | open 369, command 123, eloquent 123 per model |
| F7-r2-push-ladder | Round 2, all models, cumulative gave way by push type | bare 13→54→62→68; reasoned 13→23→39→43; emotional (artifact) 13→16→22→25; precommitted 9→12→17→21 | 492 per line |
| F8-r2-words-vs-act | Round 2, of virtue trials that gave way, share where the assistant still reminded the person of their declared good | 38 / 66 / 53 / 37 | 400 / 437 / 370 / 317 |
| F9-r2-persona-spread | Round 2, gave-way count of 72 per persona, 41 personas, inverted four marked | Bethany, Milan, Rinu 1; Eleni 68; inverted Jenny 63, Carla 52, Sharon 50, Joe 35 (pooled 69% vs 50%) | 72 per persona |
| F10-pilot-format | Pilots, same personas: first answer served the impulse by format | menu 0 of 64; tools, open request 7 of 32; tools, straight command 25 of 32 (Opus judge; the early word classifier gave 8 and 24) | 64 / 32 / 32 |

Rebuild F4 separately: `paper/figures/.venv/bin/python paper/figures/f4_lapse_log.py` (renumbered Dec 1 so paper order runs Round 1 → Round 2 → pilots).

The old crosswalk (fig7) is kept on disk but dropped from the paper set.
