# Homebox-ha

Your [Homebox](https://homebox.software/) inventory inside Home Assistant, with a sidebar panel.

![Overview](docs/images/overview-desktop.png)

## What you get

- **Panel:** overview, searchable items, places, upkeep and devices.
  - **Find** view for looking things up and ticking off maintenance; **Manage** view for changes.
  - A settings page for how each screen behaves and, for admins, the integration's options.
  - Choose what the overview shows and where prices appear; by default only in Manage. Cards with
    nothing to count are hidden.
  - Add, edit and delete items, including their custom fields.
  - A Sankey chart on the overview of items by room and the tubs or bins inside; tap one to list it.
  - Items open read-only; **Edit** changes them.
  - **Open device** goes from a linked item to the device's Home Assistant page (admins).
  - **Open in Homebox** goes from any item to its page in Homebox.
  - Add, rename, move and delete rooms and containers such as storage tubs.
  - Keep photos, receipts, manuals, warranty files and web links with an item.
  - Schedule, edit and delete maintenance, and manage tags.
  - Download QR labels that open an item or a place in Homebox.
  - [Scan](#scanning) those labels and product barcodes to find, or add, an item.
- **Device sync:** link Home Assistant devices to Homebox items, or add a device as a new item
  with its maker, model, serial number and area.
- **Item details on device pages:** a linked item's attributes, such as its battery type or an IP
  address field, appear as diagnostic sensors on the device's own page. You choose which attributes
  under the panel's settings; `Power or battery type` is on to begin with.
- **Battery types for trackers:** a value such as `2× AAA` or `Rechargeable` is also published as
  `battery_type` and `battery_quantity`, which Maintenance Supporter's Battery Fleet reads.
- **Sensors:** items, locations, total value, insured value, warranties ending and maintenance due.
- **Calendar:** scheduled maintenance and warranty end dates.
- **Actions:** `homebox_ha.create_item`, `homebox_ha.add_maintenance`,
  `homebox_ha.import_device`,
  `homebox_ha.ignore_devices`,
  `homebox_ha.create_tags`, `homebox_ha.refresh`.

| Phone overview | Phone devices |
|---|---|
| ![Overview on a phone](docs/images/overview-phone.png) | ![Devices on a phone](docs/images/devices-phone.png) |

## Scanning

The scan button at the top of the panel reads QR codes and barcodes.

| Scanned | What happens |
|---|---|
| A QR label from this panel or from Homebox, including asset ID labels | Opens the item or place. The server address in the label doesn't matter. |
| A product barcode, serial number or asset ID | Opens the matching item, or lists them if there are several. |
| A code nothing matches | Offers a new item with the code in a custom field called `Barcode`. |

Codes are compared with each item's serial number, asset ID and custom fields. Homebox has no
barcode field of its own, so to teach it an existing item's barcode, add a custom field called
`Barcode` to that item. Pictures are decoded in your browser and codes are never sent to a lookup
service.

How you scan depends on where Home Assistant is open:

| Where | Scanning |
|---|---|
| Companion app with a built-in scanner | The app's scanner, over http or https. |
| Browser over **https** | Live camera in the panel, or a photo. |
| Browser over **http** | Browsers block live camera access, so take or choose a photo of the code, or type it. |

A USB or Bluetooth barcode reader also works: click in the **Or type it** box and scan.

## Requirements

- Homebox 0.27 or later, with `HBOX_AUTH_API_KEY_PEPPER` set (needed for API keys)
- Home Assistant 2026.8 or later

## Install

1. In HACS, add `https://github.com/sjfehlen/homebox-ha` as a custom repository (Integration).
2. Download **Homebox-ha** and restart Home Assistant.
3. In Homebox, create an API key under your profile.
4. In Home Assistant, go to **Settings → Devices & services → Add integration → Homebox-ha** and
   enter your Homebox address and the key. If you have more than one collection, you choose
   which one. Add the integration again for another.

The **Homebox address** is what Home Assistant connects to. If you open Homebox at a different
address, for example a domain name instead of a local IP, enter that in **Address for links and QR
labels**. It is used by the panel's *Open Homebox* button, the device's *Visit* link and QR labels.
Change it later under **Reconfigure** or in the integration's options.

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
- QR labels open your **Address for links and QR labels**, or the Homebox address if that is
  blank. Set it before printing.

The panel is admin-only by default. If you open it to everyone, every Home Assistant user can see
the inventory and, unless editing is off, change it.

## Development

Tests run against a real Homebox release binary:

```bash
pip install pytest-homeassistant-custom-component home-assistant-frontend
HOMEBOX_BIN=/path/to/homebox pytest
```

The panel tests run in a real browser and are skipped unless it is installed:
`pip install playwright pillow && playwright install --with-deps chromium`.
