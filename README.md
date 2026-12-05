# Scav

Scav discovers Agent Skills for Claude Code, Codex, and Gemini CLI. Its portable
search, install, and removal commands work with Python 3.11+ on macOS and Linux.
The Claude Code plugin also profiles usage and aggregates Claude-specific
agents, commands, hooks, and MCP servers.

## Find and install skills

From this checkout, install the search helper for one client. Repeat with
`--runtime claude`, `--runtime codex`, or `--runtime gemini` as needed.

```bash
python3 scripts/scav.py install-helper --runtime codex
python3 scripts/scav.py find "вычитай русский текст" --runtime codex --json
python3 scripts/scav.py find PDF --runtime all --json
```

Ask the client to use `find-missing-skill`, or run search directly. Search shows
each source, its file path when available, and its status. A file in a native
catalog is marked `local`. Plugin caches and extension folders provide candidates.
Check the client's catalog to confirm that a skill can be invoked. In Gemini CLI
use `/skills reload` to refresh it. Open a new session in Claude Code or Codex if
the current catalog has not refreshed. Gemini workspace skills also require a
trusted workspace.

Use a skill's exact ID from the JSON results. Use the same runtime and scope for
installation and removal. `--scope workspace` writes into the selected
workspace, which defaults to the current directory. Portable trials use the
same explicit removal command.

```bash
python3 scripts/scav.py install-skill "<id from find>" --runtime gemini --trial
python3 scripts/scav.py remove-skill "<skill-name>" --runtime gemini
```

| Client | User install directory | Workspace directory |
|---|---|---|
| Claude Code | `~/.claude/skills` | `.claude/skills` |
| Codex | `~/.agents/skills` | `.agents/skills` |
| Gemini CLI | `~/.gemini/skills` | `.gemini/skills` |

Search also checks the compatible roots documented by the clients, including
`.agents/skills` for Gemini CLI and legacy Codex user skills. Use `--root` for
a directory outside the discovered roots, and pass the same root when installing
a result found there. `--github` queries public GitHub code through `gh`.
`fetch OWNER/REPO` stores a local checkout for inspection and prints its commit. Use the fetched
skill ID and pass the reviewed commit using `--revision <commit>` when installing
it. Portable installation copies the selected skill and its supporting files.
Review any code the skill asks the client to run before use.

## Claude Code plugin

```bash
claude plugin marketplace add rrrozhd/scav
claude plugin install scav@scav
```

The plugin commands use `uv`. To test the version from this checkout, use Claude
Code's local plugin loading or register this checkout as a local marketplace.

| Command | What it does |
|---|---|
| `/scav [days=90]` | Profile recent use, review the proposal, rebuild Scav, then disable approved sources |
| `/scav find <need>` | Search local skills and plugin components |
| `/scav add <source> <need>` | Copy and pin selected Claude components |
| `/scav unpin <id…>` | Make a pinned component eligible for pruning |
| `/scav eval [id…]` | Preview synthetic cases and offer a paid assessment |
| `/scav restore` | Restore absorbed source plugins and remove the generated components |

Claude's generated files are managed through Scav. The plugin's own skills
live in `skills-src/`. Scav state is stored in `~/.scav/`.

## Evaluation and history

```bash
python3 scripts/scav.py eval --component "<id>" --dry-run
python3 scripts/scav.py eval --component "<id>" --dry-run --cases-file prompts.json
```

A case file is a JSON array of prompt strings. A preview writes the cases
without reading conversation history or calling a model. A paid evaluation
uses Claude's plugin evaluator. Its default cases are synthetic. Passing
`--from-history` to a live evaluation explicitly permits reading local
conversation history and using selected prompts or referenced commit diffs in
model calls. `--run-servers` separately authorizes starting real MCP servers
for the Claude evaluation.

## Development

```bash
uv run --with pytest pytest -q tests
```

MIT, see [LICENSE](LICENSE).
