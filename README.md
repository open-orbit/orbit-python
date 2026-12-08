<p align="center"><img src="https://raw.githubusercontent.com/open-orbit/orbit/main/docs/brand/orbit-logo.png" width="360" alt="Open ORBIT logo"></p>

# ORBIT Python SDK

Read, validate and inspect Staging Exchange `0.1.0` and composed-twin
`0.2.0-draft.1` snapshots using Python 3.10 or newer. Validation resolves only
bundled schema resources and local record references.

```sh
python -m pip install .
orbit-sdk validate fixtures/composed-twin/staging-site.json
orbit-sdk inspect fixtures/staging-exchange/staging-area.json
python -m unittest discover -s tests -v
```

```python
from pathlib import Path
from orbit_sdk import Document

twin = Document(Path("fixtures/composed-twin/staging-site.json").read_bytes())
print(twin.inspect()["precedence"])
```

Use `resolve(collection, id)` with source, entity, relationship, or staging
collections. Returned records are copies. `OrbitValidationError.diagnostics`
contains machine-readable failures. Pass `-` to the CLI to read UTF-8 JSON from
standard input. See [sdk.json](sdk.json) for exact contract and artifact pins.
