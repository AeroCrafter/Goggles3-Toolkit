# Practice: your first pull request

Never sent a pull request? Start here. This is a real, tiny pull request that the maintainer merges, so you learn the whole path (fork, branch, change, check, pull request, review) on something that cannot break anything. Then take a real task of your level.

## The task

Add one file, `docs/first-prs/<your-github-login>.md`, with three short lines:

```markdown
# <your-github-login>
- I fly: <your goggles and the simulator or drone you use, or "not yet">
- I'd like to help with: <translations / tests / docs / research / Mac / Linux / code>
```

Nothing else changes. One file per person, so many people can do it at the same time without conflicts. No personal data beyond your GitHub login.

## Three ways to do it

1. **With an AI coding agent** (Claude Code, Cursor, Copilot, Gemini CLI, Codex…): paste the first-PR prompt from the [Start here guide](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55) and say "the practice task in docs/first-prs/README.md". The agent explains every step and asks before anything is published.
2. **In the browser, nothing to install:** open the repo in [GitHub Codespaces](https://codespaces.new/AndriiShramko/shramko-goggles-link), create the file, then in the terminal run `git switch -c first-pr`, `git add docs/first-prs`, `git commit -s -m "docs: first PR by <login>"`, `gh pr create --fill`. Codespaces comes with a free monthly allowance on personal GitHub accounts.
3. **Only the GitHub website:** open this folder on GitHub → **Add file → Create new file** → name it `<your-login>.md` → paste → **Commit changes** (GitHub makes the fork for you and asks you to open the pull request).

## Done when

- one pull request that adds only your file, with "Practice" in the title;
- the checks on the pull request are green (the maintainer helps if not).

## Next

Pick a real task of your level from [Start here](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55): a translation, a test, a research answer or a small code change. The maintainer suggests one in your practice pull request.
