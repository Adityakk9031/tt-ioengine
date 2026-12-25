# AGENTS.md: start here

For any AI agent (Claude Fable, Claude Opus, or another) that continues this project.

1. Read [CONTEXT.md](CONTEXT.md): what we are building, what is done, what is left, and what went wrong before.
2. Read [CLAUDE.md](CLAUDE.md): the project rules, the pin plan and the test commands. These rules are binding.
3. Check that the facts still hold before you build on them. This takes about 2 minutes:

   ```bash
   cd ~/Documents/GitHub/tt-ioengine && git status && git log --oneline -5
   cd test && source ~/.venvs/tt-ioengine/bin/activate && ./run_parallel.sh && python -m pytest -q ../asm
   gh run list --repo Adityakk9031/tt-ioengine --limit 6
   ```
   Expected: 40 chip tests and 48 assembler tests pass.
4. Tell the owner in simple words what you found and which step of "What is left" in CONTEXT.md you suggest first.

## The short version of the rules

- The owner is new to Verilog. Explain every new module in simple words before writing it.
- Keep the code simple: plain Verilog-2005 in `src/`, short comments, no clever tricks.
- Test first, then Verilog. Run all tests after every change.
- Never change the tile size (8x4). Nothing from `voice/` goes into `src/`.
- After a change in `src/` or `src/config.json`, build the layout again. It counts only when the routed layout
  passes timing in all three conditions, the precheck passes, and the tests pass on the real gates.
- `docs/ISA.md`, `src/engine.v` and `asm/ioasm.py` change together.
- One line in `docs/DECISIONS.md` for every design decision. Log AI use in `docs/AI_USAGE.md`.
- The repo is public. No email addresses, passwords or private data in files or commits. Commit or push only
  when the owner asks.
- Report honestly: say what was not tested. "Works in simulation" is not "works on hardware".

At the end of a work session, update "Where we are" and "What is left" in CONTEXT.md.
