# K2 Unlocked configuration

Printer profiles and reusable G-code for
[K2 Unlocked](https://github.com/carmanspb/k2-unlocked).
Python hardware drivers live in
[k2-unlocked-klipper](https://github.com/carmanspb/k2-unlocked-klipper).

The K2, K2 Pro and K2 Plus profiles are for the board revisions below.
Validate each on hardware before printing. They require the K2 motor, probe,
thermal, CFS and accelerometer drivers in the Klipper fork.

## Layout and local configuration

The Klipper source lives in `config/klipper/`. The model files are grouped
under `models/`. Shared PRTouch, CFS, print macros, optional hardware and the
printer override template sit alongside them. `config/` also holds the web
UI, Moonraker, nginx and touchscreen configs. OpenRC definitions are in
`init.d/`.

```sh
python tools/build_klipper_config.py --model k2-plus --probe prtouch \
  --output /tmp/k2-plus-config
```

The builder requires a new output directory. It writes the selected model
into `printer.cfg`, which includes `prtouch.cfg`, `cfs.cfg`, `macros.cfg`
and `printer-overrides.cfg` in that order. The bundle also contains
`dxc2.cfg`, `micro-swiss-flowtech.cfg` and `cartographer.cfg`. The builder
enables the selected options at the top of `printer-overrides.cfg`.

Pass `--overrides /path/to/local.cfg` to add local machine settings below the
hardware includes. Use a self-contained local input for UART paths, storage or
calibration overrides. On an existing install, stage the new bundle separately
and preserve its local settings, enabled hardware and the `SAVE_CONFIG` block
at the bottom of `printer.cfg` when applying updates.

| Model | Factory reference | Normal X / Y / Z max (mm) | Extended Y max (mm) |
| --- | --- | --- | ---: |
| K2 | F021 / CR0CN200400C10 | 262 / 262 / 270 | 296.5 |
| K2 Pro | F012 / CR0CN200400C10 | 302 / 302 / 302.5 | 331 |
| K2 Plus | F008 / CR0CN240319C13 | 352.5 / 352 / 352.5 | 380 |

Pass `--model k2`, `--model k2-pro` or `--model k2-plus` to produce the
appropriate flat bundle.

- **K2** uses K2 OpenKlipper's F021 reference and stock single-Z wiring.
  Creality publishes a 296.5 mm Y limit. This profile reserves the travel
  beyond 262 mm for the rear service zone. The bed starts with K2 OpenKlipper's
  half-power profile. Verify that profile against the installed mains variant.
- **K2 Pro** takes Jacob's motion limits and service geometry. Creality lists
  332 mm Y and 303 mm Z as physical limits. This profile uses 331 mm for the
  service zone and 302.5 mm for Z.
- **K2 Plus** takes Jacob's 352 mm normal Y, 380 mm service Y and 352.5 mm Z
  limits. Creality and K2 OpenKlipper list 400 mm Y and 360 mm Z. The shorter
  limits retain the service boundary and the fork's 2.5 mm allowance beyond
  the nominal 350 mm Z bottom switch. The published stock X/Y endstop pins
  are PB11/PB12 for this board. Jacob's Plus config lists them in reverse.

K2 and K2 Pro use a TMC2208 on their single Z motor and center-bed nozzle
homing. The current bottom-switch alignment driver in our fork is for the
dual-Z K2 Plus, which also runs Z tilt. Reference heater PID values are a
starting point for commissioning. Confirm the board revision and check each
heater, fan, endstop and service move on that hardware.

The bundles include CFS settings whether or not a box is attached.
`box_count` is the maximum discovery count. Set it to the connected count
when using multiple boxes. CFS stores runtime state in `filament_box.json`
beside `printer.cfg`. Cutter actuation position and input shaping stay in
local calibration. The filament switch pauses and calls the shared runout
macro. The macro only invokes CFS recovery with an online box and leaves
external-spool prints paused for manual replacement.

## Optional extruder and hotend

Select either hardware override independently. Omitting a flag uses the stock
component. The builder loads the selected hardware settings after the model
and keeps measured values in `printer-overrides.cfg`.

```sh
python tools/build_klipper_config.py --model k2-plus --probe prtouch \
  --extruder dxc2 --hotend micro-swiss-flowtech --output /tmp/k2-plus-upgraded
```

- **DXC2 extruder** uses a 40 mm pre-cut retract in K2 Unlocked's unload
  workflow. Measure rotation distance and qualify the cutter and CFS unload
  on the installed hardware. The vendor's stock-firmware retry option is
  specific to Creality's workflow. [Phaetus firmware instructions](https://wiki.phaetus.com/en/DXC-2/attention)
- **Micro Swiss FlowTech** selects the K2 Plus M3111 with its 350 °C rating
  and matched thermistor. Tune PID for the installed hotend and record the
  actual nozzle diameter locally. The M3115 for K2 and K2 Pro has a 300 °C
  rating and needs its own model configuration. [Micro Swiss specifications](https://store.micro-swiss.com/products/flowtech-hotend-for-creality-k2-plus)

## Existing Cartographer scan workflow

Keep PRTouch as the registered probe. Use the existing plugin, hardware serial
configuration, measured scanner offsets, mesh geometry and macro workflow from
[k2-unlocked-cartographer](https://github.com/carmanspb/k2-unlocked-cartographer).
This profile does not install or flash that plugin.

Provide the scanner's MCU and serial path, mount offsets, reachable mesh
geometry and any local travel overrides together in the local settings input.
The bundled `cartographer.cfg` contains the scan settings and macros.

```sh
python tools/build_klipper_config.py --model k2-plus --probe cartographer \
  --overrides /path/to/machine-overrides.cfg --output /tmp/k2-plus-cartographer
```

For a negative Y mount offset, verify that the coil's maximum mesh Y minus
that offset fits both the stepper's Y range and the normal Y motion envelope.
The workflow uses nozzle-contact Z before calibrating the scanner reference.
Use the scan-only workflow that targets K2 Unlocked's `[prtouch]` driver.

## G-code macro design

The shared homing helper emits one command for missing axes, including when a
caller supplies duplicate axes. CFS runout still calls a separate retract/wipe
helper because it uses the CFS driver's nozzle-cleaning command.

The shared `START_PRINT BED_TEMP=… EXTRUDER_TEMP=…` overlaps bed heating
with nozzle cooldown and homing, then waits for the bed, tilts Z where
configured, meshes and heats the nozzle for printing. Ensure the nozzle is
clean for contact probing. The slicer supplies tool selection and any purge
or prime moves. `END_PRINT` turns off heaters and the part fan and clears the
mesh. Pause, resume and cancel use native Klipper commands. This baseline
workflow still needs hardware qualification before printing.

## Validation

Run the repository checker with the matching Klipper checkout and environment:

```sh
python tools/validate_profiles.py --klipper ../k2-unlocked-klipper
python -m unittest discover -s tools/tests
```

It parses all three assembled base profiles using Klipper's own parser, checks required
cross-component contracts and compiles/renders macro templates. It does not open
MCUs, validate firmware dictionaries, heat or move a printer.

To exercise module loading, pin claims, kinematics and unused-option checks,
pass `--host-config /path/to/staged/printer.cfg` using Klipper's Python
environment. Use an isolated bundle with temporary G-code and CFS state paths.
Cartographer also requires its plugin installed in the Klipper checkout and
environment under test. The host check stops before MCU identification.
Follow
[hardware qualification](https://github.com/carmanspb/k2-unlocked-klipper/blob/feat/k2-integration-verification/docs/K2-adaptation/hardware-qualification.md)
before accepting hardware behavior.

## Sources

- [Jacob's Kalico K2 Plus config](https://github.com/Jacob10383/kalico/tree/main/config/k2)
  and [K2 Pro config](https://github.com/Jacob10383/kalico/tree/main/config/k2-pro).
  Reviewed printer config blobs `ea6f082` and `fef3efa`.
- [K2 OpenKlipper K2 config](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2.cfg)
  and [K2 Plus config](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2_k2plus.cfg).
- [Creality's published K2 Series Klipper configs](https://github.com/CrealityOfficial/K2_Series_Klipper/tree/bc0a52078ace1e4d82995e396b38457b9f441024/config).
