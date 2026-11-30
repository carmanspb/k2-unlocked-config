# K2 Unlocked Config agent instructions

Follow the [main K2 Unlocked AGENTS.md](https://github.com/carmanspb/k2-unlocked/blob/main/AGENTS.md). Prefer the sibling checkout at `../k2-unlocked/AGENTS.md` after verifying its remote identifies `carmanspb/k2-unlocked`. Use GitHub if the local file is unavailable. Report when neither is accessible.

## Config-specific rules

- Keep reusable printer profiles and G-code macros here. Implement Python drivers in `k2-unlocked-klipper`. Preserve relative includes and check the profile and macro contracts against the matching Klipper revision.
- Keep printer identity, calibration, `SAVE_CONFIG` blocks, and runtime state in machine-local configuration. See the [local configuration guide](README.md#layout-and-local-configuration).
- Target `main` for standalone PRs and the dependency branch for stacked PRs.
- For profile or macro changes, follow the [validation setup](README.md#validation). Run `python scripts/validate_profiles.py --klipper ../k2-unlocked-klipper` and `python -m unittest discover -s tests`. Report software results separately from printer qualification. Get task-specific authorization before live printer checks.
