# Working on orbit-python

Start with [sdk.json](sdk.json) and the [README](README.md).
The canonical [ORBIT specification](https://github.com/open-orbit/orbit/tree/dce4ec5c5df409b11f987a24daaa9f5f34fa69cb) defines wire semantics.
Preserve supported version markers, source lineage and stable fixture IDs.
Run `python -m unittest discover -s tests -v` and record the tested scope in review. Only original synthetic
data belongs in the repository's fixtures. See [licenses](LICENSE.md).
