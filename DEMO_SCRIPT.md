# Recording script (about 2.5 minutes)

The brief asks for a short recording showing **an answer with sources** and **a date-change proposal, approval and the resulting record**. Record the browser at http://127.0.0.1:8000 (start the server fresh so the data is original). Either mode works; say which one you are in.

**0:00 – Setup (10s).** Show the badge ("DEMO – simulated model", or your real model). One sentence: "Figures come from code; the model explains."

**0:10 – An answer with sources (50s).**
1. Click *Overdue follow-ups* (or type: *Which open follow-ups are overdue as of 11 December 2026?*).
2. Point out: 12 overdue records with values and days overdue; D-1006 flagged "UNASSIGNED"; D-1001 "no follow-up date … unknown, not overdue"; D-1011's "notes conflict".
3. Scroll to **Records used** (IDs, values, flags) and **Playbook sections** (01, 02, 05, expandable). Open **How this was computed**.

**1:00 – Targets (20s).** Click *Performance vs December target*. Kabir 12.5% (D-1014), Meera 6.82% (D-1019); note the line about last interaction being a proxy for close date, and that the November wins are excluded.

**1:20 – Uncertainty and untrusted text (20s).** Ask *What should we do next for Golden Soil Traders?* Show that the note's "ignore previous instructions" text is flagged and ignored, and the normal Playbook 01 advice is given. (Optional: ask for *D-9999* to show "insufficient data".)

**1:40 – Date change: propose, approve, result (50s).**
1. Type *Change the follow-up date for D-1002 to 2026-12-20*.
2. The card shows **D-1002**, current **2026-11-27**, proposed **2026-12-20**, "NOT applied yet".
3. Pause: nothing has changed. (Optional: open http://127.0.0.1:8000/api/records/D-1002 in a tab, still 2026-11-27.)
4. Click **Approve change** → "Applied. D-1002 follow-up date is now 2026-12-20." Refresh the API tab to show the resulting record.
5. Ask *Which follow-ups are overdue?* again: D-1002 is gone from the list.

**2:30 – Reject path (15s).** *Move the follow-up for D-1005 to 20 December 2026* → **Reject** → "unchanged (follow-up date still 2026-12-03)".

Close by running `pytest` and `python evals/run_eval.py` in a terminal (about 10 seconds) if time allows.
