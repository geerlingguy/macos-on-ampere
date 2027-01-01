# Agent instructions

Applies to humans and agents. Malum-derived code lives in [malum/](malum/README.md).

## Workflow

- `master` is protected by convention: work on a branch, one topic per PR, merge only after the PR's acceptance check passes on hardware.
- A PR states what it changes, how it was tested (host checks vs. Astra boot), and links the serial log run name.
- Malum changes (EL2 stub, packer, xlate, kexts) are tried out in [malum/](malum/README.md). What Project Malum can use for the Astra then goes there as small MIT pull requests ([docs/UPSTREAM.md](docs/UPSTREAM.md)). Copy needed files there unmodified in their own commit, then change them, and record it in `malum/README.md`. Keep the Pi 5 path byte-identical.
- `third_party/ProjectMalum` is a read-only reference; no build uses it.
- Update [docs/SETUP.md](docs/SETUP.md) in the same PR as any setup change.
- Keep README.md short: details go in `docs/`. Open work is in [ROADMAP.md](ROADMAP.md); move finished items to [docs/MILESTONES.md](docs/MILESTONES.md).
- Record every hardware boot attempt in [docs/BRINGUP-LOG.md](docs/BRINGUP-LOG.md): date, run name, commit, result, next step.

## Evidence

- Never claim a boot result without a log in `logs/`. Quote the relevant lines in the PR.
- Never guess register addresses, MPIDRs or memory ranges: read them from ACPI (M1 inventory) or cite a source. Machine values live only in `machines/NAME.conf`, written by `harness/astra-machine`; don't compile them in.
- Unknowns go in [docs/HARDWARE.md](docs/HARDWARE.md) as open questions until measured.

## Hardware limits

- Never flash BMC, UEFI or any other firmware.
- Write only to `EFI/malum/` on the ESP and to the dedicated macOS NVMe, identified by serial number. Never write to the Linux NVMe.
- After a hung boot: `harness/astra-power cycle`. Up to 25 debugging boots per milestone, as long as each teaches something new (say what in the bring-up log); otherwise stop and report.
- Never overwrite a log; every run gets a new file.

## Network

- Internet access is fine.
- Don't scan or probe the LAN. Reach only the hosts in `harness/altra.env` (astra, astra-bmc); ask before touching anything else.
- Accounts and keys live on astra-jump, never in this repo.

## Licensing

- Follow [LICENSING.md](LICENSING.md): GPL-3.0-or-later by default, MIT for code linked into Apple's kernel or processes. SPDX line at the top of every new file.
- Clean room: facts from specs, measurements or reading other code; code written fresh. Never copy Linux (GPL-2.0-only), APSL-2.0 or unlicensed code.
- Flag any new dependency or borrowed idea in the PR, with its license.

## Code

- C for the loader and anything running before XNU; Bash for the harness; Python only where Malum already uses it.
- Prefer the simplest thing that works. Comments: one line, one fact, why not what.
- US English.
- `shellcheck -x harness/lib.sh harness/astra-*` must pass (CI runs it).

## Test loop

```bash
harness/astra-cycle NAME ARTIFACT_DIR
```

See [docs/HARNESS.md](docs/HARNESS.md#test-loop). Read the log with `grep`/`tail`; don't paste whole logs into PRs.
