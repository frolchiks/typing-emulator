#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$HOME/.local/share/typing-emulator"
BIN="$HOME/.local/bin"

command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }

mkdir -p "$DEST" "$BIN"
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --upgrade pip pynput PySide6
cp "$ROOT/typing_emulator.py" "$DEST/"

cat > "$BIN/typing-emulator" << LAUNCH
#!/usr/bin/env bash
exec "$DEST/venv/bin/python" "$DEST/typing_emulator.py" "\$@"
LAUNCH
chmod +x "$BIN/typing-emulator"

if [ "$(uname)" = "Linux" ]; then
  mkdir -p "$HOME/.local/share/applications"
  cat > "$HOME/.local/share/applications/typing-emulator.desktop" << DESK
[Desktop Entry]
Type=Application
Name=Typing Emulator
Comment=Human-like typing for any text field
Exec=$BIN/typing-emulator
Terminal=false
Categories=Utility;
DESK
fi

cat > "$DEST/uninstall.sh" << UN
#!/usr/bin/env bash
rm -rf "$DEST" "$BIN/typing-emulator" "\$HOME/.local/share/applications/typing-emulator.desktop"
echo "Removed."
UN
chmod +x "$DEST/uninstall.sh"

echo "Done! Run: typing-emulator (or find it in your applications menu)."
echo "Uninstall: $DEST/uninstall.sh"
