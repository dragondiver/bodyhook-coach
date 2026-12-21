# Contributing

The project is in the design phase. Issues with questions and ideas are welcome.

Do not put personal health data into issues, pull requests or test files. Use invented values.

## Language

- Everything public is in English or in English and German. Documentation has an English main file (`NAME.md`) and a German file next to it (`NAME.de.md`). Change both in the same pull request.
- Identifiers, endpoints, MCP tools, tables, code comments, issues, commits and pull requests are in English.
- Each text that a user sees is in a language file, not in the code. Each entry has a comment that gives its meaning, the place where it appears and its placeholders, so that a machine can translate it.
- Technical documentation uses short, active sentences and one name for each thing.

## Sources

- Each step of a score calculation and each health claim needs a peer-reviewed source with a DOI or a PMID. This holds for code comments, documentation and texts that a user sees.
- The source is in `docs/scores/`. A step without a source has the mark "Convention".
- The reference list says if the project read the full text or only the abstract.
- A new step needs its source before it goes into the code.

## Development

```sh
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest -q
```

### Texts that a user sees

A text goes through `N_("...")` with a comment `# Translators: ...` above it. The comment gives the meaning, the place where the user sees the text, and each placeholder. English is the language of the msgid. Add the German text in `src/bodyhook_coach/locale/de/LC_MESSAGES/messages.po`.

```sh
uv run pybabel extract -F babel.cfg -k N_ -c "Translators:" --no-location --omit-header -o src/bodyhook_coach/locale/messages.pot .
uv run pybabel update -i src/bodyhook_coach/locale/messages.pot -d src/bodyhook_coach/locale
uv run pybabel compile -d src/bodyhook_coach/locale
```

`tests/test_catalogs.py` fails if a text has no comment, if the comment does not name a placeholder, or if the German translation is missing or fuzzy. Git ignores the compiled `.mo` files. The tests, the Docker build and the CI build them.

### Docker image

`docker build -t bodyhook-coach . && scripts/smoke.sh bodyhook-coach` starts the image, sends `examples/batch.json` twice, restarts the container and checks the data. CI runs the same steps.
