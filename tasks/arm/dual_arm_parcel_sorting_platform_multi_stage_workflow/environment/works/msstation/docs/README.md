# docs: the site's documents for the engineer

`manual.md` (shipped as `given/site/manual.md`) and `api.md` (`given/site/api.md`) are written by the generator from
the package's constants and public files; they are never edited by hand.

| file | what it is |
|---|---|
| `gen_site_docs.py` | the generator of both documents (`manual()`, `api()`, `write(out_dir, table)`); the manual's text |
| `gen_api.py` | the text of `api.md` |
| `_bind.py` | the bindings: `Doc.n(binding)` prints a number read from where the code reads it and records the use; `resolve(binding)` gives the value now; `source_line(binding)` the file and line it is read from |
| `client_init.py` | the client library's `__init__.py` as the grader's copy has it (`given/lib/msstation_client/__init__.py`) |
| `tools_init.py` | the `__init__.py` of the install check's copy for the design checker (`given/tools/msstation/__init__.py`) |
| `manual.md`, `api.md` | the generated documents |

Bindings: `cfg:<a.b>` (the configuration the cell, the site and the grader load: `config.load_config` of
`station_config.json`), `site:<a.b>` (`site_public.json`), `py:<module>:<NAME.key>` (a module constant),
`src:<module>:<regex>` (a literal of the code where the code has no name for it), `calc:<name>(<arg>)` (a figure
derived from other bindings). A binding that does not resolve to a finite number stops the generation.

Write the documents again after any change of a constant they print:

```
PYTHONPATH=<folder holding msstation, msplant and msworks>:<that folder>/msplant \
    python -B -m msstation.docs.gen_site_docs [--out DIR] [--table FILE]
```

`--table` also writes every printed number with its binding and its source line. The package's test
`tests/test_docs_binding.py` regenerates both files and compares them with the files here, reads every number back
from its binding, checks the published-text words, the public calls, the station's kept-back places, the reply
fields of the site (on a toy robot) and the examples of `api.md`, and `AGENT_FILES.txt` (a copy of only those files
imports the client and runs the install check).
