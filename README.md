# LOL Question Ping / LOL 问号 Ping

[中文说明](README_CN.md)

A fun Windows desktop tool inspired by League of Legends' question mark ping.

Hold **Ctrl + Alt** and **swipe mouse right** to trigger a "?" ping animation with sound effect at your cursor position — works anywhere on screen.

## Features

- Global hotkey gesture detection (Ctrl+Alt + right swipe)
- Animated "?" ping icon with expanding ring effect
- Ping sound effect
- System tray icon with right-click menu
- Adjustable icon size (40px ~ 160px)

## Usage

### Run from source

```bash
pip install -r requirements.txt
python main.py
```

### Run prebuilt exe

Download `LOL问号Ping.exe` from the `dist/` directory or [Releases](../../releases), and run it directly.

## How it works

1. A background thread installs Win32 low-level keyboard and mouse hooks
2. When Ctrl+Alt are held and the mouse moves right beyond 80px threshold, a ping is triggered
3. A transparent fullscreen overlay renders the "?" animation using PyQt5
4. The ping sound is played asynchronously via `winsound`

## Requirements

- Windows (uses Win32 API hooks)
- Python 3.10+
- PyQt5

## License

This project is licensed under the [GPL-3.0 License](LICENSE).
