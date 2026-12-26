# Homebox-ha

Your [Homebox](https://homebox.software/) inventory inside Home Assistant, with a sidebar panel.

![Overview](docs/images/overview-desktop.png)

## What you get

- **Panel:** overview, searchable items, places, upkeep and devices.
  - Add, edit and delete items, including their custom fields.
  - Add, rename, move and delete rooms and containers such as storage tubs.
  - Keep photos, receipts, manuals, warranty files and web links with an item.
  - Schedule, edit and delete maintenance, and manage tags.
  - Download QR labels that open an item or a place in Homebox.
- **Device sync:** link Home Assistant devices to Homebox items, or add a device as a new item
  with its maker, model, serial number and area.
- **Sensors:** items, locations, total value, insured value, warranties ending and maintenance due.
- **Calendar:** scheduled maintenance and warranty end dates.
- **Actions:** `homebox_ha.create_item`, `homebox_ha.add_maintenance`,
  `homebox_ha.import_device`,
  `homebox_ha.ignore_devices`,
  `homebox_ha.create_tags`, `homebox_ha.refresh`.

| Phone overview | Phone devices |
|---|---|
| ![Overview on a phone](docs/images/overview-phone.png) | ![Devices on a phone](docs/images/devices-phone.png) |

## Requirements

- Homebox 0.27 or later, with `HBOX_AUTH_API_KEY_PEPPER` set (needed for API keys)
- Home Assistant 2026.8 or later

## Install

1. In HACS, add `https://github.com/sjfehlen/homebox-ha` as a custom repository (Integration).
2. Download **Homebox-ha** and restart Home Assistant.
3. In Homebox, create an API key under your profile.
4. In Home Assistant, go to **Settings → Devices & services → Add integration → Homebox-ha** and
   enter your Homebox address and the key. If you have more than one collection, you choose\n   which one. Add the integration again for another.

## What it changes in Homebox

Nothing changes until you ask for it.

- Deleting happens **only in the panel, after a confirmation**. No action or automation can
  delete anything, and a room or tub with something in it can't be deleted. (If adding a new item
  fails half way, the half-made item is also removed.)
- Editing an item sends what you changed and keeps everything else.
- Linking a device fills only blank maker, model and serial fields, and stores the device in a
  custom field called `Home Assistant`.
- **Repeating maintenance:** put `Repeats every 2 months` (or days, weeks, years) in an entry's
  description. When you complete it, here or in Homebox, the next one is scheduled that long
  after the completion date. Delete the scheduled entry to stop. Completions are noticed on the
  next refresh, and nothing is added while editing is turned off.
- **Update linked items when a device is renamed or moved** is an option, off by default. With it
  on, renaming a linked device renames its item, and changing its area moves the item to the
  location of that name, creating it if needed. It acts on changes made from then on, and Home
  Assistant's name and area replace any you set in Homebox. Archived items are left alone, as is
  an item already in a tub or shelf inside the new room. Renaming an area does not move items.
- Turn off **Allow changes to Homebox** in the integration's options to make it read-only.
- QR labels open the server address you set up with. If your phone reaches Homebox at another
  address, put it in the **Address QR labels open** option before printing.

The panel is admin-only by default. If you open it to everyone, every Home Assistant user can see
the inventory and, unless editing is off, change it.

## Development

Tests run against a real Homebox release binary:

```bash
pip install pytest-homeassistant-custom-component home-assistant-frontend
HOMEBOX_BIN=/path/to/homebox pytest
```
