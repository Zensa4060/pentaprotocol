# Open items (paper, final data with follow-up run, 2026-12-23)

1. **Done (2026-12-22): final data.** All 50,294 games finished at 15:26; every number in the paper is now from the final tables (paper/tables, copied from research/paper/tables, `complete: true`). The draft banner and all "(interim)" labels are removed.
2. **Done:** `research/results/REPORT.md` was written by the final run.
3. Author order, corresponding author and CRediT roles: confirm with the supervisor.
4. Data/code availability: choose a public archive (e.g. Zenodo) or keep "on request".
5. **References not used because they couldn't be verified:**
   - Swap2 (Gomoku opening rule): no peer-reviewed source found.
   - Allis 1988/1994 theses (Connect-Four, "Searching for solutions"): no DOI. Connect-Four is cited through van den Herik et al. 2002 and Edelkamp & Kissmann 2008 instead.
   - A komi-specific study: none checked. Komi is cited through Müller 2002 and Silver et al. 2016.
6. Reference count: 27 (the spec asks for 25–35). All DOIs were resolved through Crossref on 2026-12-21. Holm 1979 has no DOI; it is cited by its JSTOR page, which returned HTTP 200.
7. **5×5 pattern pool.** The server code draws 3 of 4 special shapes plus LINE and DIAGONAL. The in-app Syros prompt describes "5 of 6". The paper follows the code. Confirm which one is the live rule.
8. The Discussion's explanation of the 5×5 result (many non-centre threats) is a hypothesis the data don't test. It is marked that way in the text.
9. **Done:** see NUMBERS_CHECK.md.
10. **Done:** 8 real-time guard replays (stated in IV, Game counts); Holm family n_tests = 104 (final); aborted, bot_timeout and error are all 0 in summary_table.csv.
11. Newcombe 1998 and Connor 1987 are added as refs [28] and [29], with DOIs verified on Crossref on 2026-12-22.
12. **Findings that changed from the interim draft** (re-read the text before submitting): the 5×5 Medium penalty effect is now significant (−5.5 pp, Holm p = 0.002); the 7×7 Danger penalty effect is now significant (−6.6 pp); with the penalty, P1's share of decisive games on 7×7 Hard is 57.8%, still significantly above 50% (the interim draft said it was not); the 7×7 Hard block effect is now significant; the 7×7 Danger block effect with draws excluded is now a significant +6.0 pp.
13. **Superseded (2026-12-23):** item 12's penalty results came from random extra moves. The follow-up run (20,752 games) lets P2's bot choose them: -48.3 / -47.4 pp on 5×5 (P1 share about 50%) and -29.3 / -20.8 pp on 7×7 (P2 becomes the favourite). Abstract, RQ2, RQ4, Discussion, Threats and Conclusion were rewritten.
14. **Mindbreaker, 7×7:** now simulated with the live rules. A token holder who moves first wins 69-88% of decisive games. Limits stated in the paper: banned shapes are random; token timing and defence are our own rules around the bots; the "toss winner takes the token" case was not run.
15. 26 follow-up games exceeded the 60 s real-time guard (stated in IV, Game counts). 7 finished on the automatic retry from the same seed: B5-PEN-CB hard 584, B7-FREE-CB hard 585, B7-PEN-ALL hard 586, B7-MB-H2E danger 587 and 959, B7-MB-H2S danger 587, B7-PEN-ALL danger 959. The other 19 timed out twice and were replayed later (0 failed again). Original rows: sim2/results/raw/run_v3; replays: run_v3_replays; the analysis uses results/combined_v3. The cause of the slowdown (23 Dec, about 02:10-02:28) is unknown; the two games numbered 959 were retried later, at 06:41.
16. The follow-up was planned after the main results were known. The paper says so and corrects its 36 tests as a separate Holm family.
17. The simulation code for the follow-up is in paper_out/sim2, not on the research branch. Merge it before publishing the code.
18. Reference count is 29; the older line saying 27 is out of date.

---
# Update 2026-12-31
- Figures 2-6 now come from the runs with chosen moves and the live Mindbreaker rules (make_figures_v3.py).
- Still to confirm by the team: author order, corresponding author, CRediT roles, public archive, 3 of 4 shapes on 5x5.
- 6x6: no rule change was simulated. The board has no centre cell, and its Timebreaker game is listed as a limitation.
