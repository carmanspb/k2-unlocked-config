# Contributing

Follow the [shared K2 Unlocked contribution guide](https://github.com/carmanspb/k2-unlocked/blob/develop/CONTRIBUTING.md) and the local [agent instructions](AGENTS.md).

Target `develop` for configuration changes. The owner promotes `develop` to `main` through a merge-commit PR. Do not push directly to, force-push, or delete protected branches.

Use the [Config payload validation guide](docs/development/config-ci.md) to validate printer defaults, then report any hardware qualification still required. Keep machine-specific calibration and identity outside the tracked profiles.

See the [Cartographer model profiles and local configuration guide](docs/cartographer.md) for model-specific scanner settings.
