# Meeting Minutes Assistant

> 会议纪要助手：同步录制会议内声与麦克风，或导入已有音视频，自动完成说话人分离、全文转写和结构化会议纪要。

[![Version](https://img.shields.io/badge/version-0.4.0-6648b3.svg)](https://github.com/whisper2upp-max/Meeting-minutes-assistant/releases/latest)
![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Windows-18213d.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-0aa6b5.svg)

<p align="center">
  <img src="docs/images/home.png" alt="Meeting Minutes Assistant 会议工作台" width="100%">
</p>

## 下载

前往 [Releases](https://github.com/whisper2upp-max/Meeting-minutes-assistant/releases/latest) 下载对应平台的最新安装包。

| 平台 | 发布文件 | 首次启动 |
| --- | --- | --- |
| macOS | `Meeting-Minutes-Assistant-v0.4.0-macOS-arm64.zip` | 解压后将 App 移入“应用程序”，首次右键选择“打开” |
| Windows | `Meeting-Minutes-Assistant-v0.4.0-Windows-x64-Setup.exe`（安装版） | 若 SmartScreen 提示，选择“更多信息 → 仍要运行” |

详细说明：[功能使用手册](docs/使用说明.md) · [macOS 使用指南](docs/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E-macOS.md) · [Windows 使用指南](docs/%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E-Windows.md)

## 它能做什么

- 在 macOS 和 Windows 上同步捕捉会议内声与麦克风。
- 录制过程中可随时暂停或恢复麦克风外录；会议内声与总计时持续进行，暂停区间以静音保留时间轴。
- 导入 WAV、MP3、M4A、FLAC、MP4、MOV 等已有录音或视频。
- 录制和导入统一由千问 Audio 3.1（`qwen-audio-3.1-asr-flash-filetrans`）转写，保留时间戳和说话人编号。
- 简要和标准纪要默认使用 `qwen3.8-flash`，详细纪要和 Teams 脚本校准使用 `qwen3.7-plus`。可在设置中切换为经典方案或固定模型。
- 千问 Audio 3.1 转写默认使用个人术语库热词，向转写服务提交全部符合格式的准确名称。可在设置中关闭。常见误写、别名和释义只用于纪要生成和校对。
- 支持通用、拉通与培训、汇报会和讨论会四种模板，每种都能选简要、标准或详细。会后可更换模板或档位，复用已有转写并自动备份旧稿。
- 在应用内直接编辑 Markdown 纪要，包含标题、列表、引用和可增删行列的表格。
- 使用可视化标签维护本场及常用参会人；会后根据样例发言一键匹配“说话人1、2…”，并同步更新转写和纪要标签。
- 会议音频、转写稿和纪要按会议分文件夹保存，支持断点续跑与历史管理。
- 导入音视频时可附加 Teams 会议脚本（DOCX 或 TXT），也可在纪要编辑页补导。先按发言内容和时间差校准原文，采用 Teams 姓名，再生成纪要。
- 在工作台或编辑页预览并勾选多场会议，批量清理录音或移除会议。

## 会议工作区

工作台可继续上次编辑，按名称或校对状态查找会议。点击校对待办中的术语可直接定位正文。左栏下方可打开个人术语库、使用说明、更新日志和偏好设置。纪要编辑使用会议列表、正文和辅助侧栏三栏布局；专注模式可收起辅助信息，按 Esc 返回。

校对任务显示上下文与出现次数，可确认无误或全文替换。个人术语库按准确名称归集常见误写和别名标签，可补充含义与使用场景。生成和校对纪要时，模型会参考匹配词条的释义；AFC、A F C 和 A.F.C. 均可匹配同一缩写。全部术语确认后才能导出。

在侧栏试听说话人的发言并匹配姓名；原文支持按时间戳分段试听。试听使用本机保存的会议音频，不额外上传。音频被清理后仍可查看文字，旧会议没有时间戳时显示完整转写。播放格式支持取决于系统浏览器内核。

偏好设置支持 14、15、17 号正文阅读字号及减少动态效果，设置和术语库保存在本机。

## 一致的会议工作流

录制与导入使用相同的双栏网格和处理状态，切换页面时操作区不会横向跳动。

无论选择哪种入口，处理都依次经过：

1. 准备并混合单声道 16 kHz 音频。
2. 上传到已配置的百炼临时存储。
3. 转写全文并区分说话人。
4. 生成结构化纪要，进入内置编辑器复核。

## 纪要编辑

<p align="center">
  <img src="docs/images/minutes.png" alt="会议纪要编辑器" width="100%">
</p>

在纪要正文右键选择“粘贴”（Ctrl+V 或 ⌘V），可保留标题、粗体、列表和表格等格式。选择“粘贴为纯文本”可只取文字和换行。编辑时，右上角文件夹图标和“更多”菜单都打开当前会议的文件夹。编辑器会将可视内容序列化回 Markdown，导出文件可被常见 Markdown 阅读器正确渲染。在右侧“参会人”栏试听样例发言并确认每个说话人的姓名，匹配结果按会议保存。历史列表支持搜索、滚动和删除整个会议文件夹；删除前会明确确认影响范围。

在工作台点「批量清理」，或在纪要编辑页点「更多 → 批量清理」。可仅删除原始双轨并保留混合音频，也可清理所选会议的全部音频并保留文字。选择「移除整场会议」会永久删除对应的文件夹及其内所有文件。

## 首次使用

1. 在阿里云百炼中创建 API Key。
2. 打开应用左栏下方的“偏好设置 → 设置”，填入 API Key；使用专属网关时再填写 API 网关地址。
3. 选择“会议录制”或“导入生成”。
4. 处理完成后在“纪要编辑”中检查说话人、决策和行动事项。

macOS 首次录制时，应用会提示安装内置 BlackHole 2ch 驱动，并请求麦克风权限。Windows 使用 WASAPI loopback，无需另外安装内录驱动。

Windows v0.1.1 起使用系统证书库校验百炼 HTTPS 连接，兼容由公司统一下发并受 Windows 信任的企业根证书，无需导出证书或关闭安全校验。

Windows v0.1.2 修复 WASAPI 回环流启动参数不兼容问题；会议录制会直接读取默认输出设备对应的 PyAudioWPatch 回环输入。

Windows v0.1.3 修复结束录音时的原生音频流关闭竞态；录音改用 PyAudio 回调收集，先停止并关闭设备流，再排空写盘队列和关闭 WAV 文件。

Windows v0.1.4 修复默认麦克风可能录到静音的问题；设备列表现在只显示去重后的真实 WASAPI 输入，并按设备原生声道格式录制。

Windows v0.1.5 增加当前麦克风实时回听测试，并在默认选项中标出实际设备；同时修复自定义输出目录只能打开其 Documents 父级的问题。

Windows v0.1.6 恢复始终可见的系统默认麦克风项，将自动选择与固定设备分组；耳返改用稳定的实时读取链路并显示输入音量。纪要编辑器同时新增会后参会人匹配。

Windows v0.1.9 将自动模式明确标为“电脑默认外录”：未插耳机时自动使用 Windows 默认输入（通常为电脑内置麦克风），插入耳机后跟随默认耳机麦克风；也可在下方固定指定某个设备。

## 数据与隐私

- API Key 仅保存在用户目录下的 `~/.meetingkit/config.toml`，不会写入安装包。
- 会议文件默认保存在本机“文档/会议纪要”目录。
- 转写时，录制的混合音频或导入的原始音视频文件会上传到百炼临时存储，原始文件保留在本机。
- 导入 Teams 脚本后，程序将脚本文字和录音转写发送给配置的语言模型。补导脚本时还会参考当前纪要，不重复上传录音。
- 项目不提供示例密钥，也不应将真实密钥、本地配置或会议输出提交到 Git。

> 录制包含他人声音的会议前，请确认所在组织的政策允许，并事先告知参会者。

## 本地开发

```bash
git clone https://github.com/whisper2upp-max/Meeting-minutes-assistant.git
cd Meeting-minutes-assistant
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest pyinstaller
PYTHONPATH=src .venv/bin/python -m meetingkit
```

Windows PowerShell 中使用 `.venv\Scripts\python.exe`，并将 `PYTHONPATH` 设为 `src`。

运行测试：

```bash
PYTHONPATH=src .venv/bin/python -m pytest
```

本地打包：

```bash
scripts/build_macos.sh
scripts/build_windows.bat
```

GitHub Actions 会在 `main` 分支更新时构建 macOS 和 Windows 产物。

## 项目结构

```text
src/meetingkit/
├── audio/       # macOS BlackHole / Windows WASAPI 录音与混音
├── cloud/       # 百炼转写与纪要生成
├── gui/         # Tkinter 备用界面
├── webui/       # pywebview + HTML/CSS/JavaScript 主界面
├── config.py    # 本机配置
├── pipeline.py  # 音频 → 转写 → 纪要
└── prompt.py    # 结构化纪要提示词
```

版本记录见 [CHANGELOG.md](CHANGELOG.md)。项目由 [@whisper2upp-max](https://github.com/whisper2upp-max) 维护。
