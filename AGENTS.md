# K2 Unlocked Config agent instructions

This repository is part of K2 Unlocked. Follow the [main AGENTS.md](https://github.com/carmanspb/k2-unlocked/blob/main/AGENTS.md). Prefer `../k2-unlocked/AGENTS.md` after verifying the sibling's Git remote identifies `carmanspb/k2-unlocked`. Use GitHub if the local file is unavailable. Report when neither source is accessible.

## Config-specific rules

- Keep reusable printer profiles and G-code macros here. Implement Python drivers in `k2-unlocked-klipper`. Preserve relative includes and check macro and configuration contracts against the matching Klipper revision.
- Keep printer identity, measured calibration, `SAVE_CONFIG` blocks, and runtime state in local files outside tracked profiles. Follow the [local configuration guide](README.md#layout-and-local-configuration) for machine-specific overrides.
- Verify `origin` identifies `carmanspb/k2-unlocked-config`. Target `main` for standalone PRs and the dependency branch for stacked PRs.
- For profile or macro changes, use the [validation setup](README.md#validation) from the repository root:

  ```sh
  python tools/validate_profiles.py --klipper ../k2-unlocked-klipper
  python -m unittest discover -s tools/tests
  ```

  The validator checks includes, configuration contracts, and macro rendering. Treat connected-MCU startup and printer behavior as separate checks. Get task-specific authorization before running live printer checks.
