# AdForge

Ad copy generation and evaluation on real Amazon product listings: SQL-built product briefs, open LLMs on rented GPUs, rule checks, a pairwise LLM judge, and blind human ratings, ending in versioned train and eval datasets.

## Quickstart

```bash
make setup
make check   # ruff, sqlfluff, pytest
make demo    # whole pipeline on a synthetic fixture with a mock generator
```

`make demo` needs no GPU, network, or API keys, and writes only under `build/demo/`.
