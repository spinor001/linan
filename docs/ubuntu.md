# 在 Ubuntu 上使用 Freefall

本版在 Ubuntu 22.04 上开发，入口是 Python 命令行。macOS 菜单栏、悬浮助手、后台控制和全局按住说话快捷键没有移植。仓库的 Rust Linux 客户端仍是实验项目。

| 登录会话 | 屏幕预演 | 实际键鼠控制 |
| --- | --- | --- |
| Wayland | 在系统对话框里选择一块屏幕并授权 | 不支持 |
| Ubuntu on Xorg | 自动选择鼠标所在的屏幕，也可指定 `--display 1` | 支持 `--live`，需要 XTEST 和 XInput 2.1 |

运行 `echo "$XDG_SESSION_TYPE"` 查看当前会话。需要实际操作时，先保存工作并注销，在登录界面选中用户，点击齿轮选择 **Ubuntu on Xorg** 再登录。如果系统未提供这个选项，请使用预演。只修改环境变量不能切换桌面会话。

## 首次安装

在解压后的项目根目录执行。已安装的副本可直接跳到下一节。使用普通用户运行 Freefall。

```bash
sudo apt update
sudo apt install make python3-venv libx11-6 libxcb1 libxcb-shm0 libxcb-randr0
```

安装需要 Python 3.11 或更高版本。Ubuntu 22.04 默认的 Python 3.10 可以用来安装 uv，由 uv 为项目下载 Python。已有 uv 或 Python 3.11+ 和对应 venv 模块时，跳过下面三行。

```bash
python3 -m venv ~/.local/share/freefall-uv
~/.local/share/freefall-uv/bin/python -m pip install uv==0.13.15
export PATH="$HOME/.local/share/freefall-uv/bin:$PATH"
```

Wayland 下还需要系统自带的屏幕共享服务和 GStreamer。Ubuntu GNOME 缺少组件时执行以下命令，安装后重新登录。

```bash
sudo apt install xdg-desktop-portal xdg-desktop-portal-gnome pipewire \
  python3-dbus python3-gi gir1.2-gstreamer-1.0 gstreamer1.0-pipewire \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-good
```

运行 `make app` 安装 Ubuntu 命令行工具到项目的 `.venv` 中。之后不需要激活虚拟环境。

## 先预演

```bash
make doctor
make demo
```

`make demo` 用脚本模型读取屏幕并打印示例动作，不需要密钥，不发送截图，也不会移动鼠标或输入文字。Wayland 弹窗出现后选择屏幕并同意共享。取消共享会结束本次采集。用 Ctrl+C 停止运行。

使用真实模型时，即使在预演模式，截图和任务也会交给选定的模型处理。Linux 版不能按应用隐藏画面，运行前请关闭敏感内容。以下示例使用已登录的 Codex CLI 和本地风险检查。

```bash
.venv/bin/freefall run --provider chatgpt: --decider local --text "指出屏幕上有哪些窗口"
```

也可按 [README](../README.md) 指定其他支持图像输入的模型。如需执行动作，在 Xorg 会话下打开浏览器，再从终端运行下面的命令。

```bash
.venv/bin/freefall run --live --provider chatgpt: --decider local --text "切换到浏览器并打开一个新标签页"
```

确认任务后输入 `live`。手动移动鼠标或按键会打断操作，**一秒内连按两次 Esc** 会停止。输入监控不可用时，程序会拒绝执行。中文等非 ASCII 输入依赖应用支持 GTK 或 IBus 的 Ctrl+Shift+U 输入法。建议使用英文键盘布局并关闭大写锁定。

## 本地普通话识别

在新机器使用 CPU 版 Whisper Small 时执行下面的命令。模型文件约 484 MB，保存在 `~/.local/share/freefall/whisper-small`。脚本会校验模型文件，已经安装的机器无需重下。

```bash
sudo apt install libportaudio2
# 如果 make app 用的是 uv，请改用 uv pip install --python .venv/bin/python -e '.[whisper]'
.venv/bin/python -m pip install -e '.[whisper]'
python3 scripts/install-whisper.py
```

### 使用 NVIDIA GPU

在 Ubuntu x86-64 上使用支持 CUDA 12 和 FP16 的 NVIDIA 显卡时，可以改用 Whisper Large-v3。先安装显卡驱动和 `libportaudio2`，用 `nvidia-smi` 确认驱动能识别显卡。以下命令把 NVIDIA 运行库装到项目虚拟环境，并将约 3.1 GB 的模型保存到 `~/.local/share/freefall/whisper-large-v3`。

```bash
# 使用 uv 时改用 uv pip install --python .venv/bin/python -e '.[whisper-gpu]'
.venv/bin/python -m pip install -e '.[whisper-gpu]'
python3 scripts/install-whisper.py large-v3
FREEFALL_STT=whisper:large-v3 .venv/bin/freefall listen
```

终端显示 `whisper:large-v3 (CUDA FP16)` 后即可测试。16 kHz 麦克风音频由 CPU 上的 Silero 检测起止，GPU 负责 Whisper 转写。若 CUDA 不可用会提示错误。已安装 Small 模型时可用 `FREEFALL_STT=whisper:small freefall listen` 临时切回 CPU。

### 默认设置

如果想使用本地语音识别和已登录的 Codex CLI，可在 `~/.config/freefall/config.toml` 的顶层设置以下三个选项。它们会成为当前用户的默认设置。

```toml
stt = "whisper:large-v3"  # CPU 版填 "whisper:small"
provider = "chatgpt:"
decider = "local"
```

在项目根目录执行 `source .venv/bin/activate` 后可直接运行下列命令。

| 命令 | 用途 |
| --- | --- |
| `freefall listen` | 持续本地听写，在终端显示文字，不截屏也不执行动作。按 Ctrl+C 停止。 |
| `freefall listen --voice-file sample.wav` | 在本地转写 16 位 PCM WAV 文件。 |
| `freefall run --voice` | 用语音发出一个任务，预演桌面操作。 |
| `freefall run --voice --live` | 仅限 Xorg，输入 live 确认后通过语音操作桌面。连按两次 Esc 停止。 |

等到终端提示就绪或显示麦克风和模型名称后再开口。说完停顿约一秒。建议以“帮我打开浏览器”“向下滚动页面”“请描述当前屏幕”等明确指令开始。听写会显示普通对话，任务模式只响应识别为指令的内容。

`listen` 固定使用本地 Whisper。上述配置下，`run --voice` 的麦克风音频也留在本机，任务文本和屏幕截图会发给 ChatGPT。预演同样会发送这些内容。任务日志可能包含转写文字。切换为在线 `--stt` 服务后会将录音发给相应提供商。

## 连续语音控制

用 `freefall run --continuous` 连续预演，或在 Xorg 上运行以下命令实际操作。

```bash
freefall run --continuous --live
```

启动时输入一次 `live`。看到“正在监听”再说话。每条指令都是独立任务，执行期间暂停接收新指令，结束后自动恢复监听。涉及发送、删除或支付等操作时仍可能需要单独确认。若麦克风、模型或输入监控发生错误，请检查终端提示。原来的 `--voice` 单次模式仍可使用。

等待指令时说“停止监听”可退出，识别不准时请按 Ctrl+C。在 Xorg 上启用输入监控时也可在一秒内连按两次 Esc。连续模式会持续采集屏幕，默认不会保存音视频文件。若额外开启录屏，请在会话结束时确认录屏也已停止。

## 录制屏幕和麦克风

Ubuntu Xorg 下安装 `sudo apt install ffmpeg` 后，用以下命令同时开启连续语音控制和录制。

```bash
freefall run --continuous --live --record
```

输入 `live` 确认后开始录制。整个会话保存在系统“视频”目录下的 `linan/linan-日期-时间-编号.mp4` 文件中，视频为 H.264，音频为 AAC。录制包含整个桌面（包括其他显示器）和默认麦克风，从等待指令到执行任务全程录制。退出时自动保存。只想预演时去掉 `--live`，无需录像时去掉 `--record`。

## 测试

运行 `make test` 执行 Python 测试。安装 `xvfb` 后会额外启动独立虚拟桌面验证 Xorg 截图和输入。Wayland 测试使用 GStreamer 测试画面，不会请求共享真实桌面。
