# /// script
# requires-python = ">=3.12"
# dependencies = ["nvidia-ml-py"]
# ///
"""GPU fan curve and power limit for one NVIDIA card on Windows: status, run, set, auto, curve."""

import ctypes
import json
import logging
import sys
import time
from pathlib import Path

import pynvml as nv

CONFIG = Path(__file__).with_name("curve.json")
LOG = Path(__file__).with_name("fan.log")
PANIC = {"core": 87, "memory": 104}
STEP_DOWN = 2

log = logging.getLogger("fan")


class Sensors(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("mask", ctypes.c_uint32), ("reserved", ctypes.c_int32 * 8), ("temps", ctypes.c_int32 * 32)]


class Thermal:
    """Hot spot and memory junction through NvAPI_GPU_ThermalGetSensors, undocumented but what HWiNFO and LibreHardwareMonitor read; NVML only gives the core."""

    HOTSPOT, MEMORY = 1, 9

    def __init__(self) -> None:
        api = ctypes.CDLL("nvapi64.dll")
        api.nvapi_QueryInterface.restype = ctypes.c_void_p
        api.nvapi_QueryInterface.argtypes = [ctypes.c_uint32]
        query = lambda ident, *args: ctypes.CFUNCTYPE(ctypes.c_int, *args)(api.nvapi_QueryInterface(ident))
        self._sensors = query(0x65FE3AAD, ctypes.c_void_p, ctypes.POINTER(Sensors))
        if query(0x0150E828)() != 0:
            raise RuntimeError("NvAPI_Initialize failed")
        handles, count = (ctypes.c_void_p * 64)(), ctypes.c_uint32()
        if query(0xE5AC921F, ctypes.c_void_p * 64, ctypes.POINTER(ctypes.c_uint32))(handles, ctypes.byref(count)) != 0 or count.value != 1:
            raise RuntimeError(f"expected one NVIDIA GPU, found {count.value}")
        self._gpu = handles[0]
        self._mask = (1 << (self.MEMORY + 1)) - 1

    def read(self) -> tuple[float, float]:
        sensors = Sensors(version=ctypes.sizeof(Sensors) | (2 << 16), mask=self._mask)
        if self._sensors(self._gpu, ctypes.byref(sensors)) != 0:
            raise RuntimeError("NvAPI_GPU_ThermalGetSensors failed")
        return sensors.temps[self.HOTSPOT] / 256, sensors.temps[self.MEMORY] / 256


def load() -> dict:
    config = json.loads(CONFIG.read_text())
    for key in ("core", "memory"):
        points = config[key]
        if points != sorted(points) or not all(0 <= speed <= 100 for _, speed in points):
            raise SystemExit(f"{CONFIG}: {key} must be [temp, speed] pairs sorted by temp, speeds 0-100")
    return config


def curve(points: list[list[int]], temp: float) -> int:
    if temp <= points[0][0]:
        return points[0][1]
    for (t0, s0), (t1, s1) in zip(points, points[1:]):
        if temp <= t1:
            return round(s0 + (s1 - s0) * (temp - t0) / (t1 - t0))
    return points[-1][1]


def wanted(config: dict, core: float, memory: float, offset: float = 0) -> int:
    return max(curve(config["core"], core + offset), curve(config["memory"], memory + offset))


def gpu() -> tuple[object, int]:
    nv.nvmlInit()
    handle = nv.nvmlDeviceGetHandleByIndex(0)
    return handle, nv.nvmlDeviceGetNumFans(handle)


def set_speed(handle: object, fans: int, speed: int) -> None:
    low, high = nv.nvmlDeviceGetMinMaxFanSpeed(handle)
    for fan in range(fans):
        nv.nvmlDeviceSetFanSpeed_v2(handle, fan, max(low, min(high, speed)))


def auto(handle: object, fans: int) -> None:
    for fan in range(fans):
        nv.nvmlDeviceSetDefaultFanSpeed_v2(handle, fan)


def status(handle: object, fans: int, thermal: Thermal) -> None:
    core = nv.nvmlDeviceGetTemperature(handle, nv.NVML_TEMPERATURE_GPU)
    hotspot, memory = thermal.read()
    speeds = [nv.nvmlDeviceGetFanSpeed_v2(handle, fan) for fan in range(fans)]
    manual = any(nv.nvmlDeviceGetFanControlPolicy_v2(handle, fan) == nv.NVML_FAN_POLICY_MANUAL for fan in range(fans))
    draw, limit = nv.nvmlDeviceGetPowerUsage(handle) / 1000, nv.nvmlDeviceGetEnforcedPowerLimit(handle) / 1000
    clock, busy = nv.nvmlDeviceGetClockInfo(handle, nv.NVML_CLOCK_GRAPHICS), nv.nvmlDeviceGetUtilizationRates(handle).gpu
    log.info(
        "core %dC  hotspot %.0fC  memory %.0fC  fans %s%% %s  %.0f/%.0f W  %d MHz  %d%% busy",
        core, hotspot, memory, speeds, "manual" if manual else "auto", draw, limit, clock, busy,
    )


def run(handle: object, fans: int, thermal: Thermal) -> None:
    """Follow the curve once a second; slow down only after temperatures fall by the hysteresis, and then gradually."""
    config, stamp, held, power = load(), CONFIG.stat().st_mtime, 0, None
    try:
        while True:
            if CONFIG.stat().st_mtime != stamp:
                config, stamp = load(), CONFIG.stat().st_mtime
                log.info("reloaded %s", CONFIG.name)
            if config.get("power") != power:
                power = config.get("power")
                limit = power * 1000 if power else nv.nvmlDeviceGetPowerManagementDefaultLimit(handle)
                nv.nvmlDeviceSetPowerManagementLimit(handle, limit)
                log.info("power limit %.0f W", limit / 1000)
            core = nv.nvmlDeviceGetTemperature(handle, nv.NVML_TEMPERATURE_GPU)
            _, memory = thermal.read()
            if core >= PANIC["core"] or memory >= PANIC["memory"]:
                speed = 100
            elif wanted(config, core, memory) >= held:
                speed = wanted(config, core, memory)
            else:
                speed = min(held, max(wanted(config, core, memory, config["hysteresis"]), held - STEP_DOWN))
            if speed != held:
                set_speed(handle, fans, speed)
                log.info("core %dC memory %.0fC -> %d%%", core, memory, speed)
                held = speed
            time.sleep(1)
    finally:
        auto(handle, fans)
        log.info("fans back on automatic")


def main() -> None:
    command, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("status", [])
    target = {"filename": LOG, "encoding": "utf-8"} if command == "run" else {}
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S", **target)
    handle, fans = gpu()
    thermal = Thermal()
    if command == "status":
        status(handle, fans, thermal)
    elif command == "run":
        while True:
            try:
                run(handle, fans, thermal)
            except (nv.NVMLError, RuntimeError) as error:
                log.warning("%s; retrying in 5 s", error)
                time.sleep(5)
                handle, fans = gpu()
                thermal = Thermal()
    elif command == "set":
        set_speed(handle, fans, int(args[0]))
        status(handle, fans, thermal)
    elif command == "auto":
        auto(handle, fans)
        status(handle, fans, thermal)
    elif command == "curve":
        config = load()
        log.info("%s", json.dumps(config))
        for core, memory in ((50, 70), (60, 78), (70, 86), (75, 92), (80, 96), (85, 100)):
            log.info("core %dC memory %dC -> %d%%", core, memory, wanted(config, core, memory))
    else:
        raise SystemExit("usage: fan.py [status|run|set <percent>|auto|curve]")


if __name__ == "__main__":
    main()
