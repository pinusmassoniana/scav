---
name: find-missing-skill
description: Use when a task needs a missing skill or the user asks to find, try, install, or remove an Agent Skill in Claude Code, Codex, or Gemini CLI.
---

1. Check the current client's skill catalog first. If the task calls for using a skill and the catalog lists an enabled match, invoke that skill.
2. Run Scav with Python 3.11 or newer. In a standalone installation, the runner is `scripts/scav.py` next to this `SKILL.md`. In the Claude Code plugin, use `${CLAUDE_PLUGIN_ROOT}/scripts/scav.py` when the variable is set, or find the plugin root two directories above the skill folder. In a repository checkout use its `scripts/scav.py`. Quote the resolved path.
3. Run `python3 "<runner>" find "<need>" --runtime <claude|codex|gemini> --cwd "<project>" --limit 8 --json`. Pass `--active "<exact path or ID>"` only for an entry observed as enabled in the current catalog. Check other clients with `--runtime all`. Use `--catalogs` for Claude marketplaces. Add `--github` when public results are requested or local results are insufficient. Send generic search terms to GitHub.
4. Give one line for the best match: name and source, why it fits using `reason`, current catalog availability, and the next step from `action`. If same-named sources appear in `alternatives`, show their sources and paths before choosing. Confirm the exact source before installing when selection is ambiguous. Follow the relevant action below. If no result fits, continue with the tools available for the task.

| Action | What to do |
|---|---|
| `invoke` | Use the exact catalog entry. |
| `check_catalog` | Check the enabled entries in the current client. Report availability only after the exact entry is visible. |
| `reload_catalog` | In Gemini CLI use `/skills reload` and check `/skills list`. If the file is still absent from the list, report it as unavailable in this session, preserve the file, and continue the task with the available tools. |
| `review_import` | Check the current client's catalog first. If the entry is absent, offer a portable import for the requested client and scope. Show the exact source, path and scripts or dependencies. Install once that source and destination are authorized. |
| `request_fetch` | Show the GitHub repository and path. Once fetch is authorized, run `python3 "<runner>" fetch <owner>/<repo>`, inspect files as text, and identify the exact fetched result with `find --json`. Fetch authorization covers downloading and inspection. |
| `review_install` | Show the exact fetched skill path, commit, scripts or dependencies, destination client, and scope. Obtain installation approval for that selection. Review files as text. Run bundled scripts only during a subsequent authorized use of the skill. |
| `review_plugin` | For an authorized whole Claude marketplace plugin, run `claude plugin install <name>@<marketplace>` and verify in Claude. |
| `review_integration` | Present the hook or MCP result for review in its intended client. |

Install a portable skill with `install-skill "<id>" --runtime <client> --scope <user|workspace> --cwd "<project>"`. For a fetched skill, include `--revision <reviewed-commit>`. Use `--trial` for a trial copy. Report the exact installed path. In Gemini CLI reload with `/skills reload`. In Claude Code or Codex, check the current catalog or start a fresh session if it has not refreshed.

For a component specifically requested under the Claude Scav namespace, use `add --trial <id>` or `add <id>`, update Scav through Claude, and verify the resulting alias in Claude's catalog.

Use `trials --runtime <client> --cwd "<project>" --json` to show the trial source, path, scope, and explicit usage mark. Use `mark-used`, `keep-trial`, or `remove-trial` on the selected name with its exact runtime and scope. A Claude plugin trial uses its exact ID and `--scope plugin`. Refresh the Claude plugin after removing a plugin trial. Record usage only when the user requests it or explicitly confirms use. To remove an ordinary Scav-managed portable copy, use `remove-skill <name>` with the same runtime and scope.
