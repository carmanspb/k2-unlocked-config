![K2 Unlocked](https://raw.githubusercontent.com/carmanspb/k2-unlocked/main/assets/banner.png)


<h1 align="center"> K2 Unlocked • Config </h1>



Printer profiles and reusable G-code for
[K2 Unlocked](https://github.com/carmanspb/k2-unlocked).


## Affiliation
K2 Unlocked  is an independent open-source project for Creality K2 printers.
Creality has no affiliation with K2 Unlocked and does not endorse it.
K2 Unlocked does not bundle proprietary Creality code, scripts, or binaries.
The printer's controllers and MCUs continue to run the Creality firmware already installed on them.

## Cartographer model profiles

K2 Unlocked Klipper provides the plugin. Config provides two complete profiles
with model-specific settings and one shared macros file:

| Printer | Source under `printer/klipper/models/` | Reference XY | Coil mesh bounds | Grid | Speed |
| --- | --- | --- | --- | --- | --- |
| K2 Plus | `cartographer-k2-plus.cfg` | 175,175 | 15,29 to 335,334 | 25×25 | 150 mm/s |
| K2 Pro | `cartographer-k2-pro.cfg` | 150,150 | 15,29 to 285,274 | 15×15 | 100 mm/s |

Both use one X-direction snake scan at Z3, a maximum 5 mm corner radius,
Z10 positioning clearance, and PRTouch homing. K2 Pro geometry is a conservative
baseline that requires hardware validation.

Firmware assembly maps `klipper/cartographer-{model}.cfg` to
`klipper/cartographer.cfg`. The existing `k2-application-settings` service selects
`K2Plus` or `K2Pro` from the factory model and installs the matching profile under
that shared name. Both profiles include `cartographer-macros.cfg`. Packaging deploys that file
by default, but Klipper loads its macros only when the selected Cartographer
profile is included. Config, Feed, and assembly changes must be released
together to provide this mapping.

## Layout and local configuration

The base model profile includes `printer-overrides.cfg` last. Enable scanning
there with `[include cartographer.cfg]`. Then edit the installed
`cartographer.cfg` using its numbered setup comments:

1. Replace the serial placeholder with the probe's persistent
   `/dev/serial/by-id/` path.
2. Set `x_offset` and `y_offset` to the coil center minus the nozzle center.
   The supplied mount preset is X0/Y−21 mm; left and front are negative.
3. Keep the X-direction snake path or adjust its turn allowance as described
   below if you change direction or maximum corner radius.
4. Edit `mesh_min` and `mesh_max` in this same file for your mount and usable
   plate area. Do not change the native PRTouch bounds in the base printer file.

Keep actual probe identifiers, mount measurements, and saved calibration in
the installed printer-local files, outside the tracked default profiles.

### Calculate mesh bounds and turn clearance

Mesh bounds locate the coil. For either axis, `nozzle = coil - offset`.
Choose the plate edges and a reliable sensing buffer for each edge. For the
same axis, calculate these numeric bounds and enter them in `cartographer.cfg`:

```text
mesh_min = max(plate_min + buffer_min, safe_nozzle_min + turn_allowance + offset)
mesh_max = min(plate_max - buffer_max, safe_nozzle_max - turn_allowance + offset)
```

Klipper does not evaluate these formulas in the config. For a snake path,
reserve the configured `mesh_max_corner_radius` beyond each row end: with
`mesh_direction: x`, use that allowance for X and zero for Y. With direction Y,
use zero for X and the radius for Y. Recalculate the bounds after changing the
direction or radius. Other path types require their own clearance review.

For example, the K2 Plus preset's coil Y29–334 and Y offset −21 produce nozzle
Y50–355. Its nozzle X15–335 rows need up to X10–340 clearance for 5 mm X turns.
These mesh clearances do not replace global axis limits or cleaning travel.

### Reference position and probe selection

`zero_reference_position` is inherited from the base `[bed_mesh]`: 175,175 on
K2 Plus and 150,150 on K2 Pro. It matches that model's PRTouch `home_xy`; it is
not the midpoint of the scanner's inset mesh area. The Cartographer files do
not redefine it.

Leaving the Cartographer include disabled preserves native PRTouch mesh
settings and does not load the scanner macros. Scanner meshing homes only
missing axes with `HOME_IF_NEEDED`, then refreshes calibration from the nozzle
reference. `METHOD=automatic` delegates to native PRTouch meshing.
