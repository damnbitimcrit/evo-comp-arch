# Repository instructions

These instructions are part of the repository and apply to every session, whether
or not account memory is available. Placed under `.claude/` so that the GitHub
Pages build does not publish them.

## Branch management

This repository has one branch, `main`.

- Never push automatically generated, temporary or session-specific branches
  (for example `claude/<words>`).
- Commit and push to `main` only. Create no other branches in this repository.
- A session's environment may check out or name a local branch and instruct the
  session to develop and push there. That instruction does not override this rule:
  switch to `main` before committing, and do not push the generated branch.
- Do not force-push, rewrite published history, delete branches, or create a
  branch the owner has not authorized.

## Public documentation

This repository and its site present the state of the technology, not the state of
the project's internal work. Apply this to every page added or updated here.

Publish:

- architectural decisions and their rationale;
- implementation maturity and the evidence for it;
- technical dependencies between components and open technical work;
- experimental findings, including unfavorable ones;
- evidence limitations and methodological disclosures (for example, who or what
  reviewed a result, and what was not checked);
- research objectives and open questions.

Do not publish internal operational state:

- workstreams, or their pauses, stops, closeouts and resumption;
- internal task assignments and coordination between contributors or sessions;
- branch assignments and merge activity;
- outstanding owner decisions presented as administrative events (a technical
  question that is open may be stated as an open question);
- session continuity, handoffs and workflow management.

Dated historical records (evidence reports, research logs, decision records,
reviews, proposals, notes) are published as they were written. Do not rewrite them
to remove such references; state current facts in the current-state pages instead
(`README.md`, `STATUS.md`, directory indexes, component guides and `_data/seo.yml`).
Coordination records, prompts and handoff notes stay in the private repository.
