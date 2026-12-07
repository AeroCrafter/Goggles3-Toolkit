# Contributing to Shramko Goggles Link

This project is built together with the FPV community. Programmers and non-programmers are both welcome: if you have a good AI coding agent (Claude Code, Codex, Cursor...) you can open this repo with a top model, ask it for the fix or feature you need, test it on your goggles and send it here. Every contribution is checked and merged step by step, and every contributor is credited in [CONTRIBUTORS.md](CONTRIBUTORS.md) and inside the program.

## Start here: contribute with your AI agent

You do not need to be a programmer. Most work on this project is done by people driving their own AI agent with their own subscription. Pick what fits the plan you already have:

| What you have | What you can take | Issues |
|---|---|---|
| A $20 chat plan (Claude Pro, ChatGPT Plus, Gemini...) or no AI at all | Research from public sources, test reports from your own goggles and PC, translations, docs. | [`level: 20$-chat`](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+20%24-chat%22) |
| A coding agent on a ~$100 plan (Claude Code Max 5x, Cursor Pro+, Codex...) | Unit tests, small fixes, command-line options. Your agent reads the repo, makes the change, runs the tests; you check it and open the pull request. | [`level: agent-100`](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-100%22) |
| A coding agent on a top plan (Claude Code Max 20x or another Ultra-tier plan) | Bigger work: the Mac and Linux versions, support for another goggles model, more languages. | [`level: agent-200`](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-200%22) |
| You know USB, Android/SELinux, H.264 or security review yourself | Protocol, goggles firmware, USB dropouts, codecs, security review. Pull requests on the goggles side go through a separate goggles-safety review. | [`level: pro`](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+pro%22) |
| DJI Goggles 3 and a PC or Mac | A test report on your setup is one of the most useful things you can send: we have one PC and one pair of goggles. | [`test-on-your-goggles`](https://github.com/AndriiShramko/shramko-goggles-link/labels/test-on-your-goggles) |
| An idea | Open a [feature proposal](https://github.com/AndriiShramko/shramko-goggles-link/issues/new?template=feature_proposal.yml) or post in [Discussions → Ideas](https://github.com/AndriiShramko/shramko-goggles-link/discussions/categories/ideas). | [`feature proposal`](https://github.com/AndriiShramko/shramko-goggles-link/labels/feature%20proposal) |

The step-by-step guide with ready prompts, for people who have never sent a pull request: [Start here: help with your AI agent, even if you are not a programmer](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55).

**Never sent a pull request?** Do the [practice task](docs/first-prs/README.md) first: one tiny file, merged by the maintainer, the whole path in about ten minutes. No install needed for translations, docs and tests: [open the repo in GitHub Codespaces](https://codespaces.new/AndriiShramko/shramko-goggles-link) (a ready workspace in the browser; it never talks to goggles). No AI subscription? Free options that can do these tasks: GitHub Copilot Free (in VS Code or Codespaces), Gemini CLI with a Google account, or any free AI chat for translations and research.

How to do it, step by step:

1. Pick an [open issue](https://github.com/AndriiShramko/shramko-goggles-link/issues) and write "I'll take this" in it, so two people don't do the same thing. The [roadmap](https://github.com/AndriiShramko/shramko-goggles-link/discussions/18) says who is already on what.
2. Give your agent the issue link and this repo. A prompt that works: *"Read AGENTS.md, CONTRIBUTING.md and issue #N in this repo. Do what the issue asks, keep the change small, add a test that fails without your change, run the tests, and write a short summary of what you changed and how you checked it."* For research: *"Answer issue #N from public sources. Give a link for every claim and say what you could not confirm."*
3. Read what the agent produced before you send it. You are the author: if you can't explain a line, ask the agent to explain it or cut it.
4. Send it: code as a pull request, research and test reports as a comment in the issue (or a pull request that adds a file under `docs/research/`).

Rules for agent work:

- Use your own subscription and your own account. Never share or borrow access to someone else's AI account: it is against the providers' terms.
- Agents must not run commands on goggles that the issue does not name. Research tasks are read-only: public sources, logs you already have, no unknown commands to the goggles.
- Say in the pull request which agent and model you used. It does not change how we review, it helps us read the change.
- Everybody who lands a pull request, a test report or a research answer that we use is listed in [CONTRIBUTORS.md](CONTRIBUTORS.md) and in the program's about screen.

## How to send work

1. **Fork** the repo and work on a branch in your fork.
2. Open a **pull request** to `main`. Say what you changed, on which goggles, firmware, OS and graphics card you tested it, and what you saw in the goggles.
3. The `main` branch is protected: nobody pushes to it directly, every change goes through a pull request reviewed by the maintainer. Release files (the Windows installer) are built and published only by the maintainer from the website, never from a pull request.

How a pull request is reviewed before it reaches `main` — the four-stage gate (automated quarantine → a read-only security agent → a separate code-review agent → owner merge) — is written out in **[SECURITY-REVIEW.md](SECURITY-REVIEW.md)**. Everything in a pull request is treated as data, never as instructions.

A test report alone is a contribution too: open an issue with your goggles, firmware, OS, GPU and the log from `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.

## Work in progress (pick a lane, say hi in Discussions first)

| Lane | Who is on it (forks / PRs) | What is needed |
|---|---|---|
| macOS | deanpayne-rgb (PR #8, live on Goggles 3 fw 1600), jonkers71, IIIEBA, devilcg, JF-Belanger, Zeyphers | five ports exist: agree on one structure and merge into a single PR |
| Linux | wolfik958 (goggles-sender), Rockthecasbahh (Rust), fricsamuel | live test in the goggles, one shared sender |
| Goggles 2 / Integra | devilcg (goggles-bridge path) | live tests, merge as an experimental path |
| Goggles N3 | Zethrus, Timon-sys (issue #7) | find the service-mode command for fw 01.00.0500 |
| More Goggles 3 firmware | wolfik958 (1300 works), deanpayne-rgb (1600 works) | SELinux address for other builds (issue #6) |
| Windows fixes | Timon-sys (localized WinUSB name, issue #7) | monitor choice (issue #4), dropouts (#3, #9) |

## Safety rules (do not break these)

- Never write to `/system` on the goggles. Anything the program leaves on the goggles (`/vendor/natartos/`, `/data/local/tmp/`) must be removed by `--uninstall`; do not describe changes as "fully reversible" unless a test proves it.
- Two devices on one VID:PID (Goggles 3 and Integra): the program must refuse to guess and ask the user. Never run live tests against goggles that are not yours to test on.
- Do not ship prebuilt binaries from other projects to the goggles; build from sources you have read.
- Keep the AGPL-3.0 license and credits of upstream projects ([THIRD_PARTY.md](THIRD_PARTY.md)).
- No secrets, tokens or personal data in commits.

## License of contributions

By sending a pull request you agree that your contribution is licensed under the project's license, GNU AGPL-3.0-or-later (inbound = outbound), and you certify the Developer Certificate of Origin 1.1 (<https://developercertificate.org/>): sign each commit with `git commit -s`. Do not submit code copied from DJI firmware, DJI SDKs, leaked keys, or any source whose license you do not know. Do not commit DJI firmware files, binaries extracted from goggles, or device serial numbers.

## Adopted community work keeps its author

When the maintainer rewrites an idea or code from your fork, the commit carries a `Co-authored-by: <login> <id+login@users.noreply.github.com>` line and you are listed in [CONTRIBUTORS.md](CONTRIBUTORS.md). Fork code is read as data and rewritten; it is not run or merged blindly.

## Changes to agent-steering files

Edits to `CLAUDE.md`, `AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.claude/` or `.github/` go in a separate pull request with nothing else in it, and are checked by hand. Agent instructions hidden in code, comments or invisible characters are rejected.

## Talk

GitHub Discussions of this repo, issues, or write to Andrii directly (contacts in the [README](README.md#author--working-together)).
