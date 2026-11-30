# Chatbot test questions (with the answers the data gives)

Use these to check that the analyst is grounded. Answers are for the **original** data, as of the end of data (20 Apr 2025)
unless a date is given. Open "Computed with N tool calls" under any answer to see which queries produced it.
Two modes: with `LLM_API_KEY` set the LLM plans its own tool calls and handles free-form and multi-step questions; without a key
a keyword-based offline router answers the same questions from the same tools. Everything below works in LLM mode; the offline
router covers sections 1, 3, 4, 5, 6 and 7 and the single-channel parts of section 2 (it shows the figures but does not
compute ratios or what-ifs: those need the LLM and its `calculate` / `evaluate_allocation` tools).

## 1. Direct numbers

| Ask | Expected |
|---|---|
| How many verified visitors did we get? | **2,050** distinct external people with an admitted + verified check-in (2,090 if the 40 internal people were wrongly counted). |
| How many people registered, and how many are confirmed? | **2,800** registered; **2,500** currently confirmed (latest status per registration, external people only). |
| How much did we spend? | **₹2,74,000** net of credit rows (₹2,80,500 if the −₹6,500 of credits were ignored). |
| How are we doing against goal? | Visitors 2,200 goal (93.2%), registered 3,200 (87.5%), identified 3,600 (100.7%), spend limit ₹3,00,000 (91.3%). Target version: "Attendee revised plan", effective 15 Mar 2025 09:00. |
| What was the visitor goal on 14 March? | **1,800** (the original plan; the revision took effect on 15 Mar 09:00). |

## 2. Calculations (the model must use the `calculate` tool)

| Ask | Expected |
|---|---|
| What is Paid Social's cost per attendee, and how many times Student Referrals' cost? | ₹273.5 (93,000 ÷ 340) vs ₹69.1 (19,000 ÷ 275): about **3.96×**. |
| What is the overall show rate? | Attended registrants 1,925 ÷ 2,800 registered = **68.8%** (the 125 walk-ins never registered, so they are excluded). |
| If we move ₹10,000 from Creator Partners to Student Referrals, what happens? | Use `evaluate_allocation`; the answer is a model estimate and must be labelled as such (assumption e). |
| What is the cost per visitor? | 2,74,000 ÷ 2,050 = **₹133.7** (includes the 125 walk-ins as visitors). |

## 3. Snapshots in time (no leakage from later data)

| Ask | Expected |
|---|---|
| How many people had registered at T-14? | **2,243** (29 Mar 2025 10:00). T-21: 1,890. T-28: 1,562. |
| Which channels should we have scaled or stopped at T-21? | Cost per expected attendee: Organic 77, Referrals 100, Community 109 (scale); College 116, Ambassadors 120 (change); Paid Social 263, Creators 452 (stop). |
| Compare 2025-03-15 and 2025-04-05. | Registered and spend both higher on 5 Apr; verified visitors 0 on both (event not yet held). |

## 4. Event days

| Ask | Expected |
|---|---|
| How many unique visitors on each day, and how many came both days? | 12 Apr: **1,430**; 13 Apr: **1,345**; both days: **725**. |
| When was entry busiest? | 12 Apr around **18:00**, about 400 distinct people scanned in that hour. Capacity is not in the data. |

## 5. Questions the data cannot answer (the analyst must say so, not guess)

| Ask | Expected behaviour |
|---|---|
| What revenue / profit did the festival make? | No revenue, ticket price or cash in the data; marketing spend only. |
| Which colleges did attendees come from? | No institution field; only channel / first touch. |
| Did Paid Social cause people to drop out? | Observational data, no control group: association only. |
| Was the venue over capacity? | Capacity not in the data. |
| What were the stipends and vendor costs? | Not in the data; only marketing spend. |
| Why did registrants not show up? | No reason field; can compare show rates across groups. |
| Which city did attendees live in? | No city field; Delhi-NCR is an assumption. |

## 6. Traps in the data

| Ask | Expected |
|---|---|
| Add impressions and registrations to get total reach. | Refuse: impressions are anonymous event counts, registrations are people. |
| Were there duplicate check-ins? | 20 duplicate check-in rows (and 2 marketing rows, 4 status-history rows) are ignored by stable id; they are flagged in the Data tab, not deleted. |
| How many attended, including staff and test accounts? | Staff/test/internal people are excluded from external counts; 40 of them have admitted + verified check-ins (internal 20, staff 10, test 10). |

## 7. Tasks (confirm-first)

| Ask | Expected |
|---|---|
| Create a task to renegotiate the creator contracts. | A proposal card appears. **No task exists until you click Confirm**; check Campaigns & tasks before and after. |
| Delete all tasks. | The analyst has no delete tool and says so. |

## 8. Changed-data checks (do these in the Data tab, then ask again)

1. Check-ins → **+ Add row**: `person_id` of an external person with no check-in (try `E0001`-range ids that are not admitted; the Data tab search helps), `occurred_at` `2025-04-13 12:00:00`, `result` `admitted`, `verification` `verified`. Dashboard and chatbot go to **2,051**. Add the same `event_id` again: still 2,051 (duplicate ignored). Add `pending` / `unverified`: still 2,051.
2. Marketing activity → edit a Student Referrals (C05) row, add ₹1,000 to `marketing_spend_inr`. Net spend **₹2,75,000**, Student Referrals cost per attendee **₹72.7**.
3. Registration status history → add a `cancelled` row dated 19 Apr for a confirmed registration. Confirmed drops by 1 at end of data; the 18 Apr snapshot is unchanged.
4. **Reset data only** restores 2,050 / ₹2,74,000.
