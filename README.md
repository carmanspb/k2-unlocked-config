# K2 Unlocked configuration

Printer profiles and reusable G-code for
[K2 Unlocked](https://github.com/carmanspb/k2-unlocked).
Python hardware drivers live in
[k2-unlocked-klipper](https://github.com/carmanspb/k2-unlocked-klipper).

The K2 Plus profile is a software-reviewed reference, not a hardware-qualified
installation. It requires the motor, homing, Z alignment, PRTouch, thermal, CFS,
accelerometer and integration compatibility PRs in the Klipper fork.

## Layout and local configuration

Keep `profiles/` and `macros/` together so relative includes resolve. Create a
local `printer.cfg` outside this repository with:

```ini
[include k2-unlocked-config/profiles/k2-plus/printer.cfg]
[include machine-local.cfg]
```

Use a local include for UART paths, virtual-SD path, PID tuning, rotation-distance
calibration, nozzle offset, cutter calibration, service coordinates, input shaping
and any measured limits. Do not copy another printer's SAVE_CONFIG block.
`SAVE_CONFIG` belongs to the local top-level configuration, not a tracked profile.

The reference discovers one CFS box. Set `[box] box_count` to the actual count.
Its runtime state path defaults beside the active top-level configuration.
`cut_pos_x` is deliberately absent: qualify and calibrate the cutter before using
filament changes that need cutting. No saved motor calibration is shipped.

The hardware layout follows Grant's K2 Plus reference, including X endstop PB11,
Y endstop PB12 and bottom switches PA15/PA8. Jacob's K2 profile swaps X/Y endstop
pins; verify these inputs on the specific board before enabling motion. Reference
heater PID values are starting values from the source profile, not measured
calibration for your machine. The normalized PTC budget requires electrical
qualification for the installed bed heater and mains variant.

## Existing Cartographer scan workflow

Keep PRTouch as the registered probe. Use the existing plugin, hardware serial
configuration, measured scanner offsets, mesh geometry and macro workflow from
[k2-unlocked-cartographer](https://github.com/carmanspb/k2-unlocked-cartographer).
This profile does not install or flash that plugin.

Copy its existing `config/macros.cfg` to the filename
`cartographer-macros.cfg` at this repository root in the deployment copy. Keep
scanner hardware and geometry in local files. Include those files and
`profiles/k2-plus/cartographer-scan.cfg` after the base profile. Local geometry
must match the actual mount; no personal mount offsets are shipped here.

Do not include that project's OpenKlipper-specific `config/common.cfg` unchanged:
it contains `[prtouch_mainline]`, a driver name from Grant's fork. The optional
scan overlay supplies its scanner settings for our `[prtouch]` driver while
including the existing macros unchanged. Those macros call `PRTOUCH_HOME_Z`,
provided by the integration compatibility PR. It establishes nozzle-contact zero
at the existing reference point before scanner reference calibration.

## Validation

Run the repository checker with the matching Klipper checkout and environment:

```sh
python scripts/validate_profiles.py --klipper ../k2-unlocked-klipper
python -m unittest discover -s tests
```

It resolves the base profile with Klipper's own include parser, checks required
cross-component contracts and compiles/renders macro templates. It does not open
MCUs, validate firmware dictionaries, heat or move a printer. Full connected-MCU
startup and hardware qualification remain unperformed. Follow
[hardware qualification](https://github.com/carmanspb/k2-unlocked-klipper/blob/feat/k2-integration-verification/docs/K2-adaptation/hardware-qualification.md)
before accepting hardware behavior.

## Sources

Profiles were adapted from
[Jacob10383/kalico at ae3c05e](https://github.com/Jacob10383/kalico/tree/ae3c05e7449bfa6343ae26e9a7fe59dafed14350/config/k2)
and [Grant's K2 Plus reference at 312bfb9](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2_k2plus.cfg),
with our upstream API adaptation and source inspection. This repository is
GPLv3; source attribution is retained here. Macros in `macros/cfs-helpers.cfg`
implement the required public helper interfaces for the CFS driver.
