# Contributing

Contributions are welcome, especially compatibility fixtures, redaction improvements, and read-only diagnostics.

## Ground rules

- Never commit real Codex rollouts, state databases, thread IDs, prompts, local paths, or credentials.
- Reproduce issues with synthetic fixtures.
- Keep audit/build/verify scripts standard-library-only.
- Keep destructive behavior behind a separate explicit gate.
- Do not add a force flag, automatic family recursion, permanent deletion, or automatic Trash purge.
- Fail closed when a storage schema or path cannot be proven safe.

## Development workflow

1. Create a focused branch.
2. Add or update a synthetic regression test.
3. Run:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q skills tests
ruff check .
ruff format --check .
```

4. Explain safety impact and validation in the pull request.

## Release changes

Changes to selection semantics, manifest fields, verification hashes, pruning gates, or backend commands require an archive-schema or verification-schema compatibility review. A changed Codex release is a review trigger, not permission to broaden mutations automatically.
