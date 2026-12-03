# K2 Unlocked configuration

Printer profiles and reusable G-code for
[K2 Unlocked](https://github.com/carmanspb/k2-unlocked).
Python hardware drivers live in
[k2-unlocked-klipper](https://github.com/carmanspb/k2-unlocked-klipper).

The K2 Pro and K2 Plus profiles are for the board revisions below.
Validate each on hardware before printing. They require the K2 motor, probe,
thermal, CFS and accelerometer drivers in the Klipper fork.

## Layout and local configuration

The repository has two top-level directories for image assembly.

| Repository path | Destination |
| --- | --- |
| `printer/` | `/etc/k2-unlocked/defaults/printer/` in the assembled image |
| `services/init.d/` | `/etc/init.d/` |
| `services/nginx/` | nginx site and snippet directories under `/etc/nginx/` |
| `services/fluidd/config.json`, `services/mainsail/config.json` | The corresponding web root under `/var/www/` |

New images provision editable settings under
`/mnt/UDISK/.k2-unlocked/printer_data/config/printer/`.

| Component | Path within `printer/` |
| --- | --- |
| Klipper | `klipper/printer.cfg` and its relative includes |
| Moonraker | `moonraker/moonraker.conf` |
| Camera | `camera/camera.json` |
| Touchscreen | `touchscreen/native-screen.cfg` |
| Creality Bridge | `creality-bridge/creality-bridge.json` |

Platform installs the bundled `printer/creality-bridge/bridge.json` default
as `printer/creality-bridge/creality-bridge.json` in the live config tree.

The selected template from `printer/klipper/models/` becomes
`klipper/printer.cfg`. It includes `prtouch.cfg`, `cfs.cfg`, `macros.cfg`,
and `printer-overrides.cfg` in that order. Put local settings and optional
hardware includes in the printer's `printer-overrides.cfg`. Klipper writes
its `SAVE_CONFIG` block to the active `printer.cfg`.

Moonraker exposes the full `printer_data/config/` directory in the web editor.
The developer trial uses the same component paths.

Moonraker listens on TCP port 7125 for direct LAN and localhost access.
During initial setup, it trusts IPv4 loopback and the private IPv4 ranges.
Once a Moonraker user account exists, the default configuration requires
login. For a narrower trust boundary, set `trusted_clients` to the printer's
LAN subnet and localhost in the live `printer/moonraker/moonraker.conf`. The CORS
configuration also lets browser frontends on a trusted IP connect directly
to port 7125. Moonraker uses the direct connection address for authorization.
The bundled nginx sites apply the same LAN boundary at the proxy.

| Model | Factory reference | Normal X / Y / Z max (mm) | Extended Y max (mm) |
| --- | --- | --- | ---: |
| K2 Pro | F012 / CR0CN200400C10 | 302 / 302 / 302.5 | 331 |
| K2 Plus | F008 / CR0CN240319C13 | 352.5 / 355 / 352.5 | 400 |

- **K2 Pro** takes Jacob's motion limits and service geometry. Creality lists
  332 mm Y and 303 mm Z as physical limits. This profile uses 331 mm for the
  service zone and 302.5 mm for Z.
- **K2 Plus** uses Y355 for normal travel and the stock Y400 limit in the rear
  service zone. The Z limit is 352.5 mm, including 2.5 mm beyond the nominal
  350 mm Z bottom switch. The published stock X/Y endstop pins
  are PB11/PB12 for this board. Jacob's Plus config lists them in reverse.

K2 Pro uses a TMC2208 on its single Z motor and center-bed nozzle
homing. The current bottom-switch alignment driver in our fork is for the
dual-Z K2 Plus, which also runs Z tilt. Reference heater PID values are a
starting point for commissioning. Confirm the board revision and check each
heater, fan, endstop and service move on that hardware.

The printer config includes CFS settings whether or not a box is attached.
`box_count` is the maximum discovery count. Set it to the connected count
when using multiple boxes. CFS stores runtime state in `printer_data/state/filament_box.json`. Cutter actuation position and input shaping stay in
local calibration. The filament switch pauses and calls the shared runout
macro. The macro only invokes CFS recovery with an online box and leaves
external-spool prints paused for manual replacement.

## Belt tension

The K2 Plus profile defines `[k2_belt_tension]` and uses the shared RS-485
bus for both tensioners. With the matching Klipper build, run
`BELT_TENSION_STATUS` to read the tension, slider position and firmware
version for each axis. The configured target is 140 N.

Automatic adjustment stays disabled by default. Qualify the readings and
adjustment on the printer before enabling `enable_adjustment`. The K2 Pro
uses manual belt tensioning.

## Optional extruder and hotend

Enable either option in `printer-overrides.cfg` for the installed hardware.

- **DXC2 extruder** uses a 40 mm pre-cut retract in K2 Unlocked's unload
  workflow. Measure rotation distance and qualify the cutter and CFS unload
  on the installed hardware. The vendor's stock-firmware retry option is
  specific to Creality's workflow. [Phaetus firmware instructions](https://wiki.phaetus.com/en/DXC-2/attention)
- **Micro Swiss FlowTech** selects the K2 Plus M3111 with its 350 °C rating
  and matched thermistor. Tune PID for the installed hotend and record the
  actual nozzle diameter locally. The M3115 for K2 Pro has a 300 °C
  rating and needs its own model configuration. [Micro Swiss specifications](https://store.micro-swiss.com/products/flowtech-hotend-for-creality-k2-plus)

## Existing Cartographer scan workflow

Keep PRTouch as the registered probe. Use the existing plugin, hardware serial
configuration, measured scanner offsets, mesh geometry and macro workflow from
[k2-unlocked-cartographer](https://github.com/carmanspb/k2-unlocked-cartographer).
This profile does not install or flash that plugin.

`cartographer.cfg` contains the scanner settings and macros. Enable it in
`printer-overrides.cfg` and keep the scanner's serial path, offsets and mesh
geometry in local settings.

For a negative Y mount offset, verify that the coil's maximum mesh Y minus
that offset fits both the stepper's Y range and the normal Y motion envelope.
The workflow uses nozzle-contact Z before calibrating the scanner reference.
Use the scan-only workflow that targets K2 Unlocked's `[prtouch]` driver.

## G-code macro design

The shared homing helper emits one command for missing axes, including when a
caller supplies duplicate axes. CFS runout still calls a separate retract/wipe
helper because it uses the CFS driver's nozzle-cleaning command.

The shared `START_PRINT BED_TEMP=… EXTRUDER_TEMP=… CHAMBER_TEMP=…` overlaps
bed heating with nozzle cooldown and homing. Pass the first-layer
temperatures and omit a preceding slicer `M191` wait so the warmup can use bed
assist. `CHAMBER_TEMP` defaults to zero.

- `[k2_print_warmup]` sets the bed-only soak. The defaults are 90 seconds
  at the requested bed temperature and five minutes above 70 °C.
- `[k2_print_warmup chamber_assist]` sets the temporary bed temperature and
  chamber timeout. For an active chamber target above 40 °C, the bed helps
  heat the chamber if needed. It then returns to the first-layer setpoint
  before probing, with no separate bed soak.

These sections require the matching Klipper build. After warmup, the sequence
cleans the nozzle, tilts Z where configured, homes Z, meshes and heats the
nozzle for printing. The slicer supplies tool selection and any prime moves.
Use `LOAD_FILAMENT SLOT=…`, `UNLOAD_FILAMENT` and `PURGE_FILAMENT LENGTH=…`
for manual filament handling. `END_PRINT`, `PAUSE`, `RESUME` and
`CANCEL_PRINT` handle job completion and interruptions. These workflows
still need hardware qualification.

For calibration on an idle printer, use `INPUT_SHAPING` after homing XYZ,
or pass `AXIS=X` or `AXIS=Y`. Use `BEDPID TARGET=100` or
`NOZZLE_PID TARGET=230` to tune a heater at a representative temperature.
Review the result, then run `SAVE_CONFIG` to store it in the active printer
config and restart Klipper.

## Sources

- [Jacob's Kalico K2 Plus config](https://github.com/Jacob10383/kalico/tree/main/config/k2)
  and [K2 Pro config](https://github.com/Jacob10383/kalico/tree/main/config/k2-pro).
  Reviewed printer config blobs `ea6f082` and `fef3efa`.
- [K2 OpenKlipper K2 Plus config](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2_k2plus.cfg).
- [Creality's published K2 Series Klipper configs](https://github.com/CrealityOfficial/K2_Series_Klipper/tree/bc0a52078ace1e4d82995e396b38457b9f441024/config).
