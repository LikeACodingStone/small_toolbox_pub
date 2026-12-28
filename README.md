# System01_EcoPower

Put an idle desktop into its lowest-power setup: enable or disable the NVIDIA GPU
(display moves to the motherboard output) and sleep or wake mechanical disks.
Settings persist after reboot. PyQt5 window with a power estimate.

## Run

    ./run_linux.sh            # Linux (Ubuntu); installs python3-pyqt5 if missing
    run_win.bat               # Windows 10 2004+, Python 3 from python.org ("Install for all users")

## Power

- "Off" only unloads the driver. A desktop card stays powered, so its fan and lights keep
  running and it may draw more than when idle with the driver.
- Processor (Intel RAPL) and an enabled GPU are measured; disks and board are typical values.

## Black screen recovery

Plug the monitor into the graphics card, or run `./run_linux.sh gpu on` over SSH/TTY and restart.
`./run_linux.sh uninstall` removes every system change.

## Tested

Ubuntu 26.04, GTX 1080: window, GPU disable and power measurement have run.
GPU re-enable after restart and disk sleep/wake are unconfirmed. Windows has never been run.
