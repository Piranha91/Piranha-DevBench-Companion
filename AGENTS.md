# AGENTS.md

For any AI coding agent working in this repository: read [CLAUDE.md](CLAUDE.md), then `CLAUDE.local.md` when it exists. The local file is untracked and holds machine-specific context; if a task needs private context that is missing, name the missing path rather than inventing its contents.

The skills under `skills/<name>/SKILL.md` are plain Markdown with supporting `references/` and `scripts/` folders. A client that does not load skills automatically reads the `SKILL.md` for the task and the references it links. Claude-specific tool names and plugin loading need an equivalent in the current client; say so when one is missing.
