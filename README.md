# CampusFest Growth Center

**IIT BHU – RISA Labs Growth APM assignment · Challenge A (Attendee Growth) · Vivek Nayaka P J**

A working product built on the Attendee dataset: an analytics **dashboard**, a **decision board**, a **campaign and task manager**,
a **plan model** for the next edition, a **data editor with reset**, and an **embedded AI analyst** that answers from the data.
The strategy itself is in the 3-slide deck (`docs/…Attendee_Growth.pdf`); this product is the tool behind its numbers.

**Live Video Demo:** https://drive.google.com/file/d/19GKHPy1Dhm6yl5kGMvdw5uNX0KGK-U0J/view?usp=drive_link

## Run it (about a minute)

```bash
unzip CampusFest_Growth_Center.zip && cd growth-center
python3 app.py                 # Python 3.9+, no pip install needed
# open http://localhost:8000
```

On Windows, unzip and double-click `start_windows.bat` (it needs Python 3.9+ installed), then open http://localhost:8000.

That is all: the first start creates `data/growth.db` (SQLite) from the CSV seeds in `data/seed/`.
To turn on the LLM analyst, set a key first (see [AI analyst](#ai-analyst)); without one the analyst still answers, in offline mode.

Run the tests: `python3 -m unittest discover -s tests -t .` (46 tests, about 15 s).
Browser end-to-end check (needs Node 22+ and Chrome, with the app running): `node tests/e2e_browser.js http://localhost:8000`.

## What is in the box

| Path | What |
|---|---|
| `app.py`, `growth/` | Python standard-library backend: SQLite storage, metrics, scenario model, tasks, chatbot, HTTP server |
| `web/` | Single-page app (plain JavaScript, hand-written SVG charts, no CDN, works offline) |
| `data/original/Attendee_Dataset_1.xlsx` | The original workbook, untouched, kept for chatbot testing |
| `data/seed/*.csv` | The same nine sheets as CSV; loaded into the database as-is. `scripts/export_seed.py` regenerates them from the xlsx (re-export verified identical) |
| `tests/` | Unit, API, mock-LLM and browser tests, plus `chatbot_test_questions.md` (questions and the answers the data gives) |
| `Dockerfile`, `render.yaml`, `Procfile`, `.env.example` | Deployment |

## Choices and assumptions

- **Challenge A, Delhi-NCR.** *Assumption:* the data has no city field; Delhi-NCR is the setting I chose from the assignment.
- **Free entry.** *Assumption:* there is no ticket price or revenue in the data, so nothing here computes revenue or profit.
- **Walk-ins (125)** have no campaign. They count as visitors and, by default, as "identified" people; they are *unattributed, not free*, so they are left out of cost-per-attendee by channel. A setting in the Data tab switches the identified count.
- **Credit is first touch** (`people.first_campaign_id`). In this dataset first touch, registration campaign and check-in campaign agree for every person, so any attribution rule gives the same table.
- **Next-edition model.** *Assumption:* each channel scales as (new spend ÷ 2025 spend)^e with e = 0.5 / 0.6 / 0.7 (diminishing returns), spend bounded to 0.5× to 2× of 2025. The 2025 data has one spend level per channel, so e cannot be fitted; it is shown as an assumption everywhere, with a sensitivity table.

Sourced facts versus assumptions: sourced market facts (Delhi enrolment 15,46,737 for 2023-24; Delhi Metro about 416 km and 64.6 lakh daily trips;
AISHE college counts for Bengaluru, Pune and Hyderabad; the PheedLoop free-event no-show benchmark of about 28%) are footnoted in the deck with links.
Everything computed in the product comes from the dataset. Assumptions are tagged **ASSUMPTION** in the UI.

## How the data traps are handled

The dataset's Read-me warns about several traps. Each is handled in one place and covered by a test.

| Trap | Handling |
|---|---|
| Duplicate rows (import retries) | Stored as imported; rows whose stable id already appeared get `dup=1` and every metric reads `dup=0` views (`v_*`). Shown in the Data tab, never deleted. 20 check-ins, 2 marketing rows and 4 status-history rows are duplicates |
| Internal, staff and test people | Only `person_type='external'` counts (3,625 external; 40 internal, 10 staff, 10 test) |
| Attendance | Distinct external person with `result='admitted'` **and** `verification='verified'`. Pending, denied and unverified scans are ignored. 2,050 visitors (2,090 if internal people were wrongly counted) |
| Registration status is a history | The latest status on or before the as-of moment is current |
| "As of" a date | End of that day (IST); with a time, that exact moment. No row after it is read, so a T-21 view cannot see later outcomes |
| Targets are versioned | The version in force at the as-of moment applies (revision effective 15 Mar 2025 09:00: 3,600 / 3,200 / 2,200 / ₹3,00,000) |
| Spend credits | Spend is net of negative credit rows (₹2,74,000; ₹2,80,500 if credits were ignored) |
| Anonymous counts | Impressions, clicks, reach, sessions and form starts are event counts, shown in their own funnel block, never added to people |

## Metric definitions

- **Verified visitors** = distinct external people with an admitted + verified check-in. **Registered** = distinct external people with a registration. **Identified** = external people first seen (incl. walk-ins by default).
- **Show rate** = attended registrants ÷ registered (1,925 ÷ 2,800 = 68.8%). **Cost per attendee (channel)** = net spend ÷ attended registrants credited to the channel. **Cost per visitor** = net spend ÷ all verified visitors (₹134).
- **Decision rule (Decision board).** Cost per expected attendee = cost per registration ÷ expected show rate (each channel's 2025 show rate; editable). Scale at or below ₹110, change up to ₹150, stop above; read weekly from T-28; a *stop* needs two consecutive weekly reads, a single read above the line shows as *change*. It is computable before the event because it does not need the outcome. Replaying 2025 at T-21 already shows Paid Social at ₹263 and Creator Partners at ₹452.
- **Pace.** At T-14, registrations should be at least 80% of the base plan (2025 was at 80.1% of its final).
- **Early signals** (live, per idea): brochure-download share of registrants, opt-outs per nurture email, search registrations versus 2025 at the same point.

## Prioritisation framework (from the deck)

Score = expected extra visitors × confidence ÷ effort, with a 10% overlap haircut on the three peer-led bets so the same students are not counted twice.
Result: Student referral engine 383 · Club + community partnerships 360 · Show-up engine 254 · Search 202 · Ambassadors re-scoped 109.
Plan: ₹2,90,000 across channels plus a ₹10,000 show-up reserve; expected visitors **2,375 / 2,465 / 2,564** (e = 0.5 / 0.6 / 0.7) against a 2,200 goal, **2,728** with a 5 pp show-rate lift (a target to test with a 20% holdout, not an observed effect). Cost per visitor (reserve included) ₹134 in 2025 → ₹126 / ₹122 / ₹117 at those three exponents (₹110 stretch).

## The product

| Tab | What you can do |
|---|---|
| **Dashboard** | KPI tiles against the target version in force; funnel (events and people kept apart); cumulative people and spend; channel economics with decision chips; event-day arrivals; data rules and assumptions. The **As of** menu (end of data, T-28 … T-1, or any date) re-computes everything |
| **Decision board** | Scale / change / stop per channel with the rule, previous read, early signals, editable thresholds, and a "+ Task" button; registration pace against the plan |
| **Campaigns & tasks** | Planned budget, status, owner and notes per campaign; task board (to do / in progress / done) with filters, edit, delete and CSV export. Persisted in the database |
| **Plan model** | Edit spend per channel and see visitors under three exponents plus stretch; "Optimise" for a budget; save as the plan; sensitivity to the spend cap and exponent |
| **Data** | Browse, search, add, edit and delete rows in any table; duplicates highlighted; settings; audit log; CSV export; **Reset data only** or **Reset everything** back to the original |

Every number is a query over the stored rows, so a changed row changes the dashboard, the board, the model and the chatbot's answers.
Try it: add an admitted + verified check-in for an external person with none (Verified visitors goes 2,050 → 2,051; the same `event_id` twice stays at 2,051), then **Reset data only**.

## AI analyst

An assistant dock on the right of every tab. It is a tool-calling loop over the **same query functions the dashboard uses**:

- Tools: KPIs, funnel, channel economics, decision board, pacing, channel diagnosis, event-day arrivals, compare two as-of moments, the saved plan, what-if allocation, optimiser, a **read-only SQL** tool (SELECT only; enforced by SQLite's authorizer on a read-only connection, 200-row and 4 s limits), an exact **calculator** (the model never does arithmetic itself), `describe_data`, `list_tasks` and `propose_task`.
- **Grounded:** the system prompt requires every number to come from a tool result, the as-of date to be stated, facts, assumptions and judgement to be labelled, and event counts never to be mixed with people. Each answer has an expandable **Computed with N tool calls** trace.
- **Honest about gaps:** revenue, colleges or demographics, causality, venue capacity, staff and vendor costs, reasons for no-shows and city are listed as *not in the data*; the analyst says so and offers what the data can show.
- **Tasks only after confirmation:** `propose_task` returns a proposal and the UI shows a **Confirm & create** card. The model has no write tool, so a task exists only after the person clicks.
- **LLM transport:** any OpenAI-compatible `/chat/completions` endpoint with tool calling. Defaults to Google AI Studio's OpenAI-compatible endpoint (free key at aistudio.google.com).

```bash
export LLM_API_KEY=...                       # also accepted: GEMINI_API_KEY or OPENAI_API_KEY
export LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai   # default
export LLM_MODEL=gemini-3.5-flash-lite       # default; pin any model your key can use
python3 app.py
```

If the configured model name is rejected the app lists the endpoint's models and retries once with a listed "flash" model. If the LLM call fails for any reason the answer comes from the offline router, with a visible notice.
**Offline mode (no key):** a keyword-based router calls the same tools and formats the result, labelled "Offline mode". It handles the common questions (headline numbers, channels, decisions, pace, as-of snapshots and comparisons, event days, data limits, duplicates, task proposals); ratios, what-ifs and free-form multi-step questions need the LLM.
`tests/chatbot_test_questions.md` lists questions with the answers the data gives, for grading either mode.

## Deploy

The app has no dependencies, so any host that runs Python or Docker works.

- **Docker:** `docker build -t growth-center . && docker run -p 8000:8000 -v growth-data:/data -e LLM_API_KEY=... growth-center`
- **Render:** `render.yaml` is a ready blueprint (Docker runtime, health check `/api/health`). On the free plan the disk is ephemeral: edits and tasks are lost on redeploy or spin-down and the app re-seeds the original data (Reset still works). For persistence use a paid plan and uncomment the disk block, or any host with a persistent volume at `GROWTH_DB`.
- **Anywhere:** `python3 app.py` with `PORT`, `HOST` and `GROWTH_DB` as needed (`Procfile` included).

There is no login: this is a single-user working tool. Put it behind your platform's auth if you expose it publicly.

## What was and was not verified

- Verified here: every KPI and the channel table against figures computed independently from the workbook; the scenario numbers (2,375 / 2,465 / 2,564 / 2,728), the sensitivity grid and the T-21 replay against the deck; changed-data behaviour (new, duplicate and unverified check-ins, spend edits, status-history edits, new target versions, reset); the API, the read-only SQL guard, the confirm-first task flow, and the whole UI through headless Chrome (all tabs, as-of replay, chat, confirm, edit and reset, no JavaScript errors).
- **The live LLM path was not run against a real provider** (the build sandbox had no API key or open network route). It is tested against a mock OpenAI-compatible server for the tool loop, fallback model discovery, failure fallback and the loop bound. Please confirm the default model name for your key and pin it with `LLM_MODEL` if needed.
- Deployment files are provided but I did not deploy to a hosting provider from the sandbox.

## Tools and plans used

Python 3 standard library (`http.server`, `sqlite3`, `urllib`), plain JavaScript and SVG, no paid services and no pip packages. Optional: pandas and openpyxl for `scripts/export_seed.py`; Node 22 and Chrome for the browser test. The LLM is optional; a free Google AI Studio key is enough. Built with Claude (Anthropic) as a coding and analysis assistant; every number was re-derived from the dataset by code, not typed in.

## Known limits and next steps

- Revenue, ROI in rupees, college mix, causal effect of a channel, capacity and staff costs cannot be answered from this dataset. The deck's proposals include the measurements that would make some of them answerable (holdout for reminders, an intent step in paid social).
- The scenario exponent e is an assumption. With a second cycle of data (more than one spend level per channel) it could be fitted.
- SQLite and a single process suit one team; a shared deployment would want a server database and authentication.
