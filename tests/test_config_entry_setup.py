"""Regression tests for config-entry-only setup."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).parents[1]
SENSOR_PATH = ROOT / "custom_components" / "virtualpoolcare" / "sensor.py"
INIT_PATH = ROOT / "custom_components" / "virtualpoolcare" / "__init__.py"


def _load_function(path, name, namespace):
    module = ast.parse(path.read_text())
    function = next(
        node for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )
    compiled = compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec")
    exec(compiled, namespace)
    return namespace[name]


def test_yaml_setup_is_not_exposed():
    """The integration must only create device entities through a config entry."""
    init_functions = {
        node.name: node
        for node in ast.parse(INIT_PATH.read_text()).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    sensor_functions = {
        node.name: node
        for node in ast.parse(SENSOR_PATH.read_text()).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "async_setup_platform" not in sensor_functions
    assert "CONFIG_SCHEMA" not in {
        target.id
        for node in ast.parse(INIT_PATH.read_text()).body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in ([node.target] if isinstance(node, ast.AnnAssign) else node.targets)
        if isinstance(target, ast.Name)
    }
    assert "async_setup_entry" in init_functions


def test_initial_entry_entities_are_registered_for_dynamic_deduplication():
    """Initial entities are visible to the dynamic entity listener."""
    class Sensor:
        def __init__(self, coordinator, key, device_serial):
            self.coordinator = coordinator
            self._key = key
            self._device_serial = device_serial

    class Coordinator:
        data = {
            "blue_device_serial": "ABC123",
            "temperature": 24.0,
            "ph": 7.2,
            "orp": 700,
            "salinity": 3.0,
        }

        def async_add_listener(self, listener):
            self.listener = listener

    namespace = {
        "DOMAIN": "virtualpoolcare",
        "HomeAssistant": object,
        "ConfigEntry": object,
        "AddEntitiesCallback": object,
        "VirtualPoolCareSensor": Sensor,
        "VirtualPoolCareSensorData": SimpleNamespace(
            get_sensor_keys=lambda data: {
                "temperature", "ph", "orp", "salinity"
            }
        ),
        "_LOGGER": SimpleNamespace(info=lambda *args: None),
    }
    async_setup_entry = _load_function(SENSOR_PATH, "async_setup_entry", namespace)
    add_new_entities = _load_function(
        SENSOR_PATH, "_add_new_virtualpoolcare_entities", namespace
    )
    namespace["async_setup_entry"] = async_setup_entry
    namespace["_add_new_virtualpoolcare_entities"] = add_new_entities

    coordinator = Coordinator()
    hass = SimpleNamespace(
        data={"virtualpoolcare": {"entry-id": coordinator}}
    )
    entry = SimpleNamespace(
        entry_id="entry-id",
        data={"device_serial": "ABC123"},
    )
    added = []

    def async_add_entities(entities, **kwargs):
        added.extend(entities)

    asyncio.run(async_setup_entry(hass, entry, async_add_entities))

    assert {entity._key for entity in added} == {
        "temperature", "ph", "orp", "salinity"
    }
    assert hass.data["virtualpoolcare_entities"] == added

    coordinator.listener()
    assert len(added) == 4
