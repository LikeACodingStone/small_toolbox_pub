#!/usr/bin/env sh
# EcoPower Linux launcher: no arguments opens the window.
# Always the system Python: pkexec and the boot service run this interpreter as root,
# so it must not come from a user-writable virtual environment.
py=/usr/bin/python3
dir="$(dirname "$(readlink -f "$0")")"

if [ "$1" = "--self-check" ]; then
    exec "$py" -I "$dir/ecopower_gui.py" --self-check
fi

if [ $# -eq 0 ]; then
    if ! "$py" -I -c 'import PyQt5.QtWidgets' 2>/dev/null; then
        echo "First run: installing python3-pyqt5 (password required)"
        pkexec apt-get install -y python3-pyqt5 || {
            echo "Install failed. Run: sudo apt install python3-pyqt5"
            exit 1
        }
    fi
    exec "$py" -I "$dir/ecopower_gui.py"
fi

# 带参数: 执行单条命令 (黑屏时可用: ./run_linux.sh gpu on)
if [ "$1" = "status" ] || [ "$(id -u)" = "0" ]; then
    exec "$py" -I "$dir/ecopower.py" "$@"
fi
exec sudo "$py" -I "$dir/ecopower.py" "$@"
