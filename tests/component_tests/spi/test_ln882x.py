"""SPI on LN882H: software everywhere, hardware (SPI0 through LibreTiny's SPI library) from LibreTiny 1.15.0."""

from collections.abc import Callable
from pathlib import Path

import pytest

from esphome import config_validation as cv
from esphome.components.libretiny import LN882H_SPI_VERSION
from esphome.components.libretiny.const import FAMILY_LN882H, KEY_FAMILY, KEY_LIBRETINY
from esphome.components.mcp23xxx_base import CONF_MCP23XXX
from esphome.components.spi import (
    CONF_INTERFACE,
    CONF_INTERFACE_INDEX,
    SPI_DATA_RATE_SCHEMA,
    _final_validate,
    validate_spi_config,
)
from esphome.const import (
    CONF_CLK_PIN,
    CONF_DATA_RATE,
    CONF_ID,
    CONF_INVERTED,
    CONF_MISO_PIN,
    CONF_MOSI_PIN,
    CONF_NUMBER,
    CONF_SPI_ID,
    KEY_FRAMEWORK_VERSION,
    PlatformFramework,
)
from esphome.core import CORE, ID
from esphome.types import ConfigType
from tests.component_tests.types import SetCoreConfigCallable

# the newest version without the SPI library, derived so that only LN882H_SPI_VERSION changes
_BEFORE_SPI = (
    cv.Version(LN882H_SPI_VERSION.major, LN882H_SPI_VERSION.minor - 1, 0)
    if LN882H_SPI_VERSION.minor
    else cv.Version(LN882H_SPI_VERSION.major - 1, 99, 0)
)


def _internal_pin(number: int) -> ConfigType:
    return {CONF_NUMBER: number, CONF_INVERTED: False}


def _expander_pin(number: int) -> ConfigType:
    return {
        CONF_MCP23XXX: ID("mcp23017_hub", is_declaration=False),
        CONF_NUMBER: number,
        CONF_INVERTED: False,
    }


def _set_target(
    set_core_config: SetCoreConfigCallable,
    version: cv.Version,
    full_config: dict[str, ConfigType] | None = None,
) -> None:
    set_core_config(
        PlatformFramework.LN882X_ARDUINO,
        core_data={KEY_FRAMEWORK_VERSION: version},
        full_config=full_config,
    )
    CORE.data[KEY_LIBRETINY] = {KEY_FAMILY: FAMILY_LN882H}


def _bus(
    set_core_config: SetCoreConfigCallable,
    version: cv.Version = LN882H_SPI_VERSION,
    mosi: ConfigType | None = None,
    interface: str = "any",
) -> ConfigType:
    _set_target(set_core_config, version)
    (bus,) = validate_spi_config(
        [
            {
                CONF_ID: ID("spi_bus", is_declaration=True, type="SPIComponent"),
                CONF_CLK_PIN: _internal_pin(11),
                CONF_MOSI_PIN: mosi or _internal_pin(25),
                CONF_MISO_PIN: _internal_pin(24),
                CONF_INTERFACE: interface,
            }
        ]
    )
    return bus


def _final(
    set_core_config: SetCoreConfigCallable,
    bus: ConfigType,
    data_rate: str = "1MHz",
    extra: dict[str, ConfigType] | None = None,
) -> None:
    _set_target(
        set_core_config,
        LN882H_SPI_VERSION,
        full_config={
            "spi": [bus],
            "spi_device_test": {
                CONF_SPI_ID: ID("spi_bus"),
                CONF_DATA_RATE: SPI_DATA_RATE_SCHEMA(data_rate),
            },
            **(extra or {}),
        },
    )
    _final_validate([bus])


def test_internal_pins_select_hardware(
    set_core_config: SetCoreConfigCallable,
) -> None:
    assert _bus(set_core_config)[CONF_INTERFACE_INDEX] == 0


def test_older_framework_falls_back_to_software(
    set_core_config: SetCoreConfigCallable,
) -> None:
    bus = _bus(set_core_config, version=_BEFORE_SPI)
    assert CONF_INTERFACE_INDEX not in bus
    with pytest.raises(cv.Invalid, match="No suitable hardware interface"):
        _bus(set_core_config, version=_BEFORE_SPI, interface="hardware")


def test_expander_pin_falls_back_to_software(
    set_core_config: SetCoreConfigCallable,
) -> None:
    assert CONF_INTERFACE_INDEX not in _bus(set_core_config, mosi=_expander_pin(3))


@pytest.mark.parametrize("data_rate", ["156.25kHz", "1MHz", "8MHz", "20MHz"])
def test_hardware_bus_accepts_rates_from_the_lowest_step(
    set_core_config: SetCoreConfigCallable, data_rate: str
) -> None:
    _final(set_core_config, _bus(set_core_config), data_rate)


def test_hardware_bus_rejects_rate_below_lowest_step(
    set_core_config: SetCoreConfigCallable,
) -> None:
    with pytest.raises(cv.Invalid, match="below 156.25kHz"):
        _final(set_core_config, _bus(set_core_config), "100kHz")


def test_software_bus_accepts_low_rate(
    set_core_config: SetCoreConfigCallable,
) -> None:
    _final(set_core_config, _bus(set_core_config, interface="software"), "100kHz")


def test_rate_above_20mhz_is_rejected(
    set_core_config: SetCoreConfigCallable,
) -> None:
    _set_target(set_core_config, LN882H_SPI_VERSION)
    with pytest.raises(cv.Invalid, match="exceeds the maximum"):
        SPI_DATA_RATE_SCHEMA("40MHz")


def test_hardware_bus_conflicts_with_spi_led_strip(
    set_core_config: SetCoreConfigCallable,
) -> None:
    strip = {"light": [{"platform": "ln882x_spi_led_strip"}]}
    with pytest.raises(cv.Invalid, match="ln882x_spi_led_strip drives SPI0"):
        _final(set_core_config, _bus(set_core_config), extra=strip)
    _final(set_core_config, _bus(set_core_config, interface="software"), extra=strip)


def test_hardware_code(
    generate_main: Callable[[str | Path], str],
    component_config_path: Callable[[str], Path],
) -> None:
    main_cpp = generate_main(component_config_path("ln882x_hw.yaml"))
    assert "set_interface(&SPI)" in main_cpp
    assert 'set_interface_name("SPI")' in main_cpp
    assert "USE_SPI_LIBRETINY_HARDWARE" in {define.name for define in CORE.defines}
    # SPI is built with the LibreTiny core, not looked up as a library
    assert all(lib.name != "SPI" for lib in CORE.platformio_libraries.values())
