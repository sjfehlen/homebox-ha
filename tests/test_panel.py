"""Viewing, editing and scanning in the panel, in a real Chromium with a stand-in Home Assistant.

Skipped unless Playwright and its Chromium are installed:

    pip install playwright pillow && playwright install chromium
"""

import io
from pathlib import Path

import pytest

from custom_components.homebox_ha.scan import find, parse_label

from .conftest import Server

sync_api = pytest.importorskip("playwright.sync_api")
Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw, ImageFilter

FRONTEND = Path(__file__).parents[1] / "custom_components/homebox_ha/frontend"
DRILL = "11111111-1111-4111-8111-111111111111"
SPARE = "22222222-2222-4222-8222-222222222222"
GARAGE = "33333333-3333-4333-8333-333333333333"
EAN = "4006381333931"

PAGE = """<!doctype html><meta name="viewport" content="width=device-width">
<body style="margin:0;height:100vh"><script type="module">
import "/static/homebox-panel.js?v=test";
window.calls = [];
window.sent = [];
window.handled = [];
const data = await window.instance();
const connection = { subscribeMessage: async (send) => (send({ instances: [data] }), () => {}) };
const external = window.companion && {
  config: { hasBarCodeScanner: 1 },
  _commandHandler: (m) => (window.handled.push(m.command), true),
  addCommandHandler(h) { this._commandHandler = h; },
  fireMessage: (m) => window.sent.push(m),
};
window.external_ = external;
const panel = document.createElement("homebox-ha-panel");
panel.hass = {
  connection,
  auth: { external },
  user: { is_admin: window.admin },
  callWS: async (m) => { window.calls.push(m); return window.backend(m); },
  fetchWithAuth: async () => new Response("", { status: 404 }),
};
document.body.append(panel);
window.panel = panel;
</script>"""


def item(item_id, name, **more):
    return {
        "id": item_id, "name": name, "quantity": 1, "price": 0, "insured": False,
        "location_id": GARAGE, "tag_ids": [], "manufacturer": "", "model": "",
        "serial": "", "asset_id": "", "codes": [], "warranty": None,
        "lifetime": False, "thumbnail": None, "device_id": None, "type_id": None,
        "updated": "", "archived": False, **more,
    }  # fmt: skip


def instance(allow_edits=True):
    return {
        "entry_id": "entry", "title": "Home", "url": "https://homebox.example.com",
        "allow_edits": allow_edits, "error": None, "expiring": [], "due": [],
        "currency": "USD", "archived": [], "tags": [],
        "maintenance": [{
            "id": "m", "item_id": DRILL, "item": "Cordless drill", "name": "Oil it",
            "scheduled": "2030-01-01", "completed": "", "cost": 0, "description": "",
        }],
        "types": [{"id": "t", "name": "Item"}], "location_types": [],
        "locations": [{"id": GARAGE, "name": "Garage", "path": "Garage", "parent": None}],
        "items": [
            item(DRILL, "Cordless drill", codes=[EAN], serial="SN-1"),
            item(SPARE, "Spare battery", serial="TWIN"),
            item("44444444-4444-4444-8444-444444444444", "Charger", serial="TWIN"),
        ],
    }  # fmt: skip


# ----------------------------------------------------------------- pictures


def ean13(code, module=4, height=220):
    """An EAN-13 barcode drawn from scratch."""
    left = [
        f"{n:07b}" for n in (13, 25, 19, 61, 35, 49, 47, 59, 55, 11)
    ]  # the standard's left-hand patterns for 0 to 9
    right = [s.translate(str.maketrans("01", "10")) for s in left]
    even = [s[::-1] for s in right]
    parity = (
        "LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
        "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL",
    )  # fmt: skip
    bars = "101"
    for digit, side in zip(code[1:7], parity[int(code[0])]):
        bars += (left if side == "L" else even)[int(digit)]
    bars += "01010" + "".join(right[int(d)] for d in code[7:]) + "101"
    image = Image.new("L", ((len(bars) + 22) * module, height + 60), 255)
    draw = ImageDraw.Draw(image)
    for i, bar in enumerate(bars):
        if bar == "1":
            x = (i + 11) * module
            draw.rectangle([x, 30, x + module - 1, 30 + height], fill=0)
    return image


def snapshot(code_image, angle=0, size=(3000, 4000), width=1300):
    """The code as a phone photo might catch it: small, tilted and soft."""
    code = code_image.convert("L")
    code = code.resize((width, round(code.height * width / code.width)))
    code = code.rotate(angle, expand=True, fillcolor=255)
    page = Image.new("L", size, 190)
    page.paste(code, ((size[0] - code.width) // 2, (size[1] - code.height) // 2))
    return page.filter(ImageFilter.GaussianBlur(1.5))


def jpeg(image):
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=80)
    return {"name": "photo.jpg", "mimeType": "image/jpeg", "buffer": out.getvalue()}


def video(path, image):
    frame = Image.new("L", (1280, 720), 255)
    image = image.copy()
    image.thumbnail((900, 600))
    frame.paste(image, ((1280 - image.width) // 2, (720 - image.height) // 2))
    body = b"FRAME\n" + frame.tobytes() + bytes([128]) * (640 * 360 * 2)
    path.write_bytes(b"YUV4MPEG2 W1280 H720 F10:1 Ip A1:1 C420jpeg\n" + body * 5)
    return path


# ------------------------------------------------------------------ browser


# Started per test: left running, its event loop would upset the async tests
@pytest.fixture
def playwright():
    try:
        p = sync_api.sync_playwright().start()
        p.chromium.launch().close()
    except Exception as err:  # noqa: BLE001 - the driver and the browser fail in their own ways
        pytest.skip(f"Chromium can't start: {str(err)[:200]}")
    yield p
    p.stop()


@pytest.fixture
def open_panel(playwright):
    browsers = []

    def open_(origin="https://panel.test", companion=False, camera=None, edits=True, mode="manage", admin=True):
        args = []
        if camera:
            args = [
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={camera}",
            ]
        browser = playwright.chromium.launch(args=args)
        browsers.append(browser)
        page = browser.new_page(viewport={"width": 390, "height": 800})
        data = instance(edits)
        page.errors, page.elsewhere = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))

        def serve(route):
            url = route.request.url.split("?")[0]
            if not url.startswith(origin + "/"):
                page.elsewhere.append(url)
                return route.abort()
            path = url.removeprefix(origin + "/")
            if not path:
                return route.fulfill(content_type="text/html", body=PAGE)
            file = FRONTEND / path.removeprefix("static/")
            if not file.is_file():
                return route.fulfill(status=404)
            route.fulfill(content_type="text/javascript", body=file.read_bytes())

        def backend(message):
            if message["type"] == "homebox_ha/scan":
                code = message["code"].strip()
                return {
                    "code": code,
                    "label": parse_label(code) is not None,
                    "matches": [
                        {**m, "entry_id": "entry"} for m in find(data, code)
                    ],
                }
            if message["type"] == "homebox_ha/item":
                found = next(i for i in data["items"] if i["id"] == message["item_id"])
                return {
                    "id": found["id"], "name": found["name"], "quantity": 1,
                    "purchasePrice": 0, "tags": [], "photos": [],
                    "attachments": [{"id": "a", "title": "Manual", "type": "manual"}, {"id": "p", "title": "drill.jpg", "type": "photo"}],
                    "location": {"id": GARAGE, "name": "Garage"},
                    "device_id": "tv" if found["id"] == DRILL else None,
                }  # fmt: skip
            if message["type"] == "homebox_ha/devices":
                return {
                    "missing_areas": [],
                    "devices": [{
                        "id": "tv", "name": "Roku", "manufacturer": "Roku", "model": "",
                        "area": "Den", "item_id": None, "item_name": None,
                        "matches": [], "ignored": False,
                    }],
                }  # fmt: skip
            if message["type"] == "homebox_ha/settings":
                return {
                    "scan_interval": 15, "warranty_days": 90, "admin_only": True,
                    "allow_edits": True, "follow_devices": False, "link_url": "",
                    "device_attributes": ["Power or battery type"],
                    "attributes": ["IP address", "Power or battery type", "Location"],
                }  # fmt: skip
            return None

        page.route("**/*", serve)
        page.expose_function("instance", lambda: data)
        page.expose_function("backend", backend)
        page.add_init_script(
            f"window.companion = {str(companion).lower()};"
            f"window.admin = {str(admin).lower()};"
            f"localStorage.getItem('homebox.prefs') ?? localStorage.setItem('homebox.prefs', '{{\"mode\":\"{mode}\"}}')"
        )
        page.goto(origin + "/")
        page.locator("homebox-ha-panel h2").first.wait_for()
        return page

    yield open_
    for browser in browsers:
        browser.close()


def title(page, text):
    sync_api.expect(page.locator("dialog h3")).to_have_text(text, timeout=20000)


def type_code(page, code):
    page.locator('button[data-action="scan"]').click()
    page.locator(".scan-code").fill(code)
    page.locator(".scan-code").press("Enter")


def scanned(page):
    return [c["code"] for c in page.evaluate("calls") if c["type"] == "homebox_ha/scan"]


def test_plain_http(open_panel):
    page = open_panel("http://panel.test")
    page.locator('button[data-action="scan"]').click()
    sync_api.expect(page.locator(".scan-status")).to_contain_text("needs https")
    assert page.locator("video").count() == 0
    assert page.locator(".scan-photo").get_attribute("capture") == "environment"
    page.locator(".scan-code").fill("SN-1")
    page.locator("dialog").get_by_role("button", name="Find").click()
    title(page, "Cordless drill")
    assert not page.errors and not page.elsewhere


@pytest.mark.parametrize("angle", [0, 90, 6])
def test_photo_of_barcode(open_panel, angle):
    page = open_panel("http://panel.test")
    page.locator('button[data-action="scan"]').click()
    page.locator(".scan-photo").set_input_files(jpeg(snapshot(ean13(EAN), angle)))
    title(page, "Cordless drill")
    assert scanned(page) == [EAN]
    assert not page.errors and not page.elsewhere


def test_photo_of_homebox_qr_label(open_panel, homebox_url):
    server = Server(homebox_url)
    address = f"http://192.0.2.7:3100/item/{DRILL}"
    label = server.api.get("/qrcode", params={"data": address})
    label.raise_for_status()
    page = open_panel("http://panel.test")
    page.locator('button[data-action="scan"]').click()
    picture = Image.open(io.BytesIO(label.content))
    page.locator(".scan-photo").set_input_files(jpeg(snapshot(picture, 4, width=900)))
    title(page, "Cordless drill")
    assert scanned(page) == [address]


def test_photo_without_a_code(open_panel):
    page = open_panel("http://panel.test")
    page.locator('button[data-action="scan"]').click()
    page.locator(".scan-photo").set_input_files(jpeg(Image.new("L", (800, 600), 200)))
    sync_api.expect(page.locator(".scan-status")).to_contain_text(
        "No code found", timeout=30000
    )
    assert not scanned(page) and not page.errors


def test_new_item_keeps_the_barcode(open_panel):
    page = open_panel()
    type_code(page, "5901234123457")
    title(page, "Nothing found")
    page.get_by_role("button", name="Add a new item").click()
    title(page, "New item")
    row = page.locator(".new-field input")
    assert [row.nth(0).input_value(), row.nth(1).input_value()] == [
        "Barcode",
        "5901234123457",
    ]
    page.locator('dialog input[name="name"]').fill("Stapler")
    page.get_by_role("button", name="Save").click()
    sync_api.expect(page.locator("dialog")).to_be_hidden()
    made = next(c for c in page.evaluate("calls") if c["type"].endswith("create_item"))
    assert made["changes"]["name"] == "Stapler"
    assert [(f["name"], f["textValue"]) for f in made["changes"]["fields"]] == [
        ("Barcode", "5901234123457")
    ]


def test_nothing_to_add(open_panel):
    page = open_panel()
    type_code(page, f"https://x.example.com/item/{GARAGE[:-1]}9")
    title(page, "Nothing found")
    assert page.get_by_role("button", name="Add a new item").count() == 0

    page = open_panel(edits=False)
    type_code(page, "5901234123457")
    title(page, "Nothing found")
    assert page.get_by_role("button", name="Add a new item").count() == 0


def test_place_label_and_back(open_panel):
    page = open_panel()
    type_code(page, f"https://x.example.com/location/{GARAGE}")
    sync_api.expect(page.locator("dialog")).to_be_hidden()
    sync_api.expect(page.locator('select[data-filter="location"]')).to_have_value(GARAGE)
    page.locator('button[data-action="back"]').click()
    sync_api.expect(page.locator(".tiles")).to_be_visible()


def test_choose_between_matches(open_panel):
    page = open_panel()
    type_code(page, "TWIN")
    title(page, "2 items match")
    page.locator('dialog [data-action="scan-open"]', has_text="Charger").click()
    title(page, "Charger")


def camera_stopped(page):
    return page.evaluate("window.tracks.every((t) => t.readyState === 'ended')")


def watch_camera(page):
    page.evaluate(
        """() => {
          window.tracks = [];
          const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
          navigator.mediaDevices.getUserMedia = async (c) => {
            const stream = await real(c);
            window.tracks.push(...stream.getTracks());
            return stream;
          };
        }"""
    )


def test_live_camera(open_panel, tmp_path):
    page = open_panel(camera=video(tmp_path / "ean.y4m", ean13(EAN)))
    watch_camera(page)
    page.locator('button[data-action="scan"]').click()
    title(page, "Cordless drill")
    assert scanned(page) == [EAN]
    assert page.evaluate("window.tracks.length") == 1 and camera_stopped(page)
    assert not page.errors and not page.elsewhere


@pytest.mark.parametrize("how", ["close", "idle", "leave"])
def test_camera_is_let_go(open_panel, tmp_path, how):
    page = open_panel(camera=video(tmp_path / "blank.y4m", Image.new("L", (640, 480), 90)))
    watch_camera(page)
    page.locator('button[data-action="scan"]').click()
    page.wait_for_function("window.tracks.length === 1")
    assert not camera_stopped(page)
    if how == "close":
        page.get_by_role("button", name="Close").click()
    elif how == "idle":
        page.evaluate("() => { panel._active = 0; panel._checkIdle(); }")
    else:
        page.evaluate("panel.remove()")
    page.wait_for_function("window.tracks.every((t) => t.readyState === 'ended')")


def test_companion_app_scanner(open_panel):
    page = open_panel("http://panel.test", companion=True)

    def reply(command, payload):
        page.evaluate(
            "([command, payload]) => external_._commandHandler("
            "{ id: 7, type: 'command', command, payload })",
            [command, payload],
        )

    def sent():
        return [m["type"] for m in page.evaluate("sent")]

    page.locator('button[data-action="scan"]').click()
    assert sent() == ["bar_code/scan"]
    assert page.locator("dialog").is_hidden()
    reply("bar_code/scan_result", {"rawValue": EAN, "format": "ean_13"})
    title(page, "Cordless drill")
    assert sent() == ["bar_code/scan", "bar_code/close"]
    page.get_by_role("button", name="Close").click()

    page.locator('button[data-action="scan"]').click()
    reply("bar_code/aborted", {"reason": "alternative_options"})
    title(page, "Scan a code")
    assert page.locator("video").count() == 0
    page.get_by_role("button", name="Close").click()

    page.locator('button[data-action="scan"]').click()
    reply("bar_code/aborted", {"reason": "canceled"})
    assert page.locator("dialog").is_hidden()

    # Home Assistant's own handler still gets everything
    reply("restart", {})
    assert page.evaluate("handled") == [
        "bar_code/scan_result",
        "bar_code/aborted",
        "bar_code/aborted",
        "restart",
    ]
    assert scanned(page) == [EAN] and not page.errors


def open_item(page, name):
    page.locator('nav button[data-tab="items"]').click()
    page.locator('.results button[data-action="item"]', has_text=name).click()
    title(page, name)


def dialog_actions(page):
    return page.locator("dialog [data-action]").evaluate_all(
        "(found) => found.map((e) => e.dataset.action)"
    )


def test_view_then_edit(open_panel):
    page = open_panel()
    open_item(page, "Cordless drill")
    assert page.locator("dialog :is(input, select, textarea)").count() == 0
    # The maintenance row opens the item itself; nothing here changes anything
    assert dialog_actions(page) == ["open-device", "qr", "download", "item", "close", "edit-item"]
    page.get_by_role("button", name="Edit", exact=True).click()
    name = page.locator('dialog input[name="name"]')
    sync_api.expect(name).to_have_value("Cordless drill")

    # Leaving for the read-only view would lose what was typed
    name.fill("Drill")
    page.locator('dialog button.item[data-action="item"]').click()
    sync_api.expect(page.locator(".toast")).to_contain_text("Save or cancel")
    sync_api.expect(name).to_have_value("Drill")

    page.get_by_role("button", name="Save").click()
    sync_api.expect(page.locator("dialog")).to_be_hidden()
    saved = next(c for c in page.evaluate("calls") if c["type"].endswith("save_item"))
    assert saved["changes"] == {"name": "Drill"}
    assert not page.errors and not page.elsewhere


def test_view_without_editing(open_panel):
    page = open_panel(edits=False)
    open_item(page, "Cordless drill")
    assert page.locator("dialog :is(input, select, textarea)").count() == 0
    assert dialog_actions(page) == ["open-device", "qr", "download", "item", "close"]
    page.get_by_role("button", name="QR label").click()
    sync_api.expect(page.locator("dialog .qr")).to_be_visible()
    sync_api.expect(page.locator("dialog p.sub")).to_have_text("Garage")


def test_find_mode_is_read_only(open_panel):
    page = open_panel(mode="find")
    assert page.locator('nav button[data-tab="devices"]').is_hidden()
    search = page.locator('input[data-filter="search"]')
    search.fill("garage drill")
    sync_api.expect(page.locator(".rest")).to_be_hidden()
    page.locator('.results button[data-action="item"]').click()
    title(page, "Cordless drill")
    # Nothing here changes anything; maintenance is still ticked off under Upkeep
    assert dialog_actions(page) == ["open-device", "qr", "download", "item", "close"]
    page.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Manage").click()
    sync_api.expect(page.locator('nav button[data-tab="devices"]')).to_be_visible()
    page.locator('nav button[data-tab="upkeep"]').click()
    sync_api.expect(page.get_by_role("button", name="Done")).to_be_visible()
    page.get_by_role("button", name="Find").click()
    sync_api.expect(page.get_by_role("button", name="Done")).to_be_visible()
    assert page.locator('[data-action="edit-maintenance"]').count() == 0
    assert not page.errors


def test_maintenance_row_in_editor_does_not_save(open_panel):
    page = open_panel()
    open_item(page, "Cordless drill")
    page.get_by_role("button", name="Edit", exact=True).click()
    page.locator('dialog button.item[data-action="item"]').click()
    title(page, "Cordless drill")
    assert not any(c["type"].endswith("save_item") for c in page.evaluate("calls"))


def test_link_by_searching(open_panel):
    page = open_panel()
    page.locator('nav button[data-tab="devices"]').click()
    page.get_by_role("button", name="Link", exact=True).click()
    title(page, "Link Roku")
    search = page.locator(".link-search")
    search.fill("char")
    sync_api.expect(page.locator(".pick")).to_have_count(1)
    search.press("Enter")
    assert not any(c["type"].endswith("/link") for c in page.evaluate("calls"))
    page.locator(".pick").click()
    page.locator("dialog .solid").click()
    sync_api.expect(page.locator("dialog")).to_be_hidden()
    link = next(c for c in page.evaluate("calls") if c["type"].endswith("/link"))
    assert link["device_id"] == "tv" and link["item_id"].startswith("4444")


def test_settings(open_panel):
    page = open_panel()
    page.get_by_role("button", name="Settings").click()
    page.locator('select[data-pref="mode"]').select_option("find")
    assert '"mode":"find"' in page.evaluate("localStorage.getItem('homebox.prefs')")
    page.locator('input[name="attribute"][value="IP address"]').check()
    page.get_by_role("button", name="Save").click()
    sync_api.expect(page.locator(".toast")).to_have_text("Saved")
    sent = next(c for c in page.evaluate("calls") if c["type"].endswith("save_settings"))
    assert sent["settings"]["device_attributes"] == ["IP address", "Power or battery type"]
    assert not page.errors


def test_settings_for_others_are_screen_only(open_panel):
    page = open_panel(admin=False)
    page.get_by_role("button", name="Settings").click()
    sync_api.expect(page.locator('select[data-pref="idle"]')).to_be_visible()
    assert page.locator("form.settings").count() == 0


def priced(page):
    page.evaluate(
        "() => { panel._instances[0].items[0].price = 25; panel._render(); }"
    )


def test_prices_only_when_managing(open_panel):
    page = open_panel(mode="find")
    priced(page)
    assert "$25" not in page.locator("main").inner_text()
    page.get_by_role("button", name="Manage").click()
    sync_api.expect(page.locator(".tiles")).to_contain_text("Total value")
    sync_api.expect(page.locator(".results ~ .rest .amount").first).to_be_attached()
    assert "$25" in page.locator("main").inner_text()


def test_empty_cards_are_left_out(open_panel):
    page = open_panel()
    tiles = page.locator(".tiles .label")
    assert tiles.all_inner_texts() == ["Items", "Locations"]


def test_choosing_the_overview(open_panel):
    page = open_panel()
    page.get_by_role("button", name="Settings").click()
    for key in ("search", "items", "recent", "sankey"):
        page.locator(f'input[data-pref="overview"][value="{key}"]').uncheck()
    page.locator('nav button[data-tab="overview"]').click()
    assert page.locator(".tiles .label").all_inner_texts() == ["Locations"]
    assert page.locator('input[data-filter="search"]').count() == 0
    assert page.locator("main h2").count() == 0
    assert not page.errors


def test_open_device(open_panel):
    page = open_panel(mode="find")
    open_item(page, "Charger")
    assert page.get_by_role("button", name="Open device").count() == 0
    page.get_by_role("button", name="Close").click()
    open_item(page, "Cordless drill")
    page.get_by_role("button", name="Open device").click()
    assert page.evaluate("location.pathname") == "/config/devices/device/tv"

    page = open_panel(admin=False)
    open_item(page, "Cordless drill")
    assert page.get_by_role("button", name="Open device").count() == 0


def test_open_in_homebox(open_panel):
    page = open_panel(mode="find", admin=False)
    open_item(page, "Charger")
    link = page.get_by_role("link", name="Open in Homebox")
    assert link.get_attribute("href") == (
        "https://homebox.example.com/item/44444444-4444-4444-8444-444444444444"
    )
    assert link.get_attribute("target") == "_blank"


def test_chart_of_locations(open_panel):
    page = open_panel()
    node = page.locator(f'.sankey g[data-id="{GARAGE}"]')
    sync_api.expect(node.locator("title")).to_have_text("Garage: 3 items")
    node.press("Enter")
    assert page.locator('select[data-filter="location"]').input_value() == GARAGE
    assert not page.errors
