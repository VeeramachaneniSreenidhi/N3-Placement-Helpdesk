# Lab log: N3 Placement Helpdesk

## Day 17
- Did: wrote policy (10 docs + 1 superseded) and drive data that cover the 30 eval questions.
- Problem: the original sample data had no real text, so no question could be answered.
- Next: tools and tests.

## Day 18
- Did: `search_policy`, `get_drive`, `make_prep_plan`, `save_plan` with one or more tests each.
- Next: MCP server and agent loop.

## Day 19
- Did: MCP server `n3-helpdesk` with 5 tools, no approve tool, audit and rate limit.
- To do: run the task end to end in Claude Code and record it.

## Day 20
- Did: Streamlit UI; saving a plan waits for the Placement Officer (name + PIN).
- Next: first eval run.

## Day 21
- Did: first eval run, 28/30 (93%). 5/5 "I don't know" on unanswerable cases.
- Problem: 2 multi-part questions only found one of two documents.
- Next: split multi-part questions into sub-queries.

## Day 22
- Did: README with diagram and 10 attack tests.
- To do: record the progress video.

## Day 23
- Did: Ask now answers drive questions (companies, dates, pay, rounds, eligibility) from the drive list with DRV citations; added 3 common-topic policies (registration, dress code, training); drives show base pay, CTC, job description and selection criteria; student IDs must be 1-1000; new UI.
- Eval: 33/35 (94%). EV-26 replaced (drive data now exists), 5 cases added.
- Next: split multi-part questions into sub-queries.
