# gpufan

> A fan curve for NVIDIA cards that watches the memory, not just the core.

gpufan is one small Python script that runs your NVIDIA card's fans and power limit on Windows. It installs as a startup task, keeps working with nobody logged in, and takes every command from a plain shell, so you can tune a headless render box or a home server over SSH without a GUI tuning app.

## Why it exists

Most fan tools follow the core temperature, because that is the only reading NVIDIA's public NVML API gives you. On GDDR6X cards the memory junction runs far hotter than the core, so a core-only curve can leave the memory cooking while the fans idle.

gpufan also reads the hot spot and memory junction through `NvAPI_GPU_ThermalGetSensors`, the undocumented call that HWiNFO and LibreHardwareMonitor use. It keeps a separate curve for the core and for the memory, and the fans follow whichever one asks for more.

## Features

- **Two curves.** Separate `[temp, speed]` points for the core and the memory junction. The higher demand wins.
- **Calm ramp down.** Fans rise as soon as a curve asks for more. They fall only after temperatures drop by the hysteresis, and then by at most 2% a second.
- **Hard limits.** A core at 87°C or memory at 104°C forces the fans to 100%, whatever the curve says.
- **Power limit.** Set the board power in watts, or leave it at the card's default.
- **Live reload.** Save `curve.json` and the running task picks it up within a second.
- **Fails safe.** On a normal exit or an NVML error the fans go back to the card's own control, and the task retries after 5 seconds.
- **Headless.** Runs as an elevated scheduled task at startup, so it needs no login and no tray app.
- **One file.** About 180 lines of Python, with `nvidia-ml-py` as the only dependency.

## Requirements

- Windows with an NVIDIA driver, which provides `nvapi64.dll` and NVML.
- Exactly one NVIDIA GPU. The script stops if it finds more.
- Python 3.12 or later and [uv](https://docs.astral.sh/uv/), which `install.ps1` uses to make the virtual environment.
- An administrator shell. NVML refuses fan and power writes otherwise, so the task runs elevated too.

It was built and tested on an RTX 3080 Ti. It has not been tested on Linux, where `nvapi64.dll` does not exist, or on other cards. See [Hardware notes](#hardware-notes) before trusting it on yours.

## Quick start

From an administrator PowerShell in the repo folder:

```powershell
.\install.ps1                          # make .venv, register the "GPU fan curve" startup task, start it
.venv\Scripts\python.exe fan.py        # check it: core, hot spot, memory, fans, power, clock
```

Before you install, open `curve.json` and set `power` for your card, or set it to `null` to keep the card's default. The shipped value of 250 W was chosen for the card it was tested on.

## Usage

```powershell
.venv\Scripts\python.exe fan.py            # status (the default command)
.venv\Scripts\python.exe fan.py set 50     # hold every fan at 50%
.venv\Scripts\python.exe fan.py auto       # give the fans back to the card
.venv\Scripts\python.exe fan.py curve      # print the curve's answer at sample temperatures
.venv\Scripts\python.exe fan.py run        # follow the curve in the foreground (the task runs this)
```

The task logs to `fan.log` next to the script.

To stop it:

```powershell
Stop-ScheduledTask "GPU fan curve"
.venv\Scripts\python.exe fan.py auto
```

Stopping the task kills the process without its cleanup, so the fans hold their last speed until you run `fan.py auto`.

To remove it, stop it as above, then run `Unregister-ScheduledTask "GPU fan curve"`.

## Configuration

`curve.json`:

```json
{
  "core": [[50, 30], [60, 35], [70, 45], [76, 55], [80, 70], [84, 90], [86, 100]],
  "memory": [[70, 30], [84, 40], [90, 55], [96, 75], [102, 100]],
  "hysteresis": 3,
  "power": 250
}
```

| Key | Meaning |
|-----|---------|
| `core` | `[temperature °C, fan %]` points for the core, sorted by temperature. Speeds are interpolated between points. |
| `memory` | The same for the memory junction. |
| `hysteresis` | How many °C temperatures must fall before the fans slow down. |
| `power` | Board power limit in watts. `null` uses the card's default. |

Fan speeds are clamped to the range the card reports as its minimum and maximum.

## Safety

This tool writes fan speeds and power limits to your GPU. Wrong settings can let a card run hot.

- Keep the top of each curve at 100%. The hard limits at 87°C core and 104°C memory are a backstop, not a target.
- Watch `fan.py` status under a real load after any change.
- Remember that stopping the scheduled task leaves the fans at their last speed. Run `fan.py auto` afterwards.

## Hardware notes

- Sensor indices 0 (core), 1 (hot spot) and 9 (memory) come from an RTX 3080 Ti, where index 0 matched NVML's core reading. Other cards may use other indices. Compare `fan.py` status with HWiNFO before relying on the memory curve.
- The tested card, a Zotac 3080 Ti, keeps its zero-RPM idle mode even under manual control. Its fans stayed stopped at 33 to 43% until the core reached 67°C, then started and followed the curve. Under a 250 W render they peaked at 70%, with the core at 80°C and the hot spot at 94°C.
- The task runs Python directly. Wrapping it in `cmd /c` leaves Python running after a stop.

## License

MIT. See [LICENSE](LICENSE).
