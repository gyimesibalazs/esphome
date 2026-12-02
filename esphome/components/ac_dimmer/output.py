from esphome import pins
import esphome.codegen as cg
from esphome.components import output
from esphome.components.libretiny import get_libretiny_family
from esphome.components.libretiny.const import FAMILY_BK7231N
import esphome.config_validation as cv
from esphome.const import (
    CONF_ID,
    CONF_METHOD,
    CONF_MIN_POWER,
    CONF_NUMBER,
    CONF_PLATFORM,
)
from esphome.core import CORE
import esphome.final_validate as fv
from esphome.types import ConfigType

CODEOWNERS = ["@glmnet"]

gpio_ns = cg.esphome_ns.namespace("gpio")

ac_dimmer_ns = cg.esphome_ns.namespace("ac_dimmer")
AcDimmer = ac_dimmer_ns.class_("AcDimmer", output.FloatOutput, cg.Component)

DimMethod = ac_dimmer_ns.enum("DimMethod")
DIM_METHODS = DimMethod.options(
    "LEADING_PULSE", "LEADING", "TRAILING", prefix="DIM_METHOD_"
)

ZC_INTERRUPT_TYPES = {
    "RISING": gpio_ns.INTERRUPT_RISING_EDGE,
    "FALLING": gpio_ns.INTERRUPT_FALLING_EDGE,
    "ANY": gpio_ns.INTERRUPT_ANY_EDGE,
}

CONF_GATE_PIN = "gate_pin"
CONF_ZERO_CROSS_PIN = "zero_cross_pin"
CONF_INIT_WITH_HALF_CYCLE = "init_with_half_cycle"
CONF_ZERO_CROSS_INTERRUPT_TYPE = "zero_cross_interrupt_type"

CONFIG_SCHEMA = cv.All(
    output.FLOAT_OUTPUT_SCHEMA.extend(
        {
            cv.Required(CONF_ID): cv.declare_id(AcDimmer),
            cv.Required(CONF_GATE_PIN): pins.internal_gpio_output_pin_schema,
            cv.Required(CONF_ZERO_CROSS_PIN): pins.internal_gpio_input_pin_schema,
            cv.Optional(CONF_ZERO_CROSS_INTERRUPT_TYPE, default="FALLING"): cv.enum(
                ZC_INTERRUPT_TYPES, upper=True, space="_"
            ),
            cv.Optional(CONF_INIT_WITH_HALF_CYCLE, default=True): cv.boolean,
            cv.Optional(CONF_METHOD, default="leading pulse"): cv.enum(
                DIM_METHODS, upper=True, space="_"
            ),
        }
    ).extend(cv.COMPONENT_SCHEMA),
)


# BK7231N pins with a PWM channel (PWM0..PWM5)
BK72XX_PWM_GPIOS = (6, 7, 8, 9, 24, 26)


def _uses_bk72xx_pwm() -> bool:
    # Only the BK7231N's PWM block is known to work here; the other BK72xx chips switch on / off at the crossing
    return CORE.is_bk72xx and get_libretiny_family() == FAMILY_BK7231N


def _final_validate(config: ConfigType) -> ConfigType:
    if not _uses_bk72xx_pwm():
        return config
    if config[CONF_GATE_PIN][CONF_NUMBER] not in BK72XX_PWM_GPIOS:
        raise cv.Invalid(
            f"On {FAMILY_BK7231N} the gate pin must have a PWM channel: "
            + ", ".join(f"P{gpio}" for gpio in BK72XX_PWM_GPIOS),
            path=[CONF_GATE_PIN],
        )
    dimmers = [
        out
        for out in fv.full_config.get().get("output", [])
        if out.get(CONF_PLATFORM) == "ac_dimmer"
    ]
    if len(dimmers) > 1:
        raise cv.Invalid(f"Only one ac_dimmer is supported on {FAMILY_BK7231N}")
    return config


FINAL_VALIDATE_SCHEMA = _final_validate


async def to_code(config: ConfigType) -> None:
    if CORE.is_esp32:
        from esphome.components.esp32 import include_builtin_idf_component

        # Re-enable the gptimer driver (excluded by default to save compile time)
        include_builtin_idf_component("esp_driver_gptimer")
    elif _uses_bk72xx_pwm():
        cg.add_define("USE_AC_DIMMER_BK72XX_PWM")

    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    # override default min power to 10%
    if CONF_MIN_POWER not in config:
        config[CONF_MIN_POWER] = 0.1
    await output.register_output(var, config)

    await cg.add_pin(var.set_gate_pin, config[CONF_GATE_PIN])
    await cg.add_pin(var.set_zero_cross_pin, config[CONF_ZERO_CROSS_PIN])
    cg.add(var.set_zero_cross_interrupt_type(config[CONF_ZERO_CROSS_INTERRUPT_TYPE]))
    cg.add(var.set_init_with_half_cycle(config[CONF_INIT_WITH_HALF_CYCLE]))
    cg.add(var.set_method(config[CONF_METHOD]))
