Closes #

## What this changes

<!-- A few lines: what, and why. -->

## Checklist

- [ ] One change, linked to an issue
- [ ] Code two tools need is in astrocore
- [ ] Results unchanged where they should be (compared before and after), or the changelog fragment says `**Results change:**`
- [ ] Tests added or updated; `python run_all_tests.py --quick` (in `_tools`) and `ruff check .` pass
- [ ] A changelog fragment (`_tools/<tool>/changes/<issue>.<level>.md`) for each tool whose code changed, `major` with `**Breaking change:**` if anything people or scripts rely on breaks; versions and `CHANGELOG.md` left alone
- [ ] README and ROADMAP.md updated if behaviour or plans changed (finished items taken out of ROADMAP.md)
- [ ] Docs changed? Claims of science or number cited by key (`[@key]`, from `_tools/docs/references/`), and `python dev/refs.py` run (in `_tools`)
- [ ] No photos, logs, personal paths, coordinates or site files in the diff
