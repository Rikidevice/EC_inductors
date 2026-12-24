# stepper.py — управление двумя DRV8825 (общий STEP/DIR, раздельные EN)
import machine
import time
import _thread

STEP_PIN = 0   # G0 — общий STEP
DIR_PIN  = 2   # G2 — общий DIR
EN1_PIN  = 3   # G3 — Enable мотора 1
EN2_PIN  = 4   # G4 — Enable мотора 2

step   = machine.Pin(STEP_PIN, machine.Pin.OUT)
dir_pin = machine.Pin(DIR_PIN, machine.Pin.OUT)
en1    = machine.Pin(EN1_PIN, machine.Pin.OUT)
en2    = machine.Pin(EN2_PIN, machine.Pin.OUT)

# при старте оба драйвера выключены (активный уровень LOW)
en1.value(1)
en2.value(1)

_busy = False
_stop_flag = False
_lock = _thread.allocate_lock()


def is_busy():
    return _busy


def stop():
    """Запросить остановку текущего движения (проверяется в цикле шагов)."""
    global _stop_flag
    _stop_flag = True


def enable(motor):
    """Включить драйвер мотора (1 или 2), второй выключить."""
    if motor == 1:
        en2.value(1)
        en1.value(0)
    elif motor == 2:
        en1.value(1)
        en2.value(0)
    else:
        print("[stepper] bad motor:", motor)


def disable(motor=None):
    """Выключить драйвер(ы). motor=None — оба."""
    if motor in (None, 1):
        en1.value(1)
    if motor in (None, 2):
        en2.value(1)


def _step_once(delay_us):
    step.value(1)
    time.sleep_us(delay_us)
    step.value(0)
    time.sleep_us(delay_us)


def _move_blocking(steps, motor, direction, min_delay_us, start_delay_us, accel_steps):
    global _busy, _stop_flag
    try:
        if motor not in (1, 2):
            print("[stepper] bad motor:", motor)
            return False

        enable(motor)
        dir_pin.value(1 if direction else 0)
        time.sleep_ms(10)   # фиксация направления

        ramp = min(accel_steps, steps // 2)
        if ramp > 0:
            delay_step = (start_delay_us - min_delay_us) / ramp
        else:
            delay_step = 0

        current_delay = float(start_delay_us)
        print("[stepper] motor %d: %d steps, dir=%d" % (motor, steps, direction))

        for i in range(steps):
            if _stop_flag:
                print("[stepper] stopped by request at step", i)
                break

            if i < ramp:
                current_delay -= delay_step
            elif i >= steps - ramp:
                current_delay += delay_step
            else:
                current_delay = min_delay_us

            _step_once(int(current_delay))

        disable(motor)
        print("[stepper] motor %d: done" % motor)
        return True
    finally:
        _busy = False
        _stop_flag = False


def move(steps, motor=1, direction=1, min_delay_us=600,
         start_delay_us=2500, accel_steps=100, blocking=True):
    """
    Движение. blocking=True — блокирует вызов до конца;
    blocking=False — запускает в отдельном потоке (вернёт False, если уже занято).
    """
    global _busy
    _lock.acquire()
    try:
        if _busy:
            print("[stepper] busy, request ignored")
            return False
        _busy = True
    finally:
        _lock.release()

    if blocking:
        return _move_blocking(steps, motor, direction,
                              min_delay_us, start_delay_us, accel_steps)

    def _run():
        _move_blocking(steps, motor, direction,
                       min_delay_us, start_delay_us, accel_steps)

    try:
        _thread.start_new_thread(_run, ())
        return True
    except Exception as e:
        print("[stepper] thread error:", e)
        _busy = False
        return False


def init():
    """Явная инициализация (для вызова из main.py, если нужно)."""
    en1.value(1)
    en2.value(1)
    step.value(0)
    dir_pin.value(0)
    print("[stepper] ready: STEP=%d DIR=%d EN1=%d EN2=%d" % (
        STEP_PIN, DIR_PIN, EN1_PIN, EN2_PIN))