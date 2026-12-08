"""Validate the installed, versioned profile without retrieving source documents."""

import json
import math
from graphlib import CycleError, TopologicalSorter
from importlib.resources import files

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA = "staging-exchange-0.1.0.schema.json"
SCHEMA_BYTES = files("orbit_sdk").joinpath("schemas", SCHEMA).read_bytes()
VALIDATOR = Draft202012Validator(json.loads(SCHEMA_BYTES), format_checker=FormatChecker())


def pointer(parts):
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def diagnostic(code, parts, message):
    return {"code": code, "pointer": pointer(parts), "message": message}


def mapping(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate member name: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Non-JSON numeric constant: {value}")


def validate(text):
    """Return (document, diagnostics) for a JSON string or UTF-8 bytes."""
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        document = json.loads(text, object_pairs_hook=mapping, parse_constant=reject_constant)
    except (ValueError, UnicodeError) as error:
        return None, [diagnostic("json.invalid", (), str(error))]
    issues = [
        diagnostic(f"schema.{error.validator}", error.absolute_path, error.message)
        for error in VALIDATOR.iter_errors(document)
    ]
    if not issues:
        issues = semantic_issues(document)
    return document, sorted(issues, key=lambda item: (item["pointer"], item["code"], item["message"]))


def semantic_issues(document):
    issues = []
    indexes = {}
    for collection in ("sources", "assets", "activities"):
        indexed = {}
        for index, record in enumerate(document[collection]):
            key = record["id"]
            if key in indexed:
                issues.append(diagnostic("id.duplicate", (collection, index, "id"), f"Duplicate ID: {key}"))
            indexed[key] = record
        indexes[collection] = indexed

    for collection, required_kind in (("assets", "model"), ("activities", "schedule")):
        scoped = set()
        for index, record in enumerate(document[collection]):
            source = indexes["sources"].get(record["source"])
            location = (collection, index, "source")
            if source is None:
                issues.append(diagnostic("reference.unresolved", location, "Unknown source ID."))
            elif source["kind"] != required_kind:
                issues.append(diagnostic("reference.source-kind", location, f"Expected a {required_kind} source."))
            identity = (record["source"], record["nativeId"])
            if identity in scoped:
                issues.append(diagnostic("id.duplicate", (collection, index, "nativeId"), "Duplicate source-scoped ID."))
            scoped.add(identity)

    for index, asset in enumerate(document["assets"]):
        for axis, coordinate in enumerate(asset["position"]["eastNorthMetres"]):
            if isinstance(coordinate, float) and not math.isfinite(coordinate):
                issues.append(diagnostic("coordinate.nonfinite", ("assets", index, "position", "eastNorthMetres", axis),
                                         "Coordinates must be finite."))

    for index, link in enumerate(document["stagingLinks"]):
        for field, collection in (("asset", "assets"), ("activity", "activities")):
            if link[field] not in indexes[collection]:
                issues.append(diagnostic("reference.unresolved", ("stagingLinks", index, field),
                                         f"Unknown {field} reference."))

    activities = indexes["activities"]
    edges = set()
    graph = TopologicalSorter()
    for index, edge in enumerate(document["precedence"]):
        before, after = edge["predecessor"], edge["successor"]
        location = ("precedence", index)
        pair = (before, after)
        if pair in edges:
            issues.append(diagnostic("id.duplicate", location, "Duplicate precedence pair."))
        edges.add(pair)
        if before not in activities or after not in activities:
            issues.append(diagnostic("reference.unresolved", location, "Unknown precedence endpoint."))
        elif activities[before]["source"] != activities[after]["source"]:
            issues.append(diagnostic("reference.schedule-scope", location, "Precedence crosses schedule sources."))
        else:
            graph.add(after, before)
    try:
        graph.prepare()
    except CycleError:
        issues.append(diagnostic("dependency.cycle", ("precedence",), "Precedence contains a cycle."))
    return issues


def inspect_exchange(document):
    """Resolve the validated staging links and precedence without altering native IDs."""
    sources = {row["id"]: row for row in document["sources"]}
    assets = {row["id"]: row for row in document["assets"]}
    activities = {row["id"]: row for row in document["activities"]}

    def identity(row):
        source = sources[row["source"]]
        return {"nativeId": row["nativeId"], "sourceId": source["id"],
                "sourceUri": source["uri"], "revision": source["revision"]}

    return {
        "profile": document["profile"], "version": document["version"],
        "links": [{"asset": identity(assets[link["asset"]]), "position": assets[link["asset"]]["position"],
                   "activity": identity(activities[link["activity"]])} for link in document["stagingLinks"]],
        "precedence": [{"predecessor": identity(activities[edge["predecessor"]]),
                        "successor": identity(activities[edge["successor"]]), "type": edge["type"],
                        "elapsedLagMinutes": edge["elapsedLagMinutes"]} for edge in document["precedence"]],
    }
