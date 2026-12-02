#include "hw_pwm_bk72xx.h"

// clang-tidy cannot parse the Beken SDK headers pulled in via ArduinoPrivate.h
#if defined(USE_AC_DIMMER_BK72XX_PWM) && !defined(CLANG_TIDY)

// ArduinoPrivate.h = Arduino.h + the BDK SDK headers (bk_timer.h, pwm_pub.h, sys_config.h)
#include <ArduinoPrivate.h>

extern "C" {
// From the SDK's intc_pub.h and pwm.h, which do not build next to the Arduino headers
#ifndef IRQ_PWM
#define IRQ_PWM 9
#endif
void intc_service_change_handler(UINT8 int_num, FUNCPTR isr);
void pwm_isr(void);
}

namespace esphome::ac_dimmer {

// PWM block: three groups of two channels; each group has one control register and both channels' T1..T4
static constexpr uint32_t BK_PWM_BASE = 0x00802B00UL;
static constexpr uint32_t BK_PWM_GROUP_SIZE = 0x40;
static constexpr uint32_t BK_PWM_CPU_READ = 0x24;  // latch a channel's counter
static constexpr uint32_t BK_PWM_READ_DATA = 0x28;
static constexpr uint32_t BK_PWM_INT_STAT_BOTH =
    3u << 30;  // write 1 to clear: written as 0 so neither channel's is touched
static constexpr uint8_t BK_PWM_GPIOS[] = {6, 7, 8, 9, 24, 26};
// GPIO config register bits. The output-enable bit is active low despite the SDK's name for it.
static constexpr uint32_t BK_GPIO_BASE = 0x00802800UL;
static constexpr uint32_t BK_GPIO_OUTPUT = 1u << 1;
static constexpr uint32_t BK_GPIO_OUTPUT_OFF = 1u << 3;
static constexpr uint32_t BK_GPIO_FUNCTION = 1u << 6;
// The latch completes in a few cycles; this bound only guards against a controller that never finishes the read
static constexpr uint32_t READ_SPINS = 100;

static uint32_t pwm_group = BK_PWM_BASE;  // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static uint8_t pwm_post = 0;              // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static uint32_t gate_cfg = 0;             // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static void (*pwm_handler)() = nullptr;   // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)

static inline volatile uint32_t &reg(uint32_t addr) { return *reinterpret_cast<volatile uint32_t *>(addr); }
static inline volatile uint32_t &ctrl() { return reg(pwm_group); }
static inline uint32_t update_bit() { return 1u << (8 * pwm_post + 7); }
static inline uint32_t int_enable_bit() { return 1u << (8 * pwm_post + 4); }
static inline uint32_t int_stat_bit() { return 1u << (30 + pwm_post); }

// The SDK's PWM interrupt handler serves every channel: ours first, then the SDK's for the others
static void pwm_irq() {
  if (ctrl() & int_stat_bit()) {
    ctrl() = (ctrl() & ~BK_PWM_INT_STAT_BOTH) | int_stat_bit();
    pwm_handler();
  }
  pwm_isr();
}

bool bk72xx_pwm_begin(uint8_t gpio, uint32_t period_us, void (*isr)()) {
  uint8_t chan = 0;
  while (chan < sizeof(BK_PWM_GPIOS) && BK_PWM_GPIOS[chan] != gpio)
    chan++;
  if (chan == sizeof(BK_PWM_GPIOS))
    return false;
  pwm_group = BK_PWM_BASE + BK_PWM_GROUP_SIZE * (chan / 2);
  pwm_post = chan % 2;
  gate_cfg = BK_GPIO_BASE + 4 * gpio;
  pwm_handler = isr;

  pwm_param_st param{};
  param.chan = chan;
  param.init_level = 0;  // low until T1
  param.t4 = period_us * BK72XX_COUNTS_PER_US - 1;
  if (pwm_init_param(&param) != 0 || pwm_start(chan) != 0)
    return false;
  // pwm_start gives the pin to the PWM: a plain output, low, until a pulse is loaded
  bk72xx_gate_mode(BK72XX_GATE_LOW);
  bk72xx_pwm_load(0, 0, param.t4);
  intc_service_change_handler(IRQ_PWM, pwm_irq);
  ctrl() = (ctrl() & ~BK_PWM_INT_STAT_BOTH) | int_enable_bit();
  return true;
}

uint32_t bk72xx_pwm_counter() {
  volatile uint32_t &read = reg(pwm_group + BK_PWM_CPU_READ);
  read = read | (1u << pwm_post);
  for (uint32_t spins = 0; spins < READ_SPINS && (read & (1u << pwm_post)); spins++) {
  }
  return reg(pwm_group + BK_PWM_READ_DATA + 4 * pwm_post);
}

bool bk72xx_pwm_pending() { return ctrl() & update_bit(); }

void bk72xx_pwm_load(uint32_t t1, uint32_t t2, uint32_t t4) {
  const uint32_t t_regs = pwm_group + 4 * (1 + 4 * pwm_post);
  reg(t_regs) = t1;
  reg(t_regs + 4) = t2;
  reg(t_regs + 8) = 0;
  reg(t_regs + 12) = t4;
  ctrl() = (ctrl() & ~BK_PWM_INT_STAT_BOTH) | update_bit();
}

void bk72xx_gate_mode(Bk72xxGateMode mode) {
  switch (mode) {
    case BK72XX_GATE_PWM:
      reg(gate_cfg) = BK_GPIO_OUTPUT_OFF | BK_GPIO_FUNCTION;  // the SDK's second function setting
      break;
    case BK72XX_GATE_HIGH:
      reg(gate_cfg) = BK_GPIO_OUTPUT;
      break;
    default:
      reg(gate_cfg) = 0;
      break;
  }
}

bool bk72xx_gate_high() { return reg(gate_cfg) == BK_GPIO_OUTPUT; }

// LibreTiny's micros() keeps its state in statics that the main loop updates too, so it is not safe in an interrupt.
// BKTIMER0 (the RTOS tick) wraps every 2 ms, too often for interrupts that run ~100 times a second.
static uint32_t clock_us = 0;       // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static uint32_t clock_rem = 0;      // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static uint32_t clock_last = 0;     // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)
static bool clock_started = false;  // NOLINT(cppcoreguidelines-avoid-non-const-global-variables)

static bool read_counter(uint32_t timer, uint32_t *value) {
  REG_WRITE(TIMER0_2_READ_CTL, (timer << TIMER0_2_READ_INDEX_POSI) | TIMER0_2_READ_OP_BIT);
  for (uint32_t spins = 0; spins < READ_SPINS && (REG_READ(TIMER0_2_READ_CTL) & TIMER0_2_READ_OP_BIT); spins++) {
  }
  if (REG_READ(TIMER0_2_READ_CTL) & TIMER0_2_READ_OP_BIT)
    return false;
  *value = REG_READ(TIMER0_2_READ_VALUE);
  return true;
}

bool bk72xx_clock_us(uint32_t *now) {
  uint32_t count;
  const bool ok = read_counter(BKTIMER2, &count);
  // LibreTiny's micros() latches BKTIMER0 the same way from the main loop: leave a BKTIMER0 value in the read
  // register, so a read this interrupt landed in the middle of does not pick up BKTIMER2's count
  uint32_t unused;
  read_counter(BKTIMER0, &unused);
  const uint32_t wrap = REG_READ(TIMER2_CNT);
  if (!ok || wrap == 0)
    return false;
  if (!clock_started) {
    clock_started = true;
    clock_last = count;
  }
  uint32_t delta = count >= clock_last ? count - clock_last : count + wrap - clock_last;
  clock_last = count;
  delta += clock_rem;
  clock_us += delta / BK72XX_COUNTS_PER_US;
  clock_rem = delta % BK72XX_COUNTS_PER_US;
  *now = clock_us;
  return true;
}

}  // namespace esphome::ac_dimmer

#endif  // USE_AC_DIMMER_BK72XX_PWM && !CLANG_TIDY
