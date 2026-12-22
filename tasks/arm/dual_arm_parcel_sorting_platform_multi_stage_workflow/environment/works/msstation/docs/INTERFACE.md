# docs: interface

For the task's assembler: how the site's documents are made and checked.

```python
from msstation.docs import gen_site_docs
paths = gen_site_docs.write(out_dir=None, table=None)   # writes manual.md and api.md (default: this folder)
text, uses = gen_site_docs.manual()                       # the text and the record of every printed number
text, uses = gen_site_docs.api()
from msstation.docs import _bind
_bind.resolve("cfg:budgets.silence_s")                    # a binding's value now
_bind.source_line("cfg:budgets.silence_s")                # where it is read
```

A use is `{"binding", "value", "scale", "fmt", "text", "tag"}`: `text` is the number as printed, `value * scale` the
figure it prints; `tag` is `"text"` for a number inside a text the code holds (a `site_public.json` string), checked
against that text.

The engineer's files of this package are listed in `../AGENT_FILES.txt`: one line per file, `<source> <destination>`,
the source relative to the package folder, the destination relative to the engineer's `given/` folder; lines that
start with `#` are comments. The documents must be generated (and the package's test green) before the files are
copied.
