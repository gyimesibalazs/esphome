"""deep_sleep on LN882X: LibreTiny's lt_deep_sleep_* from the LibreTiny release that implements it on LN882H."""

from collections.abc import Callable
from pathlib import Path

import pytest

from esphome import config_validation as cv, core
from esphome.components import deep_sleep, libretiny
from esphome.components.libretiny.const import FAMILY_LN882H, KEY_FAMILY, KEY_LIBRETINY
from esphome.const import (
    CONF_NUMBER,
    CONF_PIN,
    KEY_FRAMEWORK_VERSION,
    PlatformFramework,
)
from esphome.core import CORE
from tests.component_tests.types import SetCoreConfigCallable

# the newest version without deep sleep, derived so that only LN882H_DEEP_SLEEP_VERSION changes
_VERSION = libretiny.LN882H_DEEP_SLEEP_VERSION
_BEFORE = (
    cv.Version(_VERSION.major, _VERSION.minor - 1, 0)
    if _VERSION.minor
    else cv.Version(_VERSION.major - 1, 99, 0)
)


def _set_target(set_core_config: SetCoreConfigCallable, version: cv.Version) -> None:
    set_core_config(
        PlatformFramework.LN882X_ARDUINO, core_data={KEY_FRAMEWORK_VERSION: version}
    )
    CORE.data[KEY_LIBRETINY] = {KEY_FAMILY: FAMILY_LN882H}


def _pin(number: int) -> dict:
    return {CONF_PIN: {CONF_NUMBER: number}}


def test_rejected_before_deep_sleep_support(
    set_core_config: SetCoreConfigCallable,
) -> None:
    _set_target(set_core_config, _BEFORE)
    with pytest.raises(cv.Invalid, match=f"needs LibreTiny {_VERSION}"):
        deep_sleep.validate_config({})


@pytest.mark.parametrize("number", [0, 1, 2, 3, 5, 6, 7, 25])
def test_wakeup_pins_accepted(
    set_core_config: SetCoreConfigCallable, number: int
) -> None:
    _set_target(set_core_config, _VERSION)
    config = {deep_sleep.CONF_WAKEUP_PIN: [_pin(number)]}
    assert deep_sleep.validate_config(config) == config


@pytest.mark.parametrize("number", [4, 8, 9, 11, 19, 24])
def test_other_pins_rejected(
    set_core_config: SetCoreConfigCallable, number: int
) -> None:
    _set_target(set_core_config, _VERSION)
    with pytest.raises(cv.Invalid, match="cannot wake LN882H"):
        deep_sleep.validate_config({deep_sleep.CONF_WAKEUP_PIN: [_pin(number)]})


def test_several_wakeup_pins_accepted(
    set_core_config: SetCoreConfigCallable,
) -> None:
    _set_target(set_core_config, _VERSION)
    config = {deep_sleep.CONF_WAKEUP_PIN: [_pin(25), _pin(0)]}
    assert deep_sleep.validate_config(config) == config


def test_sleep_duration_limit(set_core_config: SetCoreConfigCallable) -> None:
    _set_target(set_core_config, _VERSION)
    assert deep_sleep._validate_sleep_duration(core.TimePeriod(hours=39))
    with pytest.raises(cv.Invalid, match="39 hours on LN882X"):
        deep_sleep._validate_sleep_duration(core.TimePeriod(hours=40))


def test_ln882x_code(generate_main: Callable[[str | Path], str]) -> None:
    main_cpp = generate_main(
        "tests/component_tests/deep_sleep/test_deep_sleep_ln882x.yaml"
    )
    assert "deepsleep->add_wakeup_pin(" in main_cpp
    assert main_cpp.count("add_wakeup_pin(") == 2
    defines = {define.name: define.value for define in CORE.defines}
    assert str(defines["DEEP_SLEEP_WAKEUP_PIN_COUNT"]) == "2"
    # the wake-up cause compares the time slept with it
    assert str(defines["DEEP_SLEEP_SLEEP_DURATION_MS"]) == "60000"
