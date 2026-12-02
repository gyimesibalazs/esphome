#pragma once
#ifdef USE_AC_DIMMER_BK72XX_PWM

#include <cstdint>

namespace esphome::ac_dimmer {

/// BK7231N backend: the gate pulse comes from a PWM channel, which runs one period per half cycle. Once a period, its
/// end-of-period interrupt places the next period around the next predicted crossing and loads the next pulse; the
/// hardware takes the new values at the end of the running period. The Wi-Fi driver holds the interrupts off for up
/// to ~2.5 ms now and then: that only delays a correction, never a pulse.

/// PWM and clock counts per µs (both run from the 26 MHz crystal)
static constexpr uint32_t BK72XX_COUNTS_PER_US = 26;

enum Bk72xxGateMode : uint8_t { BK72XX_GATE_LOW = 0, BK72XX_GATE_HIGH, BK72XX_GATE_PWM };

/// Starts the PWM channel of `gpio` (P6 P7 P8 P9 P24 P26) with a `period_us` period and the pin a plain output, low,
/// and calls `isr` at the end of every period. Call it with the gate off: the SDK holds the interrupts off for ~2 ms.
/// False when `gpio` has no PWM channel.
bool bk72xx_pwm_begin(uint8_t gpio, uint32_t period_us, void (*isr)());
/// The PWM counter (0 at the start of a period)
uint32_t bk72xx_pwm_counter();
/// Values loaded with bk72xx_pwm_load() that the hardware has not taken yet
bool bk72xx_pwm_pending();
/// The next period: high from `t1` to `t2`, `t4` + 1 long (counts); taken at the end of the running period
void bk72xx_pwm_load(uint32_t t1, uint32_t t2, uint32_t t4);
/// The gate pin: a plain output low or high, or the PWM output; takes effect at once
void bk72xx_gate_mode(Bk72xxGateMode mode);
/// True while the gate is a plain output driven high (fully on)
bool bk72xx_gate_high();

/// The interrupts' clock in µs: BKTIMER2, the SDK's tick calibration timer, which wraps only every few seconds.
/// Call it only from the zero-cross and PWM interrupts (they read it often enough to see every wrap). Returns false
/// when the counter could not be read.
bool bk72xx_clock_us(uint32_t *now);

}  // namespace esphome::ac_dimmer

#endif
