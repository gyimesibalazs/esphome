"""On LN882H the I2C bus runs on LibreTiny's Wire library, from the LibreTiny release that fixed it."""

from collections.abc import Callable
from pathlib import Path

import pytest

from esphome import config_validation as cv
from esphome.components import libretiny
from esphome.components.i2c import (
    ArduinoI2CBus,
    SoftwareI2CBus,
    _bus_declare_type,
    validate_config,
)
from esphome.components.libretiny import LN882H_WIRE_VERSION
from esphome.components.libretiny.const import (
    FAMILY_BK7231N,
    FAMILY_LN882H,
    KEY_FAMILY,
    KEY_LIBRETINY,
)
from esphome.const import (
    KEY_CORE,
    KEY_FRAMEWORK_VERSION,
    KEY_TARGET_FRAMEWORK,
    KEY_TARGET_PLATFORM,
    PLATFORM_BK72XX,
    PLATFORM_LN882X,
)
from esphome.core import CORE

# the newest version without a usable Wire, derived so that only LN882H_WIRE_VERSION changes
_BEFORE_WIRE = (
    cv.Version(LN882H_WIRE_VERSION.major, LN882H_WIRE_VERSION.minor - 1, 0)
    if LN882H_WIRE_VERSION.minor
    else cv.Version(LN882H_WIRE_VERSION.major - 1, 99, 0)
)


@pytest.fixture
def set_target(monkeypatch: pytest.MonkeyPatch):
    """Set the platform, LibreTiny family and framework version on a private copy of CORE.data."""
    monkeypatch.setattr(CORE, "data", {})
    # no board pin data: every pin is accepted (as for a board LibreTiny has no pin list of)
    monkeypatch.setattr(libretiny, "get_i2c_pins", lambda role: set())

    def _set(platform: str, family: str, version: cv.Version) -> None:
        CORE.data[KEY_LIBRETINY] = {KEY_FAMILY: family}
        CORE.data[KEY_CORE] = {
            KEY_TARGET_PLATFORM: platform,
            KEY_TARGET_FRAMEWORK: "arduino",
            KEY_FRAMEWORK_VERSION: version,
        }

    return _set


def _bus(**overrides):
    return {"sda": 11, "scl": 25, "frequency": 100000.0, **overrides}


def test_ln882h_is_rejected_before_wire_support(set_target) -> None:
    set_target(PLATFORM_LN882X, FAMILY_LN882H, _BEFORE_WIRE)
    with pytest.raises(
        cv.Invalid, match=f"I2C on LN882H needs LibreTiny {LN882H_WIRE_VERSION}"
    ):
        validate_config(_bus())


def test_ln882h_uses_the_arduino_bus(set_target) -> None:
    set_target(PLATFORM_LN882X, FAMILY_LN882H, LN882H_WIRE_VERSION)
    assert _bus_declare_type("bus").type is ArduinoI2CBus
    assert validate_config(_bus(frequency=400000.0)) == _bus(frequency=400000.0)


@pytest.mark.parametrize(
    ("config", "message"),
    [
        pytest.param(
            {"scl": 25, "frequency": 100000.0}, "'sda' is required", id="no-sda"
        ),
        pytest.param(_bus(scl=11), "must be different pins", id="same-pin"),
        pytest.param(_bus(frequency=1000000.0), "between 1Hz and 400kHz", id="1MHz"),
    ],
)
def test_ln882h_bus_settings_are_checked(set_target, config, message: str) -> None:
    set_target(PLATFORM_LN882X, FAMILY_LN882H, LN882H_WIRE_VERSION)
    with pytest.raises(cv.Invalid, match=message):
        validate_config(config)


def test_ln882h_pins_must_be_i2c_capable(set_target, monkeypatch) -> None:
    set_target(PLATFORM_LN882X, FAMILY_LN882H, LN882H_WIRE_VERSION)
    monkeypatch.setattr(libretiny, "get_i2c_pins", lambda role: {11, 25})
    assert validate_config(_bus()) == _bus()
    with pytest.raises(cv.Invalid, match="Pin 4 cannot be I2C SCL on this board"):
        validate_config(_bus(scl=4))


def test_bk72xx_keeps_the_software_bus(set_target) -> None:
    set_target(PLATFORM_BK72XX, FAMILY_BK7231N, LN882H_WIRE_VERSION)
    assert _bus_declare_type("bus").type is SoftwareI2CBus


def test_ln882h_code(
    generate_main: Callable[[str | Path], str],
    component_config_path: Callable[[str], Path],
) -> None:
    main_cpp = generate_main(component_config_path("wire_ln882x.yaml"))
    assert "i2c::ArduinoI2CBus();" in main_cpp
    assert "set_sda_pin(11)" in main_cpp
    assert "set_scl_pin(25)" in main_cpp
    assert "set_frequency(400000)" in main_cpp
    assert "set_timeout(5000)" in main_cpp
    # Wire is built with the LibreTiny core, not looked up as a library
    assert all(lib.name != "Wire" for lib in CORE.platformio_libraries.values())
