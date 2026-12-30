# Epson F570 Ink Maintenance for Home Assistant

Keeps the ink in an Epson SureColor F570 from clogging by printing a small CMYK page on a schedule, and shows
what paper is loaded. Not affiliated with Epson.

For ink levels and the maintenance box, also install
[Epson WorkForce](https://github.com/lymanepp/ha-epson-workforce). Recent Home Assistant versions list the printer once per
integration; put both on one dashboard to see everything together. Don't use its *Nozzle check* button unless you have
checked which paper the printer will use.

## What you get

| Entity | What it is |
|---|---|
| Printer state | What the printer reports, such as `Available` |
| Sheet feeder | Loaded, empty or unknown. The printer does not count sheets. |
| Roll left | Feet left on the roll, as the printer counts it |
| Print sheet | Prints the CMYK page on one Letter sheet |
| Print roll strip | Prints the same bars on a 24 x 5 inch strip and cuts it off |
| Last maintenance print | The last time anything was printed, also from a computer. You can correct it. |
| Pages printed | The printer's own lifetime counter (read over SNMP). When it goes up, the last print date moves. |
| Days between prints | 5 by default |
| Next maintenance print | The day the next print is due. Unknown until there is a last print. |

The plugin never prints by itself. The schedule and the alerts are normal automations: copy them from
[examples/automations.yaml](examples/automations.yaml) and change them as you like.

## Safety rules

- The roll is never used while sheets are loaded, or when the printer doesn't say.
- A job is sent at most once. If something goes wrong you are told, and nothing is resent.
- Nothing is sent unless the printer is ready and its paper settings match the page:
  - Sheets: Letter, `General Purpose/Textile`
  - Roll: 24 inch, `General Purpose/Rigid`

## Install

1. In Home Assistant's Marketplace (formerly HACS), add this repository as a custom repository of type *Integration*, then
   download it.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration**, choose **Epson F570 Ink Maintenance** and enter the
   printer's address. The printer's web page must be in English.
4. Set **Last maintenance print**, then add the automations.

After every print the event `epson_f570_print_result` is fired with `kind`, `ok` and `message`.

## The pages

`custom_components/epson_f570/jobs/` holds two finished jobs in the printer's own format, where each colour bar uses
a single ink. `tools/pack_job.py` packs a new `.prn` file and removes the user and computer names from it.

## Tests

`pytest` with `pytest-homeassistant-custom-component` installed. The tests never contact a printer.
