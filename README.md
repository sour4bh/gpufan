# gpufan

A fan curve and power limit for one NVIDIA card on Windows, run as a startup task and driven from a shell, so it works over SSH with no GUI app.

Fan speed and power go through NVML. NVML only reports the core temperature, so the hot spot and memory junction come from `NvAPI_GPU_ThermalGetSensors`, the undocumented call that HWiNFO and LibreHardwareMonitor read. On GDDR6X cards the memory runs well above the core, so the fans follow whichever curve asks for more.

## Use

Run from an admin shell. The task runs elevated too, because NVML refuses fan and power writes otherwise.

```powershell
.\install.ps1                         # venv, startup task "GPU fan curve", start it
.venv\Scripts\python.exe fan.py       # status: core, hot spot, memory, fans, power, clock
.venv\Scripts\python.exe fan.py set 50
.venv\Scripts\python.exe fan.py auto  # hand the fans back to the card
.venv\Scripts\python.exe fan.py curve # preview the curve
```

`curve.json` holds `[temp, speed]` points for the core and the memory, the hysteresis in °C and the power limit in watts (`null` means the card's default). The running task reloads it within a second of a save.

## Behaviour

- Fans rise as soon as a curve asks for more, and fall only after temperatures drop by the hysteresis, by at most 2% a second.
- Core at 87°C or memory at 104°C forces 100%.
- On a normal exit or an NVML error the fans go back to the card's own control, and `run` retries after 5 s.
- Stopping the scheduled task kills the process without that cleanup, so the fans hold their last speed. Run `fan.py auto` after `Stop-ScheduledTask "GPU fan curve"`.
- The 3080 Ti tested here (a Zotac card) keeps its zero-RPM idle mode under manual control: the fans stayed stopped at 33 to 43% until the core reached 67°C, then started and followed the curve. Under a render at 250 W they peaked at 70% with the core at 80°C and the hot spot at 94°C.
- The task runs python directly. Wrapping it in `cmd /c` leaves python running after a stop.

Sensor indices (0 core, 1 hot spot, 9 memory) were checked on an RTX 3080 Ti, where index 0 matched NVML's core reading. Other cards may differ.
