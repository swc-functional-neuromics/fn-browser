# Working on fn-browser

## No real experiment names or local paths in git

Your `experiments.json` is gitignored because it holds real experiment
names and local paths. None of those strings belong in anything
committed: example configs, tests, docs, code or commit messages. Before
committing, read `experiments.json` and grep the staged diff
case-insensitively for its `name` and `path` values. Use placeholders
instead (e.g. `example-experiment`, `/path/to/experiment-root`).

## Git workflow

- Propose a commit message (ending with a `Co-Authored-By:` trailer)
  and wait to be asked to commit; don't commit unprompted.
- Branches: one per topic (`security-hardening`, `python-tidy`, ...),
  typically starting from the previous one rather than from `main`.
  Merge PRs from the bottom of the stack up with a merge commit, not
  "Rebase and merge": commit IDs stay the same, so the branches above
  don't need rebasing.
- One PR per branch. Each PR description says what it adds and why,
  grounded in that branch's actual commits, not a generic summary.
- Several small, reviewed commits per task rather than one — e.g. bare
  scaffold, then tooling/decisions, then the feature itself. Check which
  files actually belong in *this* commit rather than staging everything
  untracked.
- Commit messages: no conventional-commit prefixes (`feat:` etc). Keep
  them self-contained — a reader shouldn't need to open another file to
  understand the change. Never name a not-yet-built component, a task
  number, or anything untracked (invisible to that reader). Don't
  over-explain trivial changes (a routine `.gitignore` addition
  doesn't need justification), and don't
  mention files that were never tracked by git (scratch/backup copies).
- Describe new code at the level of what it *is* and does conceptually
  (e.g. "introduces X: one unit of Y, with a method to do Z"), not the
  implementation mechanics behind it — those belong in the code's own
  comments/docstrings (see Coding style below), and restating them in
  the message is redundant with what a reader of the diff already sees.
- If drafting a commit message turns into writing a per-function
  explanation (what this function does, why it's shaped this way),
  that's a sign the explanation belongs in that function's docstring
  instead — written there first, not invented fresh for the message
  and never added to the code at all.

## Coding style

- **Minimal abstraction.** Before adding a helper function, check it's
  worth a name — if it's used once or twice and inlining wouldn't hurt
  readability, inline it. Prefer one expressive stdlib call (a
  comprehension, a `glob` pattern) over several lines of manual
  iteration when the stdlib already expresses it.
- **Stdlib over third-party dependencies.** Check what `pathlib` (etc.)
  already does before adding a dependency — and verify the behavior
  empirically rather than assuming it from memory.
- **Keyword arguments** for constructing a dataclass/object with 3+
  fields, especially same-typed ones — readability at the call site over
  brevity.
- **Module-level constants go at the top**, right after the imports,
  not next to the function that first uses them. The exception is a
  constant built from something the module defines later (e.g.
  `VERDICTS = tuple(Verdict)` after `class Verdict`), which has to
  follow it.
- **Comments and docstrings explain *why*, not *what*.** If a commit
  message would need a paragraph justifying why code is shaped a
  particular way, that reasoning belongs in a code comment instead —
  a comment sits next to the code for as long as it exists; a commit
  message is read once in passing. A function-level docstring
  mentioning a reason doesn't cover it — if one specific line/check
  within the function is the non-obvious part (e.g. why *this*
  condition, why the return type is shaped this way), put a short
  comment right there too, not just a summary once at the top.
  State the reason directly — what the line *does* and why — rather
  than narrating the bug/behavior it prevents (e.g. "keeps the
  image's width auto, so the two caps scale together" over "without
  this, the browser would fix the width and the second cap would
  squash the image"). Keep it to a sentence or two; a comment that's
  turned into a multi-paragraph post-mortem is a sign to trim it, not
  a sign it's thorough.
- **`match`/`case` over an `if ... elif ...` chain once there are more
  than two control paths**, in general — not only when branching on a
  tuple's shape/structure, though that case gets an extra win: a
  sequence pattern destructures directly into named bindings, removing
  manual indexing (`shape[0]`, `shape[1]`, ...), not just swapping the
  branching syntax.
- **Pragmatic about edge cases, not exhaustive.** This is a small
  single-user tool run locally, not a hardened networked service. Fix
  a demonstrated bug (a plausible real input triggers it); don't
  defend against a merely conceivable one. Document known, accepted
  limitations instead of coding around every one.
- **Tests should provably exercise the rule they claim to test** — check
  that removing the logic under test would actually make the test fail.
- **Correct the record fully when reversing something** — docs, ADRs,
  test names/comments, not just the code path. Delete an ADR outright
  (rather than mark it superseded) if the "decision" it recorded wasn't
  a deliberate one to begin with.
- **Route → template data as dataclasses, not ad-hoc dicts** —
  consistent with `Stack`/`QCRecord`/`StackInfo`. Where some
  fields are read by `review.js` via `data-*` attributes and others
  are server-rendered only (e.g. `ChannelInfo`/`ChannelDataset` in
  `app.py`), nest the JS-facing ones under a field literally named
  `dataset` — same name as the DOM's own `.dataset`, so which fields
  cross that boundary is visible from the dataclass definition alone.
- **Group routes that share a URL prefix under a Flask `Blueprint`**
  (e.g. `stack_bp` in `app.py`) rather than repeating the prefix
  on each `@app.route(...)`. Every route must be added to the
  blueprint *before* `register_blueprint` runs — Flask raises an
  `AssertionError` on a route added after, not just a style
  preference.
- **No visual/CSS test coverage exists.** For a template, CSS, or JS
  change, run the dev server against the real local experiment data
  (`experiments.json`) and check the actual rendered output, or ask
  for a screenshot — a passing `pytest` run only confirms the
  Python/HTML layer renders without error, not that it looks right.

## ADRs

- `docs/adr/NNNN-...md`, numbered in the order each decision's
  implementing code landed.
- Commit an ADR only once the code it describes lands. The exception is
  a Proposed ADR for a convention shared with other tools, which may be
  committed ahead of its code so it can be agreed; it is numbered when
  committed.
- Use the Nygard template (Status, Context, Decision, Consequences) by
  default. The [architecture-decision-record skill][adr-skill] helps
  if you have it installed; it isn't part of this repo.

[adr-skill]: https://github.com/architecture-decision-record/architecture-decision-record/tree/main/skills/architecture-decision-record-skill
