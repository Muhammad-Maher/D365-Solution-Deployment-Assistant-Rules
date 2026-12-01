"""Writes the rule pack as a plain-English page: python render-pack.py ../sda-rules.json ../RULES.md

Every rule's detection is written as sentences, so a person can check the logic without reading JSON.
Run it after each change to the pack and commit RULES.md with it.
"""
import io
import json
import sys

# Facts that are true or false: what to say when they are true, and when they are false.
BOOL = {
    "package.managed": ("the package is managed", "the package is unmanaged"),
    "solution.packageTypeMismatch": ("the solution is installed in the target with the other package type",
                                     "the solution is not installed with the other package type"),
    "target.known": ("the component could be read in the target", "the component could not be read in the target"),
    "target.exists": ("the component exists in the target", "the component does not exist in the target"),
    "target.managed": ("the component is managed in the target", "the component is unmanaged only in the target"),
    "target.hasActiveLayer": ("the component has an unmanaged (Active) layer on top in the target",
                              "the component has no unmanaged layer on top in the target"),
    "target.installed.exists": ("the solution is installed in the target", "the solution is not installed in the target"),
    "target.installed.managed": ("the installed solution is managed", "the installed solution is unmanaged"),
    "target.publisher.exists": ("a publisher with the same unique name exists in the target",
                                "no publisher with the same unique name exists in the target"),
    "target.holdingSolution.exists": ("a holding solution (`<name>_Upgrade`) exists in the target",
                                      "no holding solution exists in the target"),
    "component.isCustom": ("the component is custom", "the component is a system component"),
    "component.hasPublisherPrefix": ("the component has this solution's publisher prefix",
                                     "the component does not have this solution's publisher prefix"),
    "dependency.fromActiveLayer": ("the required component exists only in Dev's unmanaged layer",
                                   "the required component belongs to a managed solution"),
    "dependency.requiredInPackage": ("the required component is in the package", "the required component is not in the package"),
    "parentTable.unmanagedOnlyInTarget": ("the component's table is itself unmanaged only in the target (reported once, for the table)",
                                          "the component's table is not unmanaged only in the target"),
    "target.parentSolution.exists": ("the installed patch's parent solution is in the target",
                                     "the installed patch's parent solution is not in the target"),
    "solution.parentMajorMinorDiffers": ("the package's major or minor version differs from the parent's in the target",
                                         "the package keeps the parent's major and minor version"),
    "target.choiceIsGlobal": ("the column uses a global choice in the target", "the column uses a local choice in the target"),
}

# Other facts, as noun phrases.
NOUN = {
    "package.uniqueName": "this solution's unique name",
    "package.version": "the package version",
    "package.packageType": "the package type",
    "package.publisher.uniqueName": "this solution's publisher",
    "package.publisher.prefix": "this solution's publisher prefix",
    "package.publisher.optionValuePrefix": "this solution's choice value prefix",
    "target.name": "the target's name",
    "target.stage": "the target's stage",
    "target.installed.version": "the version installed in the target",
    "target.installed.packageType": "the package type installed in the target",
    "target.publisher.prefix": "the target publisher's prefix",
    "target.publisher.optionValuePrefix": "the target publisher's choice value prefix",
    "target.layers": "the component's layers in the target",
    "target.topManagedLayer": "the top managed layer in the target",
    "target.baseLayer.solution": "the managed solution that owns the component in the target",
    "target.baseLayer.publisher": "the publisher of the solution that owns the component in the target",
    "target.columnType": "the column type in the target",
    "component.type": "the component type",
    "component.columnType": "the column type in the package",
    "prerequisite.requiredVersion": "the version the solution needs",
    "prerequisite.firstPartyPrefix": "the first-party prefix of the required solution's name",
    "target.installed.parentSolution": "the parent solution of the installed solution (it is a patch)",
    "component.prefix": "the component's prefix",
    "component.displayName": "the component's display name",
    "component.format": "the column format in the package",
    "component.dateTimeBehavior": "the date and time behavior in the package",
    "component.choiceKind": "the kind of choice in the package (global, local or none)",
    "component.globalChoice": "the global choice in the package",
    "target.dateTimeBehavior": "the date and time behavior in the target",
    "target.choiceName": "the choice used in the target",
}

OP = {
    "eq": "is", "ne": "is not", "eqIgnoreCase": "is (ignoring case)", "neIgnoreCase": "is not (ignoring case)",
    "in": "is one of", "notIn": "is not one of", "contains": "contains", "startsWith": "starts with", "endsWith": "ends with",
    "versionLt": "is lower than", "versionLte": "is the same as or lower than", "versionGt": "is higher than",
    "versionGte": "is the same as or higher than", "columnTypeDiffers": "is a different column type from",
}

SCOPE = {
    "solution": "once for each target",
    "component": "for each component in the solution",
    "missingDependency": "for each missing dependency the solution declares",
    "prerequisiteSolution": "for each other solution this solution depends on",
    "foreignPrefixGroup": "for each prefix in the solution that is not the publisher's",
    "runningOperation": "for each solution operation still running in the target",
}

CATEGORY = {
    "AutoFix": "Auto-fix: SDA applies it in Dev after one confirmation",
    "FixWithChoice": "Fix with your choice: SDA applies it in Dev after you pick the option",
    "GuidedFix": "Guided fix: you do it in Dev, SDA gives the steps",
    "TargetFix": "Target fix: a person does it in the target, SDA gives the checklist",
    "Prerequisite": "Prerequisite: install another solution in the target first",
    "Wait": "Wait: something is running in the target",
    "Escalate": "Escalate: no safe fix, the environment admin decides",
}


def noun(fact):
    return NOUN.get(fact, "`" + fact + "`")


def value(v):
    if isinstance(v, list):
        return ", ".join(value(x) for x in v)
    if isinstance(v, bool):
        return "true" if v else "false"
    return "`" + str(v) + "`"


def leaf(c):
    fact, op = c["fact"], c["op"]
    if op in ("exists", "notExists"):
        return noun(fact) + (" is known" if op == "exists" else " is not known")
    if fact in BOOL and op in ("eq", "ne") and isinstance(c.get("value"), bool):
        truth = c["value"] if op == "eq" else not c["value"]
        return BOOL[fact][0 if truth else 1]
    other = noun(c["valueFact"]) if "valueFact" in c else value(c.get("value"))
    return noun(fact) + " " + OP.get(op, op) + " " + other


def lines(c, depth=0):
    """The condition as nested bullet lines."""
    pad = "  " * depth
    if "always" in c:
        return [pad + "- always"]
    if "all" in c or "any" in c:
        items = c.get("all", c.get("any"))
        if len(items) == 1:
            return lines(items[0], depth)
        out = [pad + ("- all of:" if "all" in c else "- any of:")]
        for item in items:
            out += lines(item, depth + 1)
        return out
    if "not" in c:
        inner = c["not"]
        if "fact" in inner:
            return [pad + "- it is not true that " + leaf(inner)]
        return [pad + "- none of:"] + lines(inner, depth + 1)[1:] if ("any" in inner) else [pad + "- not:"] + lines(inner, depth + 1)
    return [pad + "- " + leaf(c)]


def fix_block(fix, out, indent=""):
    if "category" in fix:
        out.append(indent + "- **How it gets fixed:** " + CATEGORY.get(fix["category"], fix["category"]))
    if "decisionNeeded" in fix:
        out.append(indent + "- **Decide first:** " + (fix["decisionNeeded"] or "nothing"))
    for i, o in enumerate(fix.get("options", [])):
        tag = " *(SDA applies this in Dev: `" + o["action"] + "`)*" if "action" in o else " *(" + o["where"] + ")*"
        out.append(indent + "- **Option " + str(i + 1) + (", recommended" if i == 0 and len(fix["options"]) > 1 else "") + ":** " + o["label"] + tag)
    if fix.get("checklist"):
        out.append(indent + "- **Checklist for a person:**")
        for i, step in enumerate(fix["checklist"]):
            out.append(indent + "  " + str(i + 1) + ". " + step)


def render(pack):
    out = []
    p = pack["pack"]
    out.append("# SDA rules in plain words")
    out.append("")
    out.append("Generated from `sda-rules.json` (pack " + p["version"] + ", published " + p["publishedUtc"][:10]
               + ") by `tools/render-pack.py`. Do not edit this file; edit the pack and run the tool again.")
    out.append("")
    out.append("A rule never fires on data that could not be read: a test on an unknown value is not true.")
    out.append("")
    out.append("| Rule | Severity | Issue | How it gets fixed |")
    out.append("| --- | --- | --- | --- |")
    for r in pack["rules"]:
        out.append("| [" + r["id"] + "](#" + r["id"].lower() + ") | " + r["severity"] + ("" if r.get("enabled", True) else " (off)")
                   + " | " + r["title"] + " | " + r["fix"]["category"] + " |")
    for r in pack["rules"]:
        d = r["detect"]
        out += ["", "## " + r["id"], "", "**" + r["title"] + "**", ""]
        out.append("Severity **" + r["severity"] + "**" + ("" if r.get("enabled", True) else " · **switched off**")
                   + (" · stage " + r["stage"] if "stage" in r else "") + ".")
        if r.get("description"):
            out += ["", r["description"]]
        out += ["", "**Checked** " + SCOPE.get(d["scope"], d["scope"]) + ". **Reported when:**", ""]
        out += lines(d["when"])
        if "unless" in d:
            out += ["", "**Not reported when:**", ""] + lines(d["unless"])
        if d.get("requires"):
            out += ["", "**Must be readable** (otherwise the item is marked as not checked): " + ", ".join(noun(f) for f in d["requires"]) + "."]
        out += ["", "**Message:** " + r["message"], ""]
        fix_block(r["fix"], out)
        for v in r.get("variants", []):
            out += ["", "**Special case:** " + v.get("description", "") + " When:", ""]
            out += lines(v["when"])
            s = v["set"]
            if "severity" in s:
                out.append("- then the severity is **" + s["severity"] + "**")
            if "message" in s:
                out.append("- then the message is: " + s["message"])
            if "fix" in s:
                out.append("- then the fix changes:")
                fix_block(s["fix"], out, "  ")
        if r.get("docsUrl"):
            out += ["", "Docs: " + r["docsUrl"]]
    reader = pack.get("reader", {})
    if reader:
        out += ["", "## Reader lists", ""]
        out.append("| List | Values |")
        out.append("| --- | --- |")
        for key in ("notFoundErrorCodes", "ignoredPrefixes", "hiddenSolutions", "holdingSolutionSuffix", "runningOperationWindowHours"):
            if key in reader:
                v = reader[key]
                out.append("| `" + key + "` | " + (", ".join("`" + str(x) + "`" for x in v) if isinstance(v, list) else "`" + str(v) + "`") + " |")
        if "columnTypeMap" in reader:
            out.append("| `columnTypeMap` | " + "; ".join("`" + k + "` → " + ", ".join(v) for k, v in reader["columnTypeMap"].items()) + " |")
        if "layerComponentNames" in reader:
            out.append("| `layerComponentNames` | " + "; ".join(k + " → " + v for k, v in reader["layerComponentNames"].items()) + " |")
    return "\n".join(out) + "\n"


def main():
    if len(sys.argv) != 3:
        print("usage: python render-pack.py <sda-rules.json> <RULES.md>")
        return 2
    pack = json.load(io.open(sys.argv[1], encoding="utf-8-sig"))
    io.open(sys.argv[2], "w", encoding="utf-8", newline="\n").write(render(pack))
    print("written " + sys.argv[2])
    return 0


if __name__ == "__main__":
    sys.exit(main())
