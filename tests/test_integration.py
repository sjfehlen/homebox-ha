"""The integration against a real Homebox."""

import base64
import datetime
from datetime import date

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homebox_ha.const import DOMAIN
from custom_components.homebox_ha.repeat import next_date

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


async def add(hass, server, key=None):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"url": server.url + "/", "api_key": key or server.key, "verify_ssl": True},
    )
    await hass.async_block_till_done()
    return result


@pytest.fixture
async def entry(hass, server):
    assert await async_setup_component(hass, "http", {})
    result = await add(hass, server)
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    return result["result"]


@pytest.fixture
def ws(hass, hass_ws_client, entry):
    client = None

    async def call(type_, **data):
        nonlocal client
        client = client or await hass_ws_client(hass)
        await client.send_json_auto_id(
            {"type": f"{DOMAIN}/{type_}", "entry_id": entry.entry_id, **data}
        )
        return await client.receive_json()

    return call


def device(hass, name="Living Room TV", area="Den", serial="SN123"):
    owner = MockConfigEntry(domain="demo")
    owner.add_to_hass(hass)
    registry = dr.async_get(hass)
    made = registry.async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={("demo", serial)},
        name=name,
        manufacturer="Acme",
        model="X1",
        serial_number=serial,
    )
    area_id = ar.async_get(hass).async_get_or_create(area).id
    return registry.async_update_device(made.id, area_id=area_id)


def state(hass, entry, key, platform="sensor"):
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{entry.unique_id}_{key}"
    )
    return hass.states.get(entity_id)


async def detail(hass, server, item_id):
    return await hass.async_add_executor_job(server.get, f"/entities/{item_id}")


async def test_bad_key(hass, server):
    result = await add(hass, server, "hb_wrong")
    assert result["errors"] == {"base": "invalid_auth"}


async def test_choose_collection(hass, server):
    assert await async_setup_component(hass, "http", {})

    def second():
        server.api.post("/groups", json={"name": "Second"}).raise_for_status()
        return {g["name"]: g["id"] for g in server.get("/groups/all")}

    collections = await hass.async_add_executor_job(second)
    result = await add(hass, server)
    assert result["step_id"] == "collection"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"collection": collections["Second"]}
    )
    await hass.async_block_till_done()
    assert result["title"] == "Second"
    entry = result["result"]
    await hass.services.async_call(
        DOMAIN,
        "create_item",
        {"config_entry_id": entry.entry_id, "name": "Kettle", "location": "Loft"},
        blocking=True,
    )
    counts = await hass.async_add_executor_job(
        lambda: {
            name: server.api.get("/entities", headers={"X-Tenant": key}).json()["total"]
            for name, key in collections.items()
        }
    )
    assert counts["Second"] == 1
    assert sum(counts.values()) == 1


async def test_sensors_and_items(hass, server, entry, ws):
    assert entry.state is ConfigEntryState.LOADED
    assert state(hass, entry, "items").state == "0"
    soon = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
    location = entry.runtime_data.data["locations"][0]["id"]
    result = await ws(
        "create_item",
        changes={
            "name": "Mixer",
            "locationId": location,
            "quantity": 2,
            "purchasePrice": 100.5,
            "warrantyExpires": soon,
            "insured": True,
        },
    )
    assert result["success"], result
    await hass.async_block_till_done()
    assert state(hass, entry, "items").state == "1"
    assert float(state(hass, entry, "total_value").state) == 201
    assert float(state(hass, entry, "insured_value").state) == 201
    assert state(hass, entry, "warranties_expiring").state == "1"
    assert state(hass, entry, "upkeep", "calendar").attributes["message"].startswith(
        "Warranty ends"
    )


async def test_edit_keeps_the_rest(hass, server, entry, ws):
    location = entry.runtime_data.data["locations"][0]["id"]
    tag = entry.runtime_data.data["tags"][0]["id"]
    item_id = (
        await ws(
            "create_item",
            changes={
                "name": "Sofa",
                "locationId": location,
                "tagIds": [tag],
                "notes": "keep me",
                "serialNumber": "S1",
                "purchaseDate": "2025-03-02",
            },
        )
    )["result"]
    assert (await ws("save_item", item_id=item_id, changes={"name": "Couch"}))[
        "success"
    ]
    after = await detail(hass, server, item_id)
    assert after["name"] == "Couch"
    assert after["notes"] == "keep me"
    assert after["serialNumber"] == "S1"
    assert after["purchaseDate"].startswith("2025-03-02")
    assert after["parent"]["id"] == location
    assert [t["id"] for t in after["tags"]] == [tag]


async def test_import_link_unlink(hass, server, entry, ws):
    tv = device(hass)
    listed = (await ws("devices"))["result"]
    assert [d["id"] for d in listed["devices"]] == [tv.id]
    assert "Den" in listed["missing_areas"]

    item_id = (await ws("import", device_id=tv.id))["result"]
    made = await detail(hass, server, item_id)
    assert made["serialNumber"] == "SN123"
    assert made["parent"]["name"] == "Den"
    assert made["fields"][0]["textValue"] == tv.id
    assert not (await ws("import", device_id=tv.id))["success"]

    assert (await ws("link", item_id=item_id, device_id=None))["success"]
    assert not (await detail(hass, server, item_id))["fields"]

    # Linking fills blanks only
    await ws(
        "save_item", item_id=item_id, changes={"manufacturer": "Mine", "serialNumber": ""}
    )
    assert (await ws("link", item_id=item_id, device_id=tv.id))["success"]
    linked = await detail(hass, server, item_id)
    assert linked["manufacturer"] == "Mine"
    assert linked["serialNumber"] == "SN123"


async def test_import_action_sets_type_and_template_fields(hass, server, entry):
    def make_type():
        template = server.api.post(
            "/templates",
            json={
                "name": "Net",
                "defaultQuantity": 1,
                "fields": [{"type": "text", "name": "IP address", "textValue": ""}],
            },
        ).json()
        server.api.post(
            "/entity-types",
            json={"name": "Network", "defaultTemplateId": template["id"]},
        ).raise_for_status()

    await hass.async_add_executor_job(make_type)
    await entry.runtime_data.async_refresh()
    tv = device(hass)
    response = await hass.services.async_call(
        DOMAIN,
        "import_device",
        {
            "config_entry_id": entry.entry_id,
            "device_id": tv.id,
            "location": "Server Room",
            "type": "network",
            "tags": ["Networking", "electronics"],
        },
        blocking=True,
        return_response=True,
    )
    made = await detail(hass, server, response["item_id"])
    assert made["entityType"]["name"] == "Network"
    assert sorted(t["name"] for t in made["tags"]) == ["Electronics", "Networking"]
    await hass.services.async_call(
        DOMAIN,
        "create_tags",
        {"config_entry_id": entry.entry_id, "names": ["Camping", "camping"]},
        blocking=True,
    )
    tags = await hass.async_add_executor_job(server.get, "/tags")
    assert [t["name"] for t in tags].count("Camping") == 1
    assert made["parent"]["name"] == "Server Room"
    fields = {f["name"]: f["textValue"] for f in made["fields"]}
    assert fields == {"IP address": "", "Home Assistant": tv.id}


async def test_archived_items_keep_their_link(hass, server, entry, ws):
    tv = device(hass)
    item_id = (await ws("import", device_id=tv.id))["result"]

    def archive():
        item = server.get(f"/entities/{item_id}")
        body = {
            **item,
            "archived": True,
            "parentId": item["parent"]["id"],
            "entityTypeId": item["entityType"]["id"],
            "tagIds": [],
        }
        server.api.put(f"/entities/{item_id}", json=body).raise_for_status()

    await hass.async_add_executor_job(archive)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, entry, "items").state == "0"
    assert (await ws("devices"))["result"]["devices"][0]["item_id"] == item_id
    assert not (await ws("import", device_id=tv.id))["success"]


async def test_follow_renames_and_moves(hass, server, entry, ws):
    tv = device(hass)
    await hass.services.async_call(
        DOMAIN,
        "import_device",
        {"config_entry_id": entry.entry_id, "device_id": tv.id},
        blocking=True,
    )
    registry = dr.async_get(hass)
    item_id = entry.runtime_data.data["items"][0]["id"]

    async def change(**changes):
        registry.async_update_device(tv.id, **changes)
        await hass.async_block_till_done()
        found = await detail(hass, server, item_id)
        return found["name"], found["parent"]["name"]

    office = ar.async_get(hass).async_get_or_create("Office").id

    # Off unless asked for
    assert await change(name_by_user="Ignored") == ("Living Room TV", "Den")

    hass.config_entries.async_update_entry(entry, options={"follow_devices": True})
    await hass.async_block_till_done()
    assert await change(name_by_user="Wall TV") == ("Wall TV", "Den")
    assert await change(area_id=office) == ("Wall TV", "Office")
    # No area leaves the item where it was
    assert await change(area_id=None) == ("Wall TV", "Office")

    # Read only wins
    hass.config_entries.async_update_entry(
        entry, options={"follow_devices": True, "allow_edits": False}
    )
    await hass.async_block_till_done()
    assert await change(name_by_user="Other") == ("Wall TV", "Office")


async def test_ignore(hass, server, entry, ws):
    tv = device(hass)
    await ws("ignore", device_id=tv.id, ignored=True)
    assert (await ws("devices"))["result"]["devices"][0]["ignored"]
    await ws("ignore", device_id=tv.id, ignored=False)
    assert not (await ws("devices"))["result"]["devices"][0]["ignored"]
    for ignored in (True, False):
        await hass.services.async_call(
            DOMAIN,
            "ignore_devices",
            {
                "config_entry_id": entry.entry_id,
                "device_id": [tv.id],
                "ignored": ignored,
            },
            blocking=True,
        )
        assert (await ws("devices"))["result"]["devices"][0]["ignored"] is ignored


async def test_actions_and_maintenance(hass, server, entry, ws):
    response = await hass.services.async_call(
        DOMAIN,
        "create_item",
        {"config_entry_id": entry.entry_id, "name": "Heater", "location": "Shed"},
        blocking=True,
        return_response=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "add_maintenance",
        {"config_entry_id": entry.entry_id, "item": "heater", "name": "Filter"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert state(hass, entry, "maintenance_due").state == "1"
    due = entry.runtime_data.data["maintenance"][0]
    assert due["item_id"] == response["item_id"]
    result = await ws("complete_maintenance", maintenance_id=due["id"], cost=12.5)
    assert result["success"], result
    await hass.async_block_till_done()
    assert state(hass, entry, "maintenance_due").state == "0"


async def test_photos(hass, server, entry, ws, hass_client):
    location = entry.runtime_data.data["locations"][0]["id"]
    item_id = (
        await ws("create_item", changes={"name": "Lamp", "locationId": location})
    )["result"]
    client = await hass_client()
    base = f"/api/{DOMAIN}/{entry.entry_id}"
    response = await client.post(
        f"{base}/upload/{item_id}", data={"file": _file(PNG, "a.png")}
    )
    assert response.status == 200, await response.text()
    photo = (await ws("item", item_id=item_id))["result"]["photos"][0]
    response = await client.get(f"{base}/file/{item_id}/{photo}")
    assert response.status == 200
    assert response.content_type == "image/png"
    traversal = await client.get(f"{base}/file/..%2F..%2Fusers/{photo}")
    assert traversal.status in (400, 404)


def _file(data, name):
    import io

    stream = io.BytesIO(data)
    stream.name = name
    return stream


async def test_read_only(hass, server, entry, ws):
    hass.config_entries.async_update_entry(entry, options={"allow_edits": False})
    await hass.async_block_till_done()
    result = await ws("create_item", changes={"name": "Nope"})
    assert "turned off" in result["error"]["message"]


async def test_revoked_key_asks_again(hass, server, entry):
    await hass.async_add_executor_job(server.revoke)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_unload(hass, server, entry):
    assert "homebox_ha" in hass.data["frontend_panels"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "homebox_ha" not in hass.data["frontend_panels"]


async def test_rooms_and_tubs(hass, server, entry, ws):
    async def save(name, parent="", **extra):
        result = await ws("save_location", name=name, parent_id=parent, **extra)
        assert result["success"], result
        return result["result"]

    def places():
        return {x["name"]: x for x in entry.runtime_data.data["locations"]}

    office = await save("Office 2")
    room = await save("Rack Room", office)
    tub = await save("Tub 01", room)
    assert places()["Tub 01"]["path"] == "Office 2 / Rack Room / Tub 01"
    assert not (
        await ws("save_location", location_id=office, name="Office 2", parent_id=tub)
    )["success"]
    await save("Server Room 2", location_id=room)  # to the top, renamed
    assert places()["Tub 01"]["path"] == "Server Room 2 / Tub 01"
    assert not (await ws("delete_location", location_id=room))["success"]
    assert not (await ws("delete_item", item_id=room))["success"]
    assert (await ws("delete_location", location_id=tub))["success"]
    assert (await ws("delete_location", location_id=room))["success"]
    assert "Server Room 2" not in places()


async def test_documents_fields_and_deleting(hass, server, entry, ws, hass_client):
    location = entry.runtime_data.data["locations"][0]["id"]
    tv = device(hass)
    item_id = (await ws("import", device_id=tv.id, location_id=location))["result"]

    fields = [{"type": "text", "name": "VIN", "textValue": "123"}]
    assert (await ws("save_item", item_id=item_id, changes={"fields": fields}))[
        "success"
    ]
    saved = {f["name"]: f["textValue"] for f in (await detail(hass, server, item_id))["fields"]}
    assert saved == {"VIN": "123", "Home Assistant": tv.id}

    client = await hass_client()
    base = f"/api/{DOMAIN}/{entry.entry_id}"
    response = await client.post(
        f"{base}/upload/{item_id}",
        data={"file": _file(b"<script>alert(1)</script>", "r.html"), "kind": "receipt"},
    )
    assert response.status == 200, await response.text()
    result = await ws(
        "add_link", item_id=item_id, url="https://example.com/m", title="Manual", kind="manual"
    )
    assert result["success"], result
    files = (await ws("item", item_id=item_id))["result"]["attachments"]
    receipt = next(f for f in files if f["type"] == "receipt")
    response = await client.get(f"{base}/file/{item_id}/{receipt['id']}")
    assert response.content_type == "application/octet-stream"
    assert response.headers["Content-Disposition"].startswith("attachment")
    result = await ws(
        "save_attachment",
        item_id=item_id,
        attachment_id=receipt["id"],
        title="Store receipt",
        kind="warranty",
        primary=False,
    )
    assert result["success"], result
    result = await ws("delete_attachment", item_id=item_id, attachment_id=receipt["id"])
    assert result["success"], result
    assert len((await ws("item", item_id=item_id))["result"]["attachments"]) == 1

    response = await client.get(f"{base}/qr/{item_id}")
    assert response.status == 200 and response.content_type == "image/jpeg"

    await ws("add_maintenance", item_id=item_id, name="Dust", date="2030-01-01")
    entry_id = entry.runtime_data.data["maintenance"][0]["id"]
    result = await ws(
        "save_maintenance",
        maintenance_id=entry_id,
        name="Clean",
        description="",
        scheduled="2030-02-02",
        completed="",
        cost=3,
    )
    assert result["success"], result
    assert entry.runtime_data.data["maintenance"][0]["name"] == "Clean"
    assert (await ws("delete_maintenance", maintenance_id=entry_id))["success"]
    assert not entry.runtime_data.data["maintenance"]

    assert (await ws("save_tag", name="Temp", color="#112233"))["success"]
    tag = next(t for t in entry.runtime_data.data["tags"] if t["name"] == "Temp")
    assert (await ws("save_tag", tag_id=tag["id"], name="Temp 2", color=""))["success"]
    assert (await ws("delete_tag", tag_id=tag["id"]))["success"]
    assert not any(t["id"] == tag["id"] for t in entry.runtime_data.data["tags"])

    assert (await ws("delete_item", item_id=item_id))["success"]
    assert entry.runtime_data.data["items"] == []


async def test_repeating_maintenance(hass, server, entry, ws):
    tv = device(hass)
    await ws("import", device_id=tv.id)
    item_id = entry.runtime_data.data["items"][0]["id"]
    coordinator = entry.runtime_data
    for name, note in (("Filter", "Repeats every 2 months."), ("Once", "Do once.")):
        await coordinator.async_change(
            "add_maintenance",
            item_id,
            {"name": name, "description": note, "scheduledDate": "2030-12-31"},
        )

    def named(name, done):
        return [
            m
            for m in coordinator.data["maintenance"]
            if m["name"] == name and bool(m["completed"]) is done
        ]

    for name in ("Filter", "Once"):
        [due] = named(name, False)
        assert (await ws("complete_maintenance", maintenance_id=due["id"]))["success"]
    [done] = named("Filter", True)
    [following] = named("Filter", False)
    assert following["scheduled"] == str(
        next_date("Repeats every 2 months", date.fromisoformat(done["completed"]))
    )
    assert not named("Once", False)

    # Deleting the next one stops it, and history never brings it back
    await ws("delete_maintenance", maintenance_id=following["id"])
    await coordinator.async_refresh()
    assert not named("Filter", False)


@pytest.mark.parametrize(
    ("note", "done", "expected"),
    [
        ("Repeats every month: add more.", date(2027, 1, 31), date(2027, 2, 28)),
        ("repeats every 2 weeks", date(2027, 1, 1), date(2027, 1, 15)),
        ("Repeats every 3 years.", date(2028, 2, 29), date(2031, 2, 28)),
        ("Repeats every day", date(2027, 12, 31), date(2028, 1, 1)),
        ("Repeats every 0 days", date(2027, 1, 1), None),
        ("Monthly.", date(2027, 1, 1), None),
    ],
)
def test_next_date(note, done, expected):
    assert next_date(note, done) == expected
