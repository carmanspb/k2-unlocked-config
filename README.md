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

The selected model supplies the contents of `printer.cfg`. The active config
includes `prtouch.cfg`, `cfs.cfg`, `macros.cfg`, and
`printer-overrides.cfg` in that order. Local settings and optional hardware
includes belong in the printer's copy of `printer-overrides.cfg`. Klipper
stores its `SAVE_CONFIG` block in the active `printer.cfg`.

Moonraker listens on TCP port 7125 for direct LAN and localhost access.
During initial setup, it trusts IPv4 loopback and the private IPv4 ranges.
Once a Moonraker user account exists, the default configuration requires
login. For a narrower trust boundary, set `trusted_clients` to the printer's
LAN subnet and localhost in the printer's live `moonraker.conf`. The CORS
configuration also lets browser frontends on a trusted IP connect directly
to port 7125. Moonraker uses the direct connection address for authorization.
The bundled nginx sites apply the same LAN boundary at the proxy.

| Model | Factory reference | Normal X / Y / Z max (mm) | Extended Y max (mm) |
| --- | --- | --- | ---: |
| K2 | F021 / CR0CN200400C10 | 262 / 262 / 270 | 296.5 |
| K2 Pro | F012 / CR0CN200400C10 | 302 / 302 / 302.5 | 331 |
| K2 Plus | F008 / CR0CN240319C13 | 352.5 / 352 / 352.5 | 380 |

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

The printer config includes CFS settings whether or not a box is attached.
`box_count` is the maximum discovery count. Set it to the connected count
when using multiple boxes. CFS stores runtime state in `filament_box.json`
beside `printer.cfg`. Cutter actuation position and input shaping stay in
local calibration. The filament switch pauses and calls the shared runout
macro. The macro only invokes CFS recovery with an online box and leaves
external-spool prints paused for manual replacement.

## Optional extruder and hotend

Enable either option in `printer-overrides.cfg` for the installed hardware.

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

The shared `START_PRINT BED_TEMP=… EXTRUDER_TEMP=…` overlaps bed heating
with nozzle cooldown and homing, then waits for the bed, tilts Z where
configured, meshes and heats the nozzle for printing. Ensure the nozzle is
clean for contact probing. The slicer supplies tool selection and any purge
or prime moves. `END_PRINT` turns off heaters and the part fan and clears the
mesh. The pause, resume and cancel macros expose the native Klipper commands to the web interfaces. This baseline
workflow still needs hardware qualification before printing.

## Sources

- [Jacob's Kalico K2 Plus config](https://github.com/Jacob10383/kalico/tree/main/config/k2)
  and [K2 Pro config](https://github.com/Jacob10383/kalico/tree/main/config/k2-pro).
  Reviewed printer config blobs `ea6f082` and `fef3efa`.
- [K2 OpenKlipper K2 config](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2.cfg)
  and [K2 Plus config](https://github.com/grant0013/K2-OpenKlipper/blob/312bfb9c77aaaba9506e52efb537242a7a254158/config/mainline_stage2_k2plus.cfg).
- [Creality's published K2 Series Klipper configs](https://github.com/CrealityOfficial/K2_Series_Klipper/tree/bc0a52078ace1e4d82995e396b38457b9f441024/config).
