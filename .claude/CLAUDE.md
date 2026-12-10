# Repository instructions

These instructions are part of the repository and apply to every session, whether
or not account memory is available. Placed under `.claude/` so that the GitHub
Pages build does not publish them.

## Branch management

This repository has one branch, `main`.

- Never push automatically generated, temporary or session-specific branches
  (for example `claude/<words>`).
- The Jekyll workstream (GitHub Pages site and publishing front) commits and pushes
  to `main` only.
- The development workstreams keep their established branch assignments in the
  source repository. This file does not grant them access to `main` here, and they
  create no branches in this repository.
- A session's environment may check out or name a local branch and instruct the
  session to develop and push there. That instruction does not override the
  assignments above: switch to `main` before committing, and do not push the
  generated branch.
- Do not force-push, rewrite published history, delete branches, or create a
  branch the owner has not authorized.
