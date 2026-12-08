"""Check record relations for the 0.2.0-draft.1 exchange."""

import math
from datetime import datetime
from graphlib import CycleError, TopologicalSorter


CONTAINS = "urn:open-orbit:relationship:contains"

# Each kind belongs to exactly one module. References without a target kind are
# declared separately where an evidence source is also a valid target.
RECORDS = {
    "asset": ("CORE", {}),
    "representation": ("GEOMETRY", {"target": {"asset"}}),
    "frame": ("SPATIAL", {}),
    "position": ("SPATIAL", {"target": {"asset"}, "frame": {"frame"}}),
    "workspace": ("SPATIAL", {"frame": {"frame"}}),
    "schedule": ("SCHEDULING", {}),
    "calendar": ("SCHEDULING", {"schedule": {"schedule"}}),
    "activity": ("SCHEDULING", {"schedule": {"schedule"}}),
    "precedence": ("SCHEDULING", {"predecessor": {"activity"}, "successor": {"activity"}, "calendar": {"calendar"}}),
    "work-package": ("EXECUTION", {"workspace": {"workspace"}, "activities": {"activity"}}),
    "constraint": ("EXECUTION", {"target": {"work-package", "workspace", "activity"}}),
    "proposal": ("EXECUTION", {"target": {"work-package", "activity"}}),
    "decision": ("EXECUTION", {"proposal": {"proposal"}}),
    "authorization": ("EXECUTION", {"decision": {"decision"}}),
    "state-assertion": ("STATE", {"supersedes": {"state-assertion"}}),
    "resource": ("RESOURCES", {}),
    "resource-assignment": ("RESOURCES", {"resource": {"resource"}, "target": {"activity", "work-package"}}),
    "availability": ("RESOURCES", {"resource": {"resource"}}),
    "observation": ("OBSERVATIONS", {"target": {"asset", "activity", "work-package"}, "supersedes": {"observation"}}),
    "scenario": ("SIMULATION", {}),
    "simulation-result": ("SIMULATION", {"scenario": {"scenario"}}),
}


def instant(value):
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00" if value.endswith("Z") else value)


def nonfinite_values(value, location=""):
    pending = [(value, location)]
    while pending:
        current, path = pending.pop()
        if isinstance(current, dict):
            for key, item in current.items():
                token = key.replace("~", "~0").replace("/", "~1")
                pending.append((item, f"{path}/{token}"))
        elif isinstance(current, list):
            pending.extend((item, f"{path}/{index}") for index, item in enumerate(current))
        elif isinstance(current, float) and not math.isfinite(current):
            yield path


def check_composed_twin(document, report):
    sources = {}
    entities = {}
    seen_ids = {document["twinId"]}
    for collection, index_by_id in (("sources", sources), ("entities", entities), ("relationships", None)):
        for index, record in enumerate(document[collection]):
            ident = record["id"]
            if ident in seen_ids:
                report(f"/{collection}/{index}/id", "id.duplicate", f"Duplicate record ID: {ident}")
            seen_ids.add(ident)
            if index_by_id is not None:
                index_by_id.setdefault(ident, record)

    if document.get("previousRevision") == document["revision"]:
        report("/previousRevision", "revision.self", "Previous revision must differ from the current revision.")

    source_revisions = set()
    for index, source in enumerate(document["sources"]):
        scope = (source["system"], source["revision"])
        if scope in source_revisions:
            report(f"/sources/{index}", "identity.duplicate-scope", "Source system and revision must be unique.")
        source_revisions.add(scope)

    derived = TopologicalSorter()
    containment = TopologicalSorter()
    precedence = TopologicalSorter()
    scoped = set()
    for collection in ("entities", "relationships"):
        for index, record in enumerate(document[collection]):
            location = f"/{collection}/{index}/provenance"
            provenance = record["provenance"]
            source = provenance["source"]
            if source not in sources:
                report(f"{location}/source", "reference.unresolved", "Unknown provenance source.")
            identity = (source, provenance["nativeId"])
            if identity in scoped:
                report(f"{location}/nativeId", "identity.duplicate-native", "Source-scoped native ID must be unique.")
            scoped.add(identity)
            for item, parent in enumerate(provenance.get("derivedFrom", [])):
                if parent not in entities and parent not in sources:
                    report(f"{location}/derivedFrom/{item}", "reference.unresolved", "Unknown derivation input.")
                elif parent in entities:
                    derived.add(record["id"], parent)
            for field in ("evidence", "inputs"):
                for parent in record.get(field, []):
                    if parent in entities:
                        derived.add(record["id"], parent)

    relation_keys = set()
    for index, edge in enumerate(document["relationships"]):
        location = f"/relationships/{index}"
        left, right = edge["source"], edge["target"]
        key = (edge["type"], left, right)
        if key in relation_keys:
            report(location, "relationship.duplicate", "Directed relationship already exists.")
        relation_keys.add(key)
        for name, ident in (("source", left), ("target", right)):
            if ident not in entities:
                report(f"{location}/{name}", "reference.unresolved", "Unknown relationship endpoint.")
        if edge["type"] == CONTAINS and left in entities and right in entities:
            containment.add(right, left)

    precedence_keys = set()
    for index, record in enumerate(document["entities"]):
        location = f"/entities/{index}"
        kind = record["kind"]
        module, fields = RECORDS[kind]
        if f"ORBIT-MOD-{module}" not in document["modules"]:
            report(f"{location}/kind", "module.undeclared", f"The {module} module is required by {kind}.")
        check_references(record, fields, entities, sources, location, report)
        check_local_rules(record, entities, location, report)
        if kind == "precedence":
            check_precedence(record, entities, precedence_keys, precedence, location, report)

    for graph, location, label in ((derived, "/entities", "Derivation"), (containment, "/relationships", "Containment"),
                                   (precedence, "/entities", "Precedence")):
        try:
            graph.prepare()
        except CycleError:
            report(location, "dependency.cycle", f"{label} contains a cycle.")

    namespaces = set()
    for index, extension in enumerate(document.get("extensions", [])):
        location = f"/extensions/{index}"
        namespace = extension["namespace"]
        if namespace in namespaces:
            report(f"{location}/namespace", "extension.duplicate", "Duplicate extension namespace.")
        namespaces.add(namespace)
        if extension["required"]:
            report(f"{location}/required", "extension.unsupported", "This checker has no required extension handlers.")

    for location in nonfinite_values(document):
        report(location, "number.nonfinite", "Numeric values must be finite.")


def check_references(record, fields, entities, sources, location, report):
    for field, kinds in fields.items():
        value = record.get(field)
        values = value if isinstance(value, list) else ([] if value is None else [value])
        for index, ident in enumerate(values):
            destination = f"{location}/{field}" + (f"/{index}" if isinstance(value, list) else "")
            target = entities.get(ident)
            if target is None:
                report(destination, "reference.unresolved", "Unknown record reference.")
            elif target["kind"] not in kinds:
                report(destination, "reference.kind", f"Expected record kind: {', '.join(sorted(kinds))}.")

    if record["kind"] == "state-assertion" and record["subject"] not in entities:
        report(f"{location}/subject", "reference.unresolved", "Unknown assertion subject.")
    for field in ("evidence", "inputs"):
        for index, ident in enumerate(record.get(field, [])):
            if ident not in entities and ident not in sources:
                report(f"{location}/{field}/{index}", "reference.unresolved", "Unknown evidence or input.")


def check_local_rules(record, entities, location, report):
    kind = record["kind"]
    for field in ("window", "proposedWindow"):
        window = record.get(field)
        if window is not None and instant(window["start"]) >= instant(window["end"]):
            report(f"{location}/{field}", "time.window", "Window start must precede its exclusive end.")
    if kind == "workspace":
        if any(lower >= upper for lower, upper in zip(record["lowerEastNorthMetres"], record["upperEastNorthMetres"], strict=True)):
            report(f"{location}/upperEastNorthMetres", "spatial.extent", "Each upper coordinate must exceed its lower coordinate.")
    if kind == "observation" and instant(record["recordedAt"]) < instant(record["phenomenonTime"]):
        report(f"{location}/recordedAt", "time.observation", "An observation cannot be recorded before its phenomenon time.")
    previous = entities.get(record.get("supersedes"))
    if previous is not None and previous["kind"] == kind:
        keys = ("target", "property") if kind == "observation" else ("subject", "property", "assertionKind")
        if any(record[key] != previous[key] for key in keys) or instant(record["recordedAt"]) <= instant(previous["recordedAt"]):
            report(f"{location}/supersedes", "revision.correction", "Correction must keep its scope and be recorded later.")
    if kind == "decision":
        proposal = entities.get(record["proposal"])
        if proposal and proposal["kind"] == "proposal" and instant(record["decidedAt"]) < instant(proposal["createdAt"]):
            report(f"{location}/decidedAt", "time.decision", "Decision predates its proposal.")
    if kind == "authorization" and record["permission"] == "allow":
        decision = entities.get(record["decision"])
        if decision and decision["kind"] == "decision" and decision["outcome"] != "approved":
            report(f"{location}/permission", "authorization.decision", "An allow record requires an approved decision.")


def check_precedence(record, entities, seen, graph, location, report):
    before, after = record["predecessor"], record["successor"]
    key = (before, after, record["relation"])
    if key in seen:
        report(location, "relationship.duplicate", "This precedence relation already exists.")
    seen.add(key)
    if any(entities.get(ident, {}).get("kind") != "activity" for ident in (before, after)):
        return
    schedule = entities[before]["schedule"]
    if schedule != entities[after]["schedule"]:
        report(location, "reference.schedule-scope", "Precedence endpoints must share a schedule.")
        return
    graph.add(after, before)
    calendar = entities.get(record.get("calendar"))
    if calendar and calendar["kind"] == "calendar" and calendar["schedule"] != schedule:
        report(f"{location}/calendar", "reference.schedule-scope", "Lag calendar must belong to the same schedule.")
