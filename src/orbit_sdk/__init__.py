"""Load ORBIT document versions and inspect their local references offline."""

import json
from collections import Counter
from copy import deepcopy
from importlib.resources import files

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from ._draft_rules import check_composed_twin
from ._staging_rules import mapping, pointer, reject_constant, validate as validate_staging


DRAFT_VERSION = "0.2.0-draft.1"
STAGING_VERSION = "0.1.0"


def _draft_validator():
    schemas = [json.loads(item.read_text(encoding="utf-8")) for item in files(__package__).joinpath("schemas").iterdir()
               if item.name.endswith(".schema.json") and not item.name.startswith("staging-")]
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas)
    resource = registry.get(f"urn:open-orbit:schema:{DRAFT_VERSION}:twin")
    return Draft202012Validator(resource.contents, registry=registry, format_checker=FormatChecker())


_DRAFT = _draft_validator()


class OrbitValidationError(ValueError):
    def __init__(self, diagnostics):
        self.diagnostics = diagnostics
        super().__init__(diagnostics[0]["message"])


def issue(code, location, message):
    return {"code": code, "pointer": location, "message": message}


def validate(text):
    """Return the validated JSON value and structured diagnostics, without external lookups."""
    try:
        source = text.decode("utf-8") if isinstance(text, bytes) else text
        document = json.loads(source, object_pairs_hook=mapping, parse_constant=reject_constant)
    except (ValueError, RecursionError) as error:
        return None, [issue("json.invalid", "", str(error))]
    if isinstance(document, dict) and document.get("profile") == "ORBIT-PROFILE-STAGING" and document.get("version") == STAGING_VERSION:
        return validate_staging(source)
    if not isinstance(document, dict) or document.get("format") != "ORBIT-COMPOSED-TWIN" or document.get("specificationVersion") != DRAFT_VERSION:
        return None, [issue("version.unsupported", "", "Expected Staging Exchange 0.1.0 or composed twin 0.2.0-draft.1.")]
    diagnostics = [issue(f"schema.{error.validator}", pointer(error.absolute_path), error.message) for error in _DRAFT.iter_errors(document)]
    if not diagnostics:
        check_composed_twin(document, lambda path, code, message: diagnostics.append(issue(code, path, message)))
    return document, sorted(diagnostics, key=lambda item: (item["pointer"], item["code"], item["message"]))


class Document:
    """A validated snapshot or staging exchange with a local record index."""

    def __init__(self, text):
        self._value, diagnostics = validate(text)
        if diagnostics:
            raise OrbitValidationError(diagnostics)
        categories = ("sources", "entities", "relationships") if "modules" in self._value else ("sources", "assets", "activities")
        self._indexes = {category: {record["id"]: record for record in self._value[category]} for category in categories}

    @property
    def value(self):
        return deepcopy(self._value)

    def resolve(self, collection, ident):
        return deepcopy(self._indexes.get(collection, {}).get(ident))

    def inspect(self):
        twin = self._value
        if "modules" not in twin:
            return {"version":twin["version"], "profile":twin["profile"],
                    "sourceIds":sorted(self._indexes["sources"]), "assetIds":sorted(self._indexes["assets"]),
                    "activityIds":sorted(self._indexes["activities"]), "precedence":deepcopy(twin["precedence"])}
        rows = sorted(twin["entities"], key=lambda record: record["id"])
        return {"version":twin["specificationVersion"],"twinId":twin["twinId"],"revision":twin["revision"],
                "modules":sorted(twin["modules"]),"sourceIds":sorted(self._indexes["sources"]),
                "kindCounts":dict(Counter(row["kind"] for row in rows)),
                "positions":[{key:deepcopy(row[key]) for key in ("id","target","frame","eastNorthMetres")} for row in rows if row["kind"] == "position"],
                "precedence":[{key:row[key] for key in ("id","predecessor","successor","relation","lagMinutes","lagBasis")} for row in rows if row["kind"] == "precedence"],
                "observations":[{key:row[key] for key in ("id","target","phenomenonTime","recordedAt","result")} for row in rows if row["kind"] == "observation"]}
