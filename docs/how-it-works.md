# How it works

For each open PR/MR that has the trigger label and a head commit greenlight hasn't handled yet:

1. **Skip its own work.** If the head commit message contains `[greenlight]`, nothing happens until
   someone pushes again.
2. **Clone the head branch** (shallow) with the forge token.
3. **Collect issues** for the `.py`, `.yml` and `.yaml` files the PR changes:

    | Source | Becomes an issue when… |
    |---|---|
    | `review` | an inline review comment on that file is still open (GitHub: not outdated; GitLab: not resolved) |
    | `ci` | a failed job's log **names the file** (`path:LINE`, `File "…path", line N`); the fixer gets a short excerpt, not the whole log |
    | `static` | ruff / bandit / yamllint report it and CodeReviewer marks it `auto_fixable` |

4. **Fix** each file with CodeFixer — the smallest change that resolves the listed issues.
5. **Verify** without any LLM: the result must parse (`py_compile`, YAML or Jinja2) and the
   linters must not report more findings than before. Anything else is dropped.
6. **Deliver:**
    - `push: true` and not a fork → one commit `fix: apply local LLM fixes [greenlight]` pushed to the
      PR branch. CI runs again; a new failure is picked up on the next poll.
    - otherwise → the verified diff goes in the comment.
7. **Comment:** one summary comment (marked `<!-- greenlight -->`) is created or updated in place:
   what was fixed, what needs a human, and review comments on files greenlight can't verify.
8. **Remember** the head SHA in `greenlight_state.json`.

## Why only Python and YAML

Those are the files the Verifier can actually check. A review comment on a `.go` or `.md` file
isn't guessed at — it's listed under "can't verify" in the comment.

## Why CI issues need a file name in the log

So the model fixes something real. "Job failed" without a file pointer gives the model nothing
to ground on, and a guess in a random changed file is worse than doing nothing.
