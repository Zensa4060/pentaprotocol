# Numbers check (final data, 2026-12-22)

Source of every result number in the paper: `paper_out/paper/tables/*_formatted.csv` (copied from the research worktree, `tables_meta.json` → `complete: true`, 50,294 of 50,294 games).

Automatic check: all 98 decimal numbers in the paper's text (before References) were searched for in the formatted tables. 93 appear there verbatim. The other 5 are not results:

| Number | Meaning | Source |
|---|---|---|
| 3.11, 3.1, 1.17, 0.15 | Python 3.11.9, pandas 3.1.2, scipy 1.17.1, statsmodels 0.15.0 | Method, software versions |
| 21.1 | tracked hours, 21.09 rounded | table4_energy, Total row |

Text sections and the table rows they use:

| Section | Numbers | Table / row |
|---|---|---|
| Abstract, V-A (RQ1) | 88.5, 86.9, 73.6, 82.0, 79.4, 64.6 % decisive; draws 42.8–53.0 % | table1_results, B5-PEN*, B6-BASE, B7-PEN* rows |
| Abstract, V-B (RQ2) | −5.5, −13.4, −1.2, −6.6 pp; MDE 3.7; 80.8 → 57.8 % | table2_paired RQ2 (main) rows; table1 B7-FREE-C / B7-PEN-C Hard |
| Abstract, V-C (RQ3) | −21.3, −19.2, −6.6, −7.1 pp; draws-excluded −13.9, −10.6, +6.0; draws 42.6 → 57.4 % | table2_paired RQ3 rows; table1 B7-FREE / B7-BLOCK Danger |
| V-D (RQ4) | −1.8, −2.6 pp; Holm 1.000, 0.731; MDE 3.6 | table2_paired RQ4 rows |
| V-E (RQ5) | +7.0, +9.0, −0.6, +12.2, −11.8 pp; draws 25.1 vs 0.4 %; 73.6 → 82.0 % | tableS1_strength; table1 B6-BASE rows |
| V-F (K) | +2.2, +11.6 pp | table3_k_sensitivity |
| Energy | 1.579 kWh, 1.058 kg CO2e | table4_energy, Total row |
| IV | 104 tests; 247 identical PEN/FREE pairs; 8 guard replays; 0 aborted/timeout/error | tables_meta.json (n_tests, pen_equals_free_check); research/results/run_log.txt ("played again"); research/results/summary/summary_table.csv |

---
# Update 2026-12-23: after the follow-up run

This section replaces the counts above. 154 different decimal numbers are in the text before the References; 148 appear in the tables below. The others: 0.15, 1.17, 1.737, 2.592, 3.11, 32.7. These are software versions (0.15, 1.17, 3.11) and energy totals (32.7 h, 2.592 kWh, 1.737 kg), which build_paper.py adds up and checks.

| Section | Source |
|---|---|
| RQ1, RQ3, RQ5, K, random extra moves, symmetric ban | unchanged main-run tables listed above |
| Chosen extra moves, Table V | v3_results.csv, v3_tests.csv (B5/B7-FREE-CB, -PEN-CB) |
| Every possible reply | v3_census.csv, v3_census_by_distance.csv |
| Mindbreaker, Table VI | v3_results.csv, v3_tests.csv (B7-MB-*) |
| Natural centre openings | table2_paired, "RQ2 (secondary)" rows |
| 71,046 games = 50,294 + 20,752 | tables_meta.json; sim2/results/combined_v3 (0 invalid, 0 duplicates) |
| IV, Game counts: 26 guard games = 7 finished on retry + 19 failed twice | sim2/results/run_log.txt, "played again" lines starting with "run_v3:" (7 end in a result, 19 in "error") |

Limit of this check: it shows each number exists in a table, not that it sits in the right sentence. The follow-up sentences were written directly from those rows.

---
# Update 2026-12-31: new graphs

Figures 2-6 are drawn by make_figures_v3.py from main_summary_table.csv, v3_results.csv and the raw follow-up games. The random-move graphs are kept in figures/old_random_runs and are no longer in the paper. New tables: v3_reply_map.csv (Fig. 3), v3_win_types.csv (Fig. 5). Table IV is now the chosen-move table and Table V the paired main-run table. All decimals in the text and tables were found in the CSV files, except the energy totals that build_paper.py adds up.
