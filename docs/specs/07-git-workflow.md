# 07: Git workflow and commit standard

## Branching
- `main` is the only long-lived branch. Every approved task is committed and pushed here.
- No feature branches by default.
- A `wip/<short-name>` branch is allowed only when:
  1. the owner explicitly asks for one, or
  2. a change would break `main` and needs owner review before it is merged.
- A `wip/` branch is merged into `main` and deleted as soon as its tests pass.
- Tags for demo points: `round1-abstract` (11:45 AM) and `round2-demo` (3:30 PM). Tag only after the owner approves.

## Commit message format

    type(scope): short imperative summary

    Optional body explaining why the change was made, wrapped at 72 characters.

    Refs: REQ-BOOK-01, REQ-BOOK-02

## Examples

    feat(auth): add phone login with session and role check

    Passwords are checked with werkzeug hashes. The session stores only
    the user id, and the role is always read from the database.

    Refs: REQ-AUTH-01, REQ-AUTH-02

    feat(booking): reject overlapping lessons for instructor and vehicle

    Overlap returns 409 and writes no row, so double-booking cannot
    happen even when two requests arrive together.

    Refs: REQ-BOOK-01

    fix(cancel): keep count used for cancellations under 3 hours

    Refs: REQ-CNT-03

    test(rules): cover RTO date rollover across month and year

    Refs: REQ-RTO-02

    chore(setup): add seed script and demo users

    Refs: REQ-SET-02

## Type guide
| Type | Use for |
|---|---|
| feat | New behaviour from a REQ |
| fix | Correcting a bug in existing behaviour |
| test | Adding or changing tests only |
| refactor | Restructuring code with no behaviour change |
| docs | Spec, README, or comment changes only |
| chore | Setup, dependencies, config, `.gitignore` |
| style | Formatting or template-only changes |

## Rules
- The subject line is a command: "add", "fix", "reject", not "added" or "adds".
- Describe the behaviour change, not the file names.
- A commit that closes a REQ updates its status in `01-requirements.md` in the same commit.
- Breaking changes add `BREAKING CHANGE:` in the footer.

