# Proposed

A dated list of what has been proposed for this repo and not yet agreed: a feature, a
fix or a change that someone raised and that may or may not be done.

## Keeping this list

- Add an entry when something is proposed and put off, so that it is not forgotten.
- Add new entries at the end.
- When the user agrees to a proposal, create its file in `docs/work/` and delete the
  entry here.
- When the user turns a proposal down, add an entry to `docs/DECISIONS.md` and delete
  the entry here.
- Before proposing something, search this file for an earlier entry on it.

## Entry format

```markdown
### YYYY-MM-DD: what is proposed, in one sentence

- Why: the reason, in a sentence or two.
```

## List

### 2026-12-18: turn on private vulnerability reporting, and check the community standards page

- Why: `SECURITY.md` and the issue forms send reporters to GitHub's private
  vulnerability reporting, which is off until the repo's owner turns it on with
  `gh api -X PUT "repos/{owner}/{repo}/private-vulnerability-reporting"` (read back
  with `gh api`, which should print `"enabled": true`). The repo's "Insights",
  "Community standards" page should then tick each community file. GitHub notifies the
  owner of a report only when they watch the repo with "All activity", or "Custom"
  with "Security alerts".
