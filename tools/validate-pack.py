"""Checks an SDA rule pack (sda-rules.json). No packages needed: python validate-pack.py ../sda-rules.json

It checks what the JSON Schema cannot: that every fact exists for the rule's scope, that an operator has the
right kind of value, that only Dev options carry an action, and that message placeholders are known facts.
Exit code 0 = valid, 1 = problems found. Run it before publishing a new pack.
"""
import io
import json
import re
import sys

SEVERITIES = {"Blocker", "High", "Medium", "Low"}
WHERE = {"Dev", "Target", "None"}
CATEGORIES = {"AutoFix", "FixWithChoice", "GuidedFix", "TargetFix", "Prerequisite", "Wait", "Escalate"}
ACTIONS = {"set-solution-version", "add-solution-component", "remove-solution-component"}
STAGES = {"Package", "Source", "Target", "MetadataDiff", "UpgradeSimulation", "PostImport"}
OPS_NO_VALUE = {"exists", "notExists"}
OPS_LIST = {"in", "notIn"}
OPS = {"eq", "ne", "eqIgnoreCase", "neIgnoreCase", "contains", "startsWith", "endsWith",
       "versionLt", "versionLte", "versionGt", "versionGte", "columnTypeDiffers"} | OPS_NO_VALUE | OPS_LIST

# Facts the engine provides. Format 1.0. A new fact needs a new engine version (pack.minEngineVersion).
COMMON = {
    "package.uniqueName", "package.version", "package.managed", "package.packageType",
    "package.publisher.uniqueName", "package.publisher.prefix", "package.publisher.optionValuePrefix",
    "target.name", "target.stage", "solution.packageTypeMismatch",
}
TARGET_ITEM = {"target.known", "target.exists", "target.managed", "target.state"}
FACTS = {
    "solution": {
        "target.installed.exists", "target.installed.version", "target.installed.managed", "target.installed.packageType",
        "target.publisher.exists", "target.publisher.prefix", "target.publisher.optionValuePrefix",
        "target.holdingSolution.exists", "target.holdingSolution.uniqueName", "target.holdingSolution.version",
        "solution.versionComparison", "solution.componentsWithOtherPackageType",
        "target.installed.parentSolution", "target.parentSolution.exists", "target.parentSolution.uniqueName", "target.parentSolution.version",
        "solution.parentMajorMinorDiffers",
    },
    "component": TARGET_ITEM | {
        "component.type", "component.typeName", "component.name", "component.schemaName", "component.parent", "component.id",
        "component.isCustom", "component.prefix", "component.hasPublisherPrefix", "component.columnType", "component.expectedTargetColumnType",
        "target.columnType", "target.layers", "target.hasActiveLayer", "target.topManagedLayer",
        "target.baseLayer.solution", "target.baseLayer.publisher", "parentTable.unmanagedOnlyInTarget",
        "component.displayName", "component.format", "component.dateTimeBehavior", "component.globalChoice", "component.choiceKind",
        "target.dateTimeBehavior", "target.dateTimeFormat", "target.choiceName", "target.choiceIsGlobal", "target.choiceKind",
    },
    "missingDependency": TARGET_ITEM | {
        "dependency.fromActiveLayer", "dependency.requiredInPackage", "dependency.requiredSolution", "dependency.requiredSolutionVersion",
        "required.type", "required.typeName", "required.name", "dependent.typeName", "dependent.name",
    },
    "prerequisiteSolution": {
        "prerequisite.solution", "prerequisite.requiredVersion", "prerequisite.componentCount", "prerequisite.components",
        "prerequisite.firstPartyPrefix", "target.installed.exists", "target.installed.version", "target.installed.state", "target.installed.versionOrNotInstalled",
    },
    "foreignPrefixGroup": {"group.prefix", "group.count", "group.components"},
    "runningOperation": {"operation.name", "operation.solution", "operation.startedUtc"},
}
PLACEHOLDER = re.compile(r"\{([a-zA-Z.]+)\}")

# Evidence keys per rule: a contract with the findings file, the plugin and the AI skill (review finding F3).
# A change here needs the skill's references/findings-schema.md changed in the same pull request.
KNOWN_EVIDENCE = {
    "A01": ["requiredBy", "sourceLayer", "targetState"],
    "A02": ["requiredSolution", "requiredVersion", "installedVersion", "requiredComponents"],
    "A07": ["requiredSolution", "requiredVersion", "installedVersion", "requiredComponents", "firstPartyBy"],
    "B07": ["targetIsManaged", "viewName", "targetLayers"],
    "C02": ["controlPrefix", "publisherPrefix"],
    "C05": ["packageVersion", "installedVersion", "parentSolution"],
    "C06": ["patchVersion", "parentSolution", "parentVersion"],
    "D02": ["packageFormat", "packageBehavior", "targetBehavior", "targetFormat"],
    "D03": ["packageChoice", "targetChoice"],
    "B01": ["targetIsManaged", "targetLayers", "packageType"],
    "B03": ["targetLayers"],
    "B04": ["topSolution", "targetLayers"],
    "B05": ["owningSolution", "owningPublisher", "packagePublisher", "targetLayers"],
    "B09": ["installedAs", "packageType", "componentsAffected"],
    "C01": ["publisherPrefix", "foreignPrefix", "count", "components"],
    "C03": ["packagePrefix", "targetPrefix", "packageOptionValuePrefix", "targetOptionValuePrefix"],
    "C04": ["packageVersion", "installedVersion"],
    "D01": ["packageType", "expectedTargetType", "targetType"],
    "F13": ["solution", "operation", "startedUtc"],
    "G01": ["holdingSolution", "holdingVersion"],
}


class Checker:
    def __init__(self):
        self.problems = []
        self.warnings = []

    def add(self, where, text):
        self.problems.append(where + ": " + text)

    def warn(self, where, text):
        self.warnings.append(where + ": " + text)

    @staticmethod
    def facts_under_not(c, inside=False):
        """Facts read inside a 'not' (review finding F1)."""
        if not isinstance(c, dict):
            return []
        if "not" in c:
            return Checker.facts_under_not(c["not"], True)
        found = []
        for key in ("all", "any"):
            for item in c.get(key, []) if isinstance(c.get(key), list) else []:
                found += Checker.facts_under_not(item, inside)
        if inside and "fact" in c:
            found.append(c["fact"])
        return found

    def fact(self, where, name, scope):
        if name not in COMMON and name not in FACTS[scope]:
            self.add(where, "fact '%s' does not exist for scope '%s'" % (name, scope))

    def template(self, where, text, scope):
        if text.count("[") != text.count("]"):
            self.add(where, "unbalanced [ ] in template")
        for name in PLACEHOLDER.findall(text):
            self.fact(where, name, scope)

    def condition(self, where, c, scope):
        if not isinstance(c, dict):
            self.add(where, "a condition must be an object")
            return
        keys = set(c)
        if keys == {"always"}:
            if c["always"] is not True:
                self.add(where, "'always' must be true")
        elif keys == {"all"} or keys == {"any"}:
            items = c.get("all", c.get("any"))
            if not isinstance(items, list) or not items:
                self.add(where, "'all' and 'any' need a non-empty list")
                return
            for i, item in enumerate(items):
                self.condition("%s[%d]" % (where, i), item, scope)
        elif keys == {"not"}:
            self.condition(where + ".not", c["not"], scope)
        elif "fact" in c and "op" in c:
            self.fact(where, c["fact"], scope)
            op = c["op"]
            if op not in OPS:
                self.add(where, "unknown operator '%s'" % op)
                return
            has_value, has_fact = "value" in c, "valueFact" in c
            if op in OPS_NO_VALUE:
                if has_value or has_fact:
                    self.add(where, "'%s' takes no value" % op)
            elif has_value == has_fact:
                self.add(where, "'%s' needs exactly one of 'value' and 'valueFact'" % op)
            elif op in OPS_LIST and not (has_value and isinstance(c["value"], list) and c["value"]):
                self.add(where, "'%s' needs a non-empty list in 'value'" % op)
            if has_fact:
                self.fact(where, c["valueFact"], scope)
            extra = keys - {"fact", "op", "value", "valueFact"}
            if extra:
                self.add(where, "unknown keys %s" % sorted(extra))
        else:
            self.add(where, "not a condition: use all, any, not, always, or fact with op")

    def fix(self, where, fix, scope, partial):
        if not isinstance(fix, dict):
            self.add(where, "'fix' must be an object")
            return
        if not partial:
            for key in ("summary", "category", "where", "options"):
                if key not in fix:
                    self.add(where, "'%s' is required" % key)
        if "category" in fix and fix["category"] not in CATEGORIES:
            self.add(where, "unknown category '%s'" % fix["category"])
        if "where" in fix and fix["where"] not in WHERE:
            self.add(where, "unknown where '%s'" % fix["where"])
        if fix.get("decisionNeeded") is not None and not isinstance(fix["decisionNeeded"], str):
            self.add(where, "'decisionNeeded' must be text or null")
        ids = set()
        for i, o in enumerate(fix.get("options", [])):
            w = "%s.options[%d]" % (where, i)
            for key in ("id", "label", "where"):
                if key not in o:
                    self.add(w, "'%s' is required" % key)
            if o.get("id") in ids:
                self.add(w, "option id '%s' is used twice" % o.get("id"))
            ids.add(o.get("id"))
            if o.get("where") not in WHERE:
                self.add(w, "unknown where '%s'" % o.get("where"))
            if "action" in o:
                if o["action"] not in ACTIONS:
                    self.add(w, "unknown action '%s'. The tool has only: %s" % (o["action"], ", ".join(sorted(ACTIONS))))
                if o.get("where") != "Dev":
                    self.add(w, "an action is allowed only with where = Dev. The tool never changes a target.")
        category, options = fix.get("category"), fix.get("options", [])
        if category in ("AutoFix", "FixWithChoice") and "options" in fix and not any("action" in o for o in options):
            self.add(where, "category %s needs at least one option with an action" % category)
        if category == "TargetFix" and "checklist" in fix and not fix["checklist"]:
            self.add(where, "a TargetFix needs a checklist for the person who does it")
        if category == "TargetFix" and not partial and not fix.get("checklist"):
            self.add(where, "a TargetFix needs a checklist for the person who does it")

    def rule(self, i, r, seen):
        rid = r.get("id", "?")
        where = "rules[%d] %s" % (i, rid)
        if not re.match(r"^[A-Z][0-9]{2}$", str(rid)):
            self.add(where, "id must look like B01")
        if rid in seen:
            self.add(where, "id is used twice")
        seen.add(rid)
        for key in ("severity", "title", "detect", "message", "fix"):
            if key not in r:
                self.add(where, "'%s' is required" % key)
        if r.get("severity") not in SEVERITIES:
            self.add(where, "unknown severity '%s'" % r.get("severity"))
        if "stage" in r and r["stage"] not in STAGES:
            self.add(where, "unknown stage '%s'" % r["stage"])
        detect = r.get("detect", {})
        scope = detect.get("scope")
        if scope not in FACTS:
            self.add(where, "unknown scope '%s'" % scope)
            return
        if "when" not in detect:
            self.add(where, "detect needs 'when'")
        else:
            self.condition(where + ".detect.when", detect["when"], scope)
        if "unless" in detect:
            self.condition(where + ".detect.unless", detect["unless"], scope)
        for name in detect.get("requires", []):
            self.fact(where + ".detect.requires", name, scope)
        # F1: the tool evaluates with three-valued logic, so 'not' over an unknown fact stays unknown and the rule
        # does not fire. Listing the fact in 'requires' still says it plainly. Common facts are always read.
        for part in ("when", "unless"):
            for name in self.facts_under_not(detect.get(part)):
                if name not in detect.get("requires", []) and name not in COMMON:
                    self.warn(where + ".detect." + part, "fact '%s' is used inside 'not' but is not in detect.requires" % name)
        self.template(where + ".message", r.get("message", ""), scope)
        keys = set()
        for j, e in enumerate(r.get("evidence", [])):
            w = "%s.evidence[%d]" % (where, j)
            if e.get("key") in keys:
                self.add(w, "evidence key '%s' is used twice" % e.get("key"))
            keys.add(e.get("key"))
            if ("fact" in e) == ("text" in e):
                self.add(w, "needs exactly one of 'fact' and 'text'")
            if "fact" in e:
                self.fact(w, e["fact"], scope)
            if "text" in e:
                self.template(w, e["text"], scope)
        if rid in KNOWN_EVIDENCE and [e.get("key") for e in r.get("evidence", [])] != KNOWN_EVIDENCE[rid]:
            self.warn(where + ".evidence", "keys %s differ from the known keys %s; update the AI skill's findings-schema.md in the same change"
                      % ([e.get("key") for e in r.get("evidence", [])], KNOWN_EVIDENCE[rid]))
        self.fix(where + ".fix", r.get("fix", {}), scope, False)
        for j, v in enumerate(r.get("variants", [])):
            w = "%s.variants[%d]" % (where, j)
            if "when" not in v or "set" not in v:
                self.add(w, "needs 'when' and 'set'")
                continue
            self.condition(w + ".when", v["when"], scope)
            s = v["set"]
            extra = set(s) - {"severity", "message", "fix"}
            if extra or not s:
                self.add(w, "'set' may change only severity, message and fix")
            if "severity" in s and s["severity"] not in SEVERITIES:
                self.add(w, "unknown severity '%s'" % s["severity"])
            if "message" in s:
                self.template(w + ".message", s["message"], scope)
            if "fix" in s:
                self.fix(w + ".fix", s["fix"], scope, True)

    def pack(self, d):
        if d.get("schemaVersion") != "1.0":
            self.add("schemaVersion", "must be \"1.0\"")
        p = d.get("pack", {})
        if not re.match(r"^\d{4}\.\d{1,2}\.\d+$", str(p.get("version", ""))):
            self.add("pack.version", "must look like 2026.12.1")
        if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", str(p.get("publishedUtc", ""))):
            self.add("pack.publishedUtc", "must look like 2026-12-01T00:00:00Z")
        if not re.match(r"^\d+\.\d+\.\d+$", str(p.get("minEngineVersion", ""))):
            self.add("pack.minEngineVersion", "must look like 0.2.0")
        reader = d.get("reader", {})
        for code in reader.get("notFoundErrorCodes", []):
            if not re.match(r"^0x[0-9A-Fa-f]{8}$", str(code)):
                self.add("reader.notFoundErrorCodes", "'%s' must look like 0x80040217" % code)
        for key, names in reader.get("columnTypeMap", {}).items():
            if not isinstance(names, list) or not names:
                self.add("reader.columnTypeMap." + key, "needs a non-empty list")
        rules = d.get("rules")
        if not isinstance(rules, list) or not rules:
            self.add("rules", "needs at least one rule")
            return
        seen = set()
        for i, r in enumerate(rules):
            self.rule(i, r, seen)


def main():
    if len(sys.argv) != 2:
        print("usage: python validate-pack.py <sda-rules.json>")
        return 2
    try:
        data = json.load(io.open(sys.argv[1], encoding="utf-8-sig"))
    except (OSError, ValueError) as ex:
        print("NOT VALID: the file is not readable JSON: %s" % ex)
        return 1
    checker = Checker()
    checker.pack(data)
    for w in checker.warnings:
        print("WARNING: " + w)
    if checker.problems:
        print("NOT VALID: %d problem(s)" % len(checker.problems))
        for p in checker.problems:
            print("  " + p)
        return 1
    rules = data["rules"]
    print("VALID: pack %s, %d rules (%s)" % (data["pack"]["version"], len(rules), ", ".join(r["id"] for r in rules)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
