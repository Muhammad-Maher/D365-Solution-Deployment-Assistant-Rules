# SDA rules

The rule pack of the Solution Deployment Assistant (SDA): the issues that make a Dataverse solution import fail or misbehave, how each one is detected, and how each one gets fixed.

SDA reads `sda-rules.json` from this repository on every run. When it cannot be retrieved, SDA uses its local copy.

## Files

| File | Content |
| --- | --- |
| `sda-rules.json` | The rule pack |
| `CLAUDE.md` | Instructions for an AI assistant (Claude Code) that edits the pack: the format, the facts, and the rules it must not break. Copy it as `AGENTS.md` for other assistants. |
| `sda-rules.schema.json` | JSON Schema of the format. VS Code uses it for validation and auto-complete through the `$schema` line in the pack. |
| `RULES.md` | Every rule in plain words, generated from the pack. Read this to review the logic. |
| `tools/validate-pack.py` | Checks a pack. No packages needed. |
| `tools/render-pack.py` | Writes `RULES.md` from the pack |
| `.github/workflows/validate.yml` | Runs the validator on every push and pull request |

The tool reads only `sda-rules.json`. Today it takes from each rule the severity, title, docs link, fix and options, and whether it is enabled, plus the `reader` lists; detection and messages are still in the tool's code (see `CLAUDE.md`, "What the tool reads from this file today"). The other files are for the people who edit it: `RULES.md` is a generated, readable copy of the same rules, and the schema and tools check the file before it is published.

The format is described in `3-Architecture\6-Rule Pack Format.md` of the SDA project.

## Changing the pack

1. Edit `sda-rules.json`.
2. Raise `pack.version` (`year.month.sequence`) and set `pack.publishedUtc`.
3. Run the validator:

```powershell
python tools/validate-pack.py sda-rules.json
```

4. Write `RULES.md` again and check it reads as you meant:

```powershell
python tools/render-pack.py sda-rules.json RULES.md
```

5. Commit both files and open a pull request. The pack is published when it is merged to `main`.

## What a pack may contain

- Rules that use the scopes, facts and operators of format 1.0.
- An `action` only on an option with `"where": "Dev"`, and only `set-solution-version`, `add-solution-component` or `remove-solution-component`.
- No code. The tool executes nothing from this file, and it never changes a target environment.

## URLs the tool reads

| Order | URL |
| --- | --- |
| 1 | `https://raw.githubusercontent.com/Muhammad-Maher/D365-Solution-Deployment-Assistant-Rules/main/sda-rules.json` |
| 2 | `https://cdn.jsdelivr.net/gh/Muhammad-Maher/D365-Solution-Deployment-Assistant-Rules@main/sda-rules.json` |

Repository: https://github.com/Muhammad-Maher/D365-Solution-Deployment-Assistant-Rules (public, so both URLs work without sign-in).
