The study package is complete and written to `output/submission.zip`.

**Deliverables in the zip (at root):**
- `conveyance_study.xlsx` — all 11 template sheets with the exact template headers:
  - **Items**: 7 items (`C01`–`C07`) with recommendations, cable/conductor, design current, governing ampacity, route length, total cost and cost/LF.
  - **Alternatives**: 34 rows (5 site types per site item, 4 types for `C05`), admissibility and governing clauses, labor/equipment/material/subcontract, live formula roll-up referencing `Markups`, cost/LF and one `Y` recommendation per item.
  - **Takeoff**: 673 priced lines (labor-unit codes, supplier quote codes, `SUB-HDD`/`SUB-JB`) supporting every alternative.
  - **Segments / Structures / Pulls**: designed routes for all recommended conveyances, with methods (`CE`, `HDD`, `JB`, `OH`, `RMC`), cover, duct arrangement/spares, reinforcement, soil/protective/dewatering, manholes/poles/pull boxes, and pulling calculations for every pull.
  - **LaborRates** (live `loaded_rate_usd` formulas), **EquipmentRates** (fuel/FOG-adjusted EP 1110-1-8 Region VII rates and rentals), **Markups**, **Register** (72 requirements), **Findings** (15 document errors/inconsistencies).
- `conveyance_study_report.md` — per-item recommendation, alternatives tables (labor hours, average labor rate, cost/LF), design summaries, rates basis, material rates, findings and register.

**Recommendations:** `CEDB` for `C01`, `C02`, `C03`, `C04`, `C07`; `RMC` for `C05`; `OH` for `C06`.

Key basis points applied: wage determination CA20260022 Mod 5; 600 lb/ft SWBP per approved submittal; SUE W-12 depth 56 in; PDS Rev D F1 = 640 A; UFS ACF not applied (`1`); T-208 arborist tree detour for `C06`; concrete-encased ductbanks with HDD at Mission Drive/channel and JB at the rail spur; short-circuit-governed minimum 250 kcmil cable; and the RFP roll-up (JOOH 9.5%, HOOH 4.5%, weighted-guidelines profit, effective bond rate, escalation, 5% contingency, 5.7% SIOH).