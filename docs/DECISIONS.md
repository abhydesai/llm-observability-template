# Decisions

A dated log of decisions about this repo: what was chosen, and what was turned down or not
built.

## Keeping this log

- Add an entry when the user decides for or against something that someone might later
  question or redo, for example a feature that was considered and not built. Leave out
  routine implementation detail.
- Add new entries at the end. Don't edit old entries. To reverse a decision, add a new
  entry that names the one it replaces.
- Before proposing a new approach or feature, search this file for an earlier decision on
  it.
- When this file gets long, move the older entries to `docs/decisions/` and link to them
  from here.

## Entry format

```markdown
### YYYY-MM-DD: the decision in one sentence

- Why: the reason, in a sentence or two.
- Rejected or not built: what was turned down, and why.
```

## Log

### 2026-12-18: traces go to a store the team hosts, and to no hosted platform

- Why: traces hold personal data, so they stay on the team's own infrastructure. The
  tools are free to use and to host, and running them needs no account with their
  maker.
- Rejected or not built: a hosted tracing platform such as LangSmith.

### 2026-12-18: the template writes no trace store and no screen of its own

- Why: a production team runs an existing trace store and does not write one. The
  store's own web screen is where traces are read.
- Rejected or not built: a SQLite store with a command-line reader. The tests get a run
  with no service from an in-memory exporter and a stand-in for the store.

### 2026-12-18: the trace store is Phoenix

- Why: it runs as one container, which keeps the local stack small enough to start
  with one command and to understand whole. It takes OpenTelemetry's wire format and
  reads OpenTelemetry's GenAI attribute names.
- Rejected or not built: Langfuse, whose license is MIT and which runs as six services;
  Jaeger, which has no feedback and no views for model calls. Phoenix's license is the
  Elastic License 2.0. It is free to use, change and host, it forbids offering Phoenix
  itself as a hosted service, and it is not an open-source license by the Open Source
  Initiative's definition. This was known when Phoenix was chosen. The store is a swap
  point.

### 2026-12-18: the local Phoenix starts with sign-in off

- Why: the stack and the demo then start with no `.env` file and no login. The sign-in
  is to the team's own Phoenix and involves no account anywhere else. A deployed
  Phoenix keeps sign-in on, and the library has a setting for its key.
- Rejected or not built: sign-in on in the local stack, with two secrets set in `.env`
  and one login on the screen.

### 2026-12-18: the local Phoenix has its assistant and its requests to the public internet turned off

- Why: Phoenix starts an assistant with web access and fetches fonts and model prices
  from the public internet. Traces hold personal data, and the store was chosen so
  that they stay on the team's infrastructure.
- Rejected or not built: Phoenix's defaults.

### 2026-12-18: feedback is recorded and scores nothing; traces are not exported to evaluation cases

- Why: feedback is what a person said about one answer: a rating, a correction or a
  note. Evaluation is another project's concern, and Phoenix has a dataset feature of
  its own for picking traces.
- Rejected or not built: an export of chosen traces as evaluation cases, and scoring of
  live traces.

### 2026-12-18: feedback is recorded against one request, not against a trace

- Why: a trace can hold more than one request, when another service sends two under
  its own trace. Recorded against the trace, the rating of the second answer would
  replace the rating of the first. The application returns a small reference with its
  answer, the trace id and the request's span id, and passes it back with the feedback.
- Rejected or not built: feedback against a trace id. Several feedback records on one
  request are not built.

### 2026-12-18: the library works out no cost

- Why: Phoenix prices a model call itself, from the model's name and the token counts,
  with its own price table, and its cost is the one its screen totals. A second price
  table in the library would have to be kept in step with it.
- Rejected or not built: a price file and a cost function in the library, with the
  cost written to the span. A model Phoenix does not know shows no cost until a price
  for it is added in Phoenix.

### 2026-12-18: the redaction function is required and has no default

- Why: with a default that passes text through, turning capture on would send raw
  prompts and replies to the store without anyone having written that line.
- Rejected or not built: a default that passes text through, and a default that masks
  everything.

### 2026-12-18: a feedback's correction and note are recorded with capture off, after redaction

- Why: the person sent them to be stored. The capture setting covers what the
  application records on its own: prompts, replies and exception text.
- Rejected or not built: dropping the correction and the note when capture is off.

### 2026-12-18: the text of a retrieval or a tool call is not recorded

- Why: the scope names prompts, replies and exception text. In the example the prompt
  already holds the policy and the order.
- Rejected or not built: the query, the documents, the arguments and the result on
  retrieval and tool spans. Stack traces are not recorded either.

### 2026-12-18: spans use OpenTelemetry's GenAI attribute names

- Why: they are the names that trace stores read. The one attribute Phoenix needs
  beyond them, the kind of a request, a retrieval and a wait, is written by the
  Phoenix file only, which keeps the store a swap point.
- Rejected or not built: Phoenix's own attribute names throughout the library.

### 2026-12-18: a wait on a person is saved and recorded when the person answers

- Why: a wait can last longer than the process that started it. The saved record has
  plain fields, so the application can keep it with its pending task.
- Rejected or not built: a span held open in memory until the answer.

### 2026-12-18: the example is a small support assistant, and its demo runs with capture on

- Why: the example exists to produce traces worth reading and must not outweigh the
  library. Every text in the demo is made up, and a trace with no prompt or reply shows
  little. The library's own default for capture stays off.
- Rejected or not built: a database, a web server or a screen for the example.

### 2026-12-18: a project setting and caller attributes are built, and the example uses one project

- Why: several applications can share one store, and traces can be filtered by a
  caller's own attribute such as a customer id.
- Rejected or not built: keeping one customer's traces from another's readers, which is
  the store's concern.

### 2026-12-18: add the community files from agent-repo-template 2026-12-13

- Why: the repo is public, and GitHub's Community standards checklist looks for a code
  of conduct, a contributing guide, a security policy, issue forms and a pull request
  template. All five were added, as in the other public templates of the set, with a
  limit of about 700 changed lines a pull request. Security reports go through GitHub's
  private vulnerability reporting.
- Rejected or not built: an email address for reports, since the maintainer is one
  person.

### 2026-12-18: the tests run with sockets blocked

- Why: rule 25 says the test suite opens no network connection. pytest-socket's
  `--disable-socket` makes any attempt fail the test, and one test checks that it is on.
- Rejected or not built: Playwright and its browser in CI, since the repo has no
  frontend.

### 2026-12-18: the secrets scan passes over the local harness's folders

- Why: `gitleaks dir .` reads git-ignored folders too, and the planning records, the
  panels, the briefs and `.scratch/` hold paths inside the home folder. Git ignores
  them, so they never reach the repo. The rule still applies to every tracked file,
  and CI scans every commit.
- Rejected or not built: removing the home-folder rule.
