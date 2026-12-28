#!/usr/bin/env bash
# Add Small Toolbox to the app menu, the desktop and (by default) login startup.
#   ./install_desktop.sh               install
#   ./install_desktop.sh --no-autostart    install without starting at login
#   ./install_desktop.sh --remove      undo
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
home_dir="$data/small-toolbox"
menu="$data/applications/small-toolbox.desktop"
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/small-toolbox.desktop"
desktop="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")/small-toolbox.desktop"

if [[ ${1:-} == --remove ]]; then
    rm -f -- "$menu" "$autostart" "$desktop" "$home_dir/launch.sh" "$home_dir/icon.png"
    echo "Removed."
    exit 0
fi

mkdir -p "$home_dir" "${menu%/*}" "${autostart%/*}"
cp "$root/code/icon.png" "$home_dir/icon.png"   # stays visible while the disk is not mounted

# A disk under /media is mounted on demand, so the launcher mounts it first.
device=""
if [[ $root == /run/media/* || $root == /media/* ]]; then
    uuid="$(findmnt -no UUID -T "$root")"
    [[ -n $uuid ]] && device="/dev/disk/by-uuid/$uuid"
fi
{
    echo '#!/usr/bin/env bash'
    printf 'root=%q\ndevice=%q\n' "$root" "$device"
    cat <<'LAUNCH'
if [[ ! -x $root/run_toolbox_linux.sh && -n $device ]]; then
    udisksctl mount -b "$device" >/dev/null 2>&1
fi
if [[ ! -x $root/run_toolbox_linux.sh ]]; then
    notify-send "Small Toolbox" "Cannot find $root. Is the disk connected?" 2>/dev/null
    exit 1
fi
exec "$root/run_toolbox_linux.sh" "$@"
LAUNCH
} > "$home_dir/launch.sh"
chmod +x "$home_dir/launch.sh"

entry="[Desktop Entry]
Type=Application
Name=Small Toolbox
Comment=All my tools in one place
Exec=\"$home_dir/launch.sh\"
Icon=$home_dir/icon.png
Terminal=false
Categories=Utility;
StartupWMClass=Small Toolbox"
printf '%s\n' "$entry" > "$menu"
if [[ ${1:-} == --no-autostart ]]; then
    rm -f -- "$autostart"
else
    printf '%s\n' "$entry" > "$autostart"
fi
if [[ -d ${desktop%/*} ]]; then
    printf '%s\n' "$entry" > "$desktop"
    chmod +x "$desktop"
    gio set "$desktop" metadata::trusted true 2>/dev/null || true   # GNOME: allow double-click
fi
update-desktop-database "${menu%/*}" 2>/dev/null || true
echo "Installed: app menu, desktop icon$([[ ${1:-} == --no-autostart ]] || echo ', start at login')."
