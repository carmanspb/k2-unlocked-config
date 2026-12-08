# K2 Unlocked Config agent instructions

This repository is part of K2 Unlocked. Follow the [main AGENTS.md](https://github.com/carmanspb/k2-unlocked/blob/main/AGENTS.md). Prefer `../k2-unlocked/AGENTS.md` after verifying the sibling's Git remote identifies `carmanspb/k2-unlocked`. Use GitHub if the local file is unavailable. Report when neither source is accessible.

## Config-specific rules

- Keep reusable printer profiles and G-code macros here. Implement Python drivers in `k2-unlocked-klipper`. Preserve relative includes and check macro and configuration contracts against the matching Klipper revision.
- Keep printer identity, measured calibration, `SAVE_CONFIG` blocks, and runtime state in local files outside tracked profiles. Follow the [local configuration guide](docs/cartographer.md#layout-and-local-configuration) for machine-specific overrides.
- Verify `origin` identifies `carmanspb/k2-unlocked-config`. Target `develop` for standalone PRs and the dependency branch for stacked PRs.
- Check profile and macro compatibility against the matching Klipper checkout. Report software checks separately from printer qualification. Get task-specific authorization before live printer checks.

- Package only printer configuration and its license; service definitions and application binaries belong to their owning components. Follow the [shared release pipeline](https://github.com/carmanspb/k2-unlocked/blob/develop/docs/development/package-releases.md).
