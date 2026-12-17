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
