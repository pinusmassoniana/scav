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

Ask the client to use `find-missing-skill`, or run search directly. Each
JSON result gives its source, path, why it matched, current catalog
availability, and one recommended action. Same-named sources appear in
`alternatives` even with `--limit 1`. Files and cache entries establish
discovery. Pass an exact ID or path with `--active` only when the current
catalog lists it as enabled. In Gemini CLI, use `/skills reload` to refresh
the catalog. Gemini workspace skills also require a trusted workspace.
Open a new session in Claude Code or Codex if its catalog has not refreshed.

Use the exact ID from the JSON results when installing. `--scope workspace`
writes into the selected workspace, which defaults to the current directory.
Use the same runtime and scope when managing the resulting copy.

```bash
python3 scripts/scav.py install-skill "<id from find>" --runtime gemini --trial
python3 scripts/scav.py trials --runtime gemini
python3 scripts/scav.py mark-used "<skill-name>" --runtime gemini
python3 scripts/scav.py keep-trial "<skill-name>" --runtime gemini
```

Use `remove-trial` in place of `keep-trial` to discard the trial. A retained
copy can still be removed with `remove-skill`. The trial commands read the
installation receipts and explicit usage marks. For a generated Claude
component, use the exact ID from `trials --scope plugin` with
`--runtime claude --scope plugin`. Refresh the Claude plugin after removing
a component in that scope.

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
| `/scav trials` | List trial sources, scopes, and usage marks |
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
