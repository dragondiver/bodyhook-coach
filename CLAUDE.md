# Bodyhook Coach

Open-source coach for data from the Bodyhook iPhone app. The app is in the private repository `dragondiver/bodyhook`. The decisions and their reasons are in [heim-agent#152](https://github.com/dragondiver/heim-agent/issues/152) (German).

## Rules

- This repository is public. It must not contain personal data: no health values, no training equipment, no tokens, no host names. Test data is synthetic. Personal settings are in a local file that git ignores.
- Code calculates, the AI model judges. Scores are pure functions with tests. A model never calculates a score.
- The coach knows the app only through the documented data format.
- Each step of a score calculation and each health claim needs a peer-reviewed source with a DOI or a PMID. This holds for code comments, documentation and texts that a user sees. The source is in `docs/scores/`. A step without a source has the mark "Convention". The reference list says if the project read the full text or only the abstract.
- Pull requests that close an issue use `Closes #N`.

## Language

- Everything public is in English or in English and German. Documentation has an English main file (`NAME.md`) and a German file next to it (`NAME.de.md`). Change both in the same pull request.
- Identifiers, endpoints, MCP tools, tables, code comments, issues, commits and pull requests are in English.
- Each text that a user sees is in a language file, not in the code. Each entry has a comment that gives its meaning, the place where it appears and its placeholders, so that a machine can translate it.
- Technical documentation uses short, active sentences and one name for each thing.
- User texts of the coach are in gettext catalogs (Babel). MCP descriptions and prompt files are model input: they stay in English and are not translated.
