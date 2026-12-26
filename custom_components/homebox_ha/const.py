"""Constants for Homebox-ha."""

DOMAIN = "homebox_ha"

CONF_URL = "url"
CONF_API_KEY = "api_key"
CONF_VERIFY_SSL = "verify_ssl"
CONF_COLLECTION = "collection"

OPT_SCAN_INTERVAL = "scan_interval"
OPT_ADMIN_ONLY = "admin_only"
OPT_ALLOW_EDITS = "allow_edits"
OPT_WARRANTY_DAYS = "warranty_days"
OPT_IGNORED = "ignored_devices"
OPT_LINK_URL = "link_url"  # what links open, if not the API address
OPT_FOLLOW = "follow_devices"  # carry device renames and moves to Homebox

DEFAULTS = {
    OPT_SCAN_INTERVAL: 15,  # minutes
    OPT_ADMIN_ONLY: True,
    OPT_ALLOW_EDITS: True,
    OPT_WARRANTY_DAYS: 90,
    OPT_FOLLOW: False,
    OPT_LINK_URL: "",
}

# The custom field on a Homebox item that holds the linked device's id
LINK_FIELD = "Home Assistant"
MAINTENANCE_SOON_DAYS = 7
# Where a scanned code is kept; Homebox has no barcode field of its own
BARCODE_FIELD = "Barcode"

SIGNAL_UPDATED = f"{DOMAIN}_updated"
