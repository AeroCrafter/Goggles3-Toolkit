## What this changes

Fixes / part of #

## How you checked it

- [ ] Tests run: `python -X utf8 -m pytest tests` (or which ones)
- [ ] Live on goggles: model, firmware, OS, GPU, what you saw in the goggles (or "not run on goggles")

## Agent

Which AI agent and model helped (or "none"):

## Checklist

- [ ] I read the whole diff and can explain every line
- [ ] Nothing writes to `/system` on the goggles; anything left on the goggles is removed by `--uninstall`
- [ ] No secrets, serial numbers, firmware files or binaries from other projects
- [ ] Commits signed off (`git commit -s`, DCO), license AGPL-3.0-or-later
- [ ] No changes to `CLAUDE.md`, `AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.github/` (those go in a separate PR)

Where did you find this project? (optional):
