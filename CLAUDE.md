# SDA rules repository

This repository holds the rule pack of the Solution Deployment Assistant (SDA), a tool that checks a Dataverse / Power Platform solution against target environments (QC, STG, PRD) before import. The tool downloads `sda-rules.json` from this repository on every run and uses it to find deployment problems and to suggest how to fix them. What you change here changes what every user of the tool is told, so be exact and conservative.

## Files

| File | Role | Edit by hand |
| --- | --- | --- |
| `sda-rules.json` | The rule pack. The only file the tool reads. | Yes |
| `RULES.md` | Readable copy of the rules, generated from the pack | No, regenerate it |
| `sda-rules.schema.json` | JSON Schema of the format | Only when the format changes |
| `tools/validate-pack.py` | Checks the pack | Only when the format changes |
| `tools/render-pack.py` | Writes `RULES.md` | Only when the format changes |
| `.github/workflows/validate.yml` | Runs both on every push and pull request | Rarely |

## What the tool reads from this file today

The tool (engine 0.2.0) uses, per rule: `enabled`, `severity`, `title`, `docsUrl`, and all of `fix` (`summary`, `category`, `where`, `decisionNeeded`, `options` with their actions, `checklist`). From `reader` it uses `notFoundErrorCodes`, `columnTypeMap`, `ignoredPrefixes`, `hiddenSolutions`, `holdingSolutionSuffix` and `runningOperationWindowHours`.

From engine 0.3.0 the tool also evaluates `detect`, `message`, `evidence` and `variants`, but by default only for rules that have no rule class in the tool's code (the 20 rules in this pack all have one; the tool can be switched to detect every rule from the pack, and tests prove both give the same findings). It does not use `description`, `stage` and `reader.layerComponentNames`. So:

- A new rule added here is **checked from the pack** by engine 0.3.0 and later (the run notes say "it is checked from the pack"); engine 0.2.0 does not check it ("this version of the tool cannot check it yet"). A rule that uses a fact added in 0.3.0 needs `pack.minEngineVersion` 0.3.0.
- A change to `detect`, `message` or `variants` of an existing rule has **no effect by default** while the tool's rule class detects that rule. Make it anyway when it corrects the rule, and say that the tool's code needs the same change.
- A change to severity, title, fix or `enabled` takes effect on every user's next run.

The tool rejects the whole file (and keeps using its last good copy) when a rule has an unknown severity, category or action, an action outside Dev, or a `FixWithChoice`/`AutoFix` rule without an option that has an action.

## Every change, in this order

1. Edit `sda-rules.json`.
2. Raise `pack.version` (`year.month.sequence`, for example `2026.12.1` to `2026.12.2`; a new month starts at `.1`) and set `pack.publishedUtc` to the current UTC time (`2026-12-05T10:00:00Z`).
3. `python tools/validate-pack.py sda-rules.json` must print `VALID`.
4. `python tools/render-pack.py sda-rules.json RULES.md`, then read the changed rule in `RULES.md` and confirm it says what was meant.
5. Commit `sda-rules.json` and `RULES.md` together, with a message that names the rule IDs and the reason.

Do not commit when step 3 fails. Do not change the format files (`sda-rules.schema.json`, `tools/*`) as part of a rule change.

## Rules you must not break

- **Never make the tool change a target environment.** An option may have an `action` only when its `where` is `Dev`, and the only actions are `set-solution-version`, `add-solution-component` and `remove-solution-component`. Every fix in QC, STG or PRD is an option with `"where": "Target"`, no `action`, and a `checklist` of steps for a person.
- **Never invent a fact, scope, operator or action.** Use only those listed below. If a check needs data the tool does not read (row counts, form XML, plug-in steps, flows, environment variables), it cannot be written in this file yet: say so and stop.
- **Never let a rule guess.** A test on a fact that is unknown or empty is false (this holds for `ne` too), so a plain condition never fires on missing data. `not` turns that false into true, so every fact used inside a `not` must also be in `detect.requires`; then the rule does not run when that data could not be read.
- **Do not lower a severity or switch a rule off to make deployments pass.** Change a severity only when the rule's description of what happens at import is wrong.
- **Do not rename evidence keys** of an existing rule. The tool's screen and its AI assistant read them by name.
- **Keep rule IDs stable.** An ID is never reused for another issue. To retire a rule, set `"enabled": false`; do not delete it.
- **Base every rule on a real error.** Name the Dataverse error code or message in `title` or `description` when there is one, and set `docsUrl` to the Microsoft Learn page when one exists. Do not write a rule from memory without a source.

## A rule

```json
{
  "id": "B01",
  "enabled": true,
  "stage": "Target",
  "severity": "Blocker",
  "title": "Managed component would overwrite an unmanaged base instance (8004F016)",
  "description": "A managed import cannot take over a component that exists in the target as unmanaged only.",
  "detect": {
    "scope": "component",
    "requires": ["target.managed"],
    "when": { "all": [ { "fact": "package.managed", "op": "eq", "value": true },
                       { "fact": "target.exists", "op": "eq", "value": true },
                       { "fact": "target.managed", "op": "eq", "value": false } ] },
    "unless": { "fact": "solution.packageTypeMismatch", "op": "eq", "value": true }
  },
  "message": "{component.typeName} '{component.name}' exists in {target.name} as unmanaged only. Importing it as managed fails with error 8004F016.",
  "evidence": [ { "key": "targetLayers", "fact": "target.layers" }, { "key": "packageType", "text": "managed" } ],
  "fix": {
    "summary": "In the target, back up the data and delete the unmanaged component, then import as managed.",
    "category": "TargetFix",
    "where": "Target",
    "decisionNeeded": "Does the component hold data in the target that must be kept?",
    "options": [ { "id": "delete-in-target", "label": "Back up the data, delete the unmanaged component in the target, then import as managed", "where": "Target" } ],
    "checklist": [ "Confirm in Solution layers that the component has only an unmanaged (Active) layer.", "Back up its data.", "Delete the component.", "Import the managed solution." ]
  },
  "variants": [ { "description": "Views and forms hold no row data.",
                  "when": { "fact": "component.type", "op": "notIn", "value": ["Entity", "Attribute"] },
                  "set": { "fix": { "decisionNeeded": null } } } ],
  "docsUrl": "https://learn.microsoft.com/..."
}
```

| Field | Rule |
| --- | --- |
| `id` | One letter and two digits. The letter is the issue family (next table); take the next free number in that family. |
| `severity` | `Blocker`: the import fails or rolls back. `High`: it imports but behaves wrongly, or the next upgrade fails. `Medium`: a manual step is needed after import. `Low`: hygiene. |
| `stage` | `Package`, `Source`, `Target`, `MetadataDiff`, `UpgradeSimulation` or `PostImport` |
| `title` | Short name of the issue, with the error code when there is one |
| `description` | What goes wrong and why, in one or two plain sentences |
| `detect` | Section "Detection" |
| `message` | One finding's text, with `{fact}` placeholders. Put an optional part in `[square brackets]`; it is dropped when a placeholder inside it is empty. Name the component and the target. |
| `evidence` | The facts a person needs to verify the finding. Each item has `key` and either `fact` or `text`. |
| `fix` | Section "Fix" |
| `variants` | Special cases. `when` plus `set`, which may change `severity`, `message` or parts of `fix`. Applied in order. |
| `docsUrl` | Microsoft Learn page, or `null` |

| Letter | Family |
| --- | --- |
| A | Missing dependencies |
| B | Managed and unmanaged layering |
| C | Publisher, prefix and solution identity |
| D | Schema mismatches (columns, choices, keys, relationships) |
| E | Processes, business process flows, plug-ins and code components |
| F | Environment configuration |
| G | Pipelines, upgrades and component removal |

## Detection

`detect.scope` says what the rule is checked for. Use only the facts of that scope and the common facts.

| Scope | Checked |
| --- | --- |
| `solution` | Once per target |
| `component` | For each component in the solution |
| `missingDependency` | For each missing dependency the solution declares |
| `prerequisiteSolution` | For each other solution this solution depends on |
| `foreignPrefixGroup` | For each prefix in the solution that is not the publisher's |
| `runningOperation` | For each solution operation still running in the target |

Conditions: `{ "fact": F, "op": OP, "value": V }`, `{ "fact": F, "op": OP, "valueFact": G }`, `{ "all": [...] }`, `{ "any": [...] }`, `{ "not": {...} }`, `{ "always": true }`. The rule fires when `when` holds and `unless` (optional) does not. `requires` lists facts that must be readable for the rule to run.

Operators: `eq`, `ne`, `eqIgnoreCase`, `neIgnoreCase`, `in`, `notIn` (list value), `exists`, `notExists` (no value), `contains`, `startsWith`, `endsWith`, `versionLt`, `versionLte`, `versionGt`, `versionGte`, `columnTypeDiffers`.

### Facts

**Common to every scope**: `package.uniqueName`, `package.version`, `package.managed`, `package.packageType`, `package.publisher.uniqueName`, `package.publisher.prefix`, `package.publisher.optionValuePrefix`, `target.name`, `target.stage`, `solution.packageTypeMismatch`.

| Scope | Facts |
| --- | --- |
| `solution` | `target.installed.exists`, `target.installed.version`, `target.installed.managed`, `target.installed.packageType`, `target.publisher.exists`, `target.publisher.prefix`, `target.publisher.optionValuePrefix`, `target.holdingSolution.exists`, `target.holdingSolution.uniqueName`, `target.holdingSolution.version`, `solution.versionComparison`, `solution.componentsWithOtherPackageType`, `target.installed.parentSolution` (set when the installed solution is a patch), `target.parentSolution.exists`, `target.parentSolution.uniqueName`, `target.parentSolution.version`, `solution.parentMajorMinorDiffers` |
| `component` | `component.type` (`Entity`, `Attribute`, `OptionSet`, `EntityRelationship`, `SavedQuery`, `Workflow`, `SystemForm`, `WebResource`, `CustomControl`), `component.typeName`, `component.name`, `component.displayName`, `component.schemaName`, `component.parent`, `component.id`, `component.isCustom`, `component.prefix`, `component.hasPublisherPrefix`, `component.columnType`, `component.expectedTargetColumnType`, `component.format`, `component.dateTimeBehavior` (`UserLocal` for behavior 1, otherwise unknown), `component.globalChoice`, `component.choiceKind` (`global`, `local`, `none`), `target.known`, `target.exists`, `target.managed`, `target.state`, `target.columnType`, `target.dateTimeBehavior`, `target.dateTimeFormat`, `target.choiceName`, `target.choiceIsGlobal`, `target.choiceKind`, `target.layers`, `target.hasActiveLayer`, `target.topManagedLayer`, `target.baseLayer.solution`, `target.baseLayer.publisher`, `parentTable.unmanagedOnlyInTarget` |
| `missingDependency` | `dependency.fromActiveLayer`, `dependency.requiredInPackage`, `dependency.requiredSolution`, `dependency.requiredSolutionVersion`, `required.type`, `required.typeName`, `required.name`, `dependent.typeName`, `dependent.name`, `target.known`, `target.exists`, `target.managed`, `target.state` |
| `prerequisiteSolution` | `prerequisite.solution`, `prerequisite.requiredVersion`, `prerequisite.componentCount`, `prerequisite.components`, `prerequisite.firstPartyPrefix` (the solution name's prefix when it is in `reader.ignoredPrefixes`), `target.installed.exists`, `target.installed.version`, `target.installed.state`, `target.installed.versionOrNotInstalled` |
| `foreignPrefixGroup` | `group.prefix`, `group.count`, `group.components` |
| `runningOperation` | `operation.name`, `operation.solution`, `operation.startedUtc` |

Before adding a rule, check that no existing rule already fires on the same case. Two rules must not report the same problem for the same component; use `unless` to keep them apart.

## Fix

| Field | Rule |
| --- | --- |
| `category` | `AutoFix` (the tool applies it in Dev after one confirmation; needs an option with an `action`), `FixWithChoice` (the user picks, then the tool applies it in Dev; needs an option with an `action`), `GuidedFix` (the user does it in Dev), `TargetFix` (a person does it in the target; needs a `checklist`), `Prerequisite` (install another solution first), `Wait` (something is running), `Escalate` (no safe fix; the environment admin decides) |
| `where` | `Dev`, `Target` or `None` |
| `decisionNeeded` | The question the user must answer before choosing, or `null` |
| `options` | The ways to fix it. The first option is the recommended one. `id` in kebab-case, unique within the rule. |
| `checklist` | Steps for a person in the target: what to check, what to back up, the action, how to verify. Start each step with a verb. |
| `summary` | The fix in one or two sentences; keep it consistent with the options |

Prefer, in this order: a fix in Dev over a fix in a target; a fix that loses no data; a fix that removes the cause over one that only lets this import pass. When a fix deletes something in a target, the checklist starts with a backup and states what a restore does not bring back.

## Reader lists

`reader` holds lists the tool uses while reading environments: `notFoundErrorCodes` (Dataverse codes that mean "does not exist", as `0x80040217`), `columnTypeMap` (column type in `customizations.xml` to attribute type names in metadata), `layerComponentNames`, `ignoredPrefixes`, `hiddenSolutions`, `holdingSolutionSuffix`, `runningOperationWindowHours`. Change them only with evidence from a real environment or Microsoft Learn, and say which in the commit message.

## Writing style

Plain, short sentences. Sentence case. Name things exactly as Dataverse does (table, column, choice, solution layer, managed, unmanaged). Messages state the fact and its effect ("Importing it as managed fails with error 8004F016."), not advice; advice goes in `fix`. No "please", no exclamation marks.

## When a request cannot be done here

Say so instead of forcing it into the file when it needs:

- a fact, scope, operator or action that is not listed above (a new tool version is needed);
- a fix that changes a target environment;
- a change to how the tool behaves when data is missing, or to whether ignored findings count in the verdict.
