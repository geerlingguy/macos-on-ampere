<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Working on this repo with Claude Code

Optional. [SETUP.md](SETUP.md) sets up everything without it. This page is for contributors who let Claude Code drive the harness, as we do from `astra-jump`, a Raspberry Pi 5 on the same network as the Astra and its BMC.

Do its steps 1 and 2 first. Then, on astra-jump (Pi OS Trixie 64-bit), add the development tools and Claude Code:

```bash
sudo apt update && sudo apt install -y tmux shellcheck gh gcc clang lld llvm clang-format && \
curl -fsSL https://claude.ai/install.sh | bash && \
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc
```

Log in to GitHub, so that it can push branches and open pull requests:

```bash
gh auth login      # choose HTTPS
gh auth setup-git
```

Accounts and keys stay on astra-jump, never in this repo. The scripts need `IPMI_PASSWORD` in the environment, so set it before starting the session. `tmux` keeps the session running when you disconnect:

```bash
cd ~/macos-on-ampere
read -rsp 'BMC password: ' IPMI_PASSWORD; export IPMI_PASSWORD
tmux new -s malum claude
```

If `tmux` was already running, its server keeps its old environment: set the password inside the new session instead.

- [AGENTS.md](../AGENTS.md) has the rules for people and agents: evidence, hardware limits, licensing. `CLAUDE.md` has the same text for Claude Code.
- `.claude/settings.json` lets it run the `harness/astra-*` scripts, `git`, `gh pr` and `shellcheck` without asking, and blocks firmware tools, raw IPMI commands, `dd` and pushes to `master`.
- `shellcheck -x harness/lib.sh harness/astra-*` must pass; CI runs it.
