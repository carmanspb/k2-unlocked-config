# Validate the Config payload

The read-only PR workflow runs configuration contract tests when relevant files change. Documentation-only changes keep the `Validate configuration payload` check without running the tests. PR checks do not prepare release assets.

The shared packaging action archives only `printer/` and `LICENSE`, then validates
the archive and installs it into a temporary root using the pinned Package Feed
layout. This packaging action runs during release preparation; PR tests use temporary fixtures. It checks both model
profiles, relative includes, local override ordering, saved calibration markers,
protected runtime paths, and absence of application defaults, services, or executables. Regressions deliberately introduce invalid includes, calibration, overrides, and APK state.
Camera, Moonraker, Touchscreen, and Creality Bridge ship their own defaults.
No version is allocated and no release credentials are used.

To run the same checks locally, check out the Feed commit pinned in
`.github/workflows/config-ci.yml`, then run:

```sh
mkdir -p release-assets
git archive --format=tar.gz HEAD printer LICENSE > release-assets/k2-unlocked-config.tar.gz
python3 -B tools/validate_payload.py --feed /path/to/k2-unlocked-package-feed \
  --archive release-assets/k2-unlocked-config.tar.gz
K2_FEED_CHECKOUT=/path/to/k2-unlocked-package-feed \
  python3 -B -m unittest discover -s tools/tests -q
```

These software checks do not qualify model geometry, drivers, heaters, or
calibration on a printer. Follow the model qualification guidance before printing.
