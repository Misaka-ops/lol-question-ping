# LOL 问号 Ping

一个灵感来自《英雄联盟》问号 Ping 的 Windows 桌面小工具。

按住 **Ctrl + Alt** 并**向右滑动鼠标**，即可在光标位置触发 "?" Ping 动画并播放音效 —— 全屏幕任意位置均可使用。

## 功能特性

- 全局手势检测（Ctrl+Alt + 向右滑动）
- 带扩散圆环效果的 "?" 动画
- Ping 音效
- 系统托盘图标 + 右键菜单
- 可调节图标大小（40px ~ 160px）

## 使用方法

### 从源码运行

```bash
pip install -r requirements.txt
python main.py
```

### 运行预编译 exe

从 `dist/` 目录或 [Releases](../../releases) 页面下载 `LOL问号Ping.exe`，双击即可运行。

## 工作原理

1. 后台线程通过 Win32 低级钩子监听键盘和鼠标事件
2. 当 Ctrl+Alt 同时按住且鼠标向右移动超过 80px 阈值时触发 Ping
3. 透明全屏覆盖窗口通过 PyQt5 渲染 "?" 动画
4. 通过 `winsound` 异步播放 Ping 音效

## 环境要求

- Windows 系统（使用 Win32 API 钩子）
- Python 3.10+
- PyQt5

## 开源协议

本项目基于 [GPL-3.0](LICENSE) 协议开源。
