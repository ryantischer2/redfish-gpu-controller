from app.redfish.graph import iter_redfish_links, stable_hash


def test_iter_redfish_links_skips_actions() -> None:
    payload = {
        "@odata.id": "/redfish/v1/Systems/1",
        "Links": {"ManagedBy": [{"@odata.id": "/redfish/v1/Managers/1"}]},
        "Actions": {"#ComputerSystem.Reset": {"target": "/redfish/v1/Systems/1/Actions/Reset"}},
    }

    links = list(iter_redfish_links(payload))

    assert any(link.uri == "/redfish/v1/Managers/1" for link in links)
    assert not any("/Actions/" in link.uri for link in links)


def test_stable_hash_is_order_insensitive() -> None:
    assert stable_hash({"a": 1, "b": 2}) == stable_hash({"b": 2, "a": 1})

