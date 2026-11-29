<p align="center"><img src="docs/images/agent.png" width="68" height="68" alt="通用 Agent App 图标"></p>
<h1 align="center">通用 Agent App</h1>
<p align="center">在电脑上打开项目，和 Claude Code 聊代码、看改动、确认命令。出门时，用安卓端问一份文档、查一部手机。</p>

<p align="center"><a href="https://github.com/ChenLing2345/universal-agent-app/releases/download/v0.2.1/Universal-Agent-App-Windows-x64-Setup.exe"><strong>下载 Windows x64</strong></a> · <a href="https://github.com/ChenLing2345/universal-agent-app/releases/latest/download/Universal-Agent-App-Ubuntu.deb"><strong>下载 Ubuntu 安装包</strong></a> · <a href="#android">Android 伴侣</a> · <a href="#comparison">和其他安卓 Agent 有什么区别</a></p>

![Linux 桌面主窗口，左侧是项目历史，中间是周报对话、账户额度与排队消息，右侧是脚本的 Git 差异](docs/images/desktop-workspace.png)

*Linux 客户端实拍。周报对话、待发消息和额度使用演示数据，右侧差异来自截图中的示例 Git 仓库。*

## 在桌面项目里工作

打开项目后，把文件拖到聊天区，按 **Enter** 发送，**Shift+Enter** 换行。助手还在回答时，可以继续写下一条；消息按发送顺序排队，运行中可以停止，暂停后可以移除一条或继续队列。左侧按项目保留对话，支持搜索、置顶和归档。

点 **文件与改动** 就能预览项目文件，或逐行检查 Git 的工作区改动和已暂存改动。点顶部的 **模型** 可以给当前对话换模型，**更换 API Key** 会验证新密钥并同步到 Claude Code 和 CC Switch。Kimi Code 订阅的剩余额度嵌在窗口顶部，每分钟刷新，点 **详情** 可看重置时间。

每段对话标题旁都有 **访问权限**。默认「按需询问」；选「自动编辑」，Claude Code 会自动接受文件编辑，其他工具仍按规则询问；选「完全访问」，Claude Code 可直接读写文件和运行命令。已建立的对话记住选择，新对话默认按需询问。改动从下一轮开始生效，包括还在队列里的问题。计划模式使用独立的计划权限。[Claude Code 权限说明](https://code.claude.com/docs/en/permission-modes)

![桌面对话右上角的访问权限菜单](docs/images/desktop-access.png)

桌面端的文件读取、编辑、命令等工具由本机 **Claude Code** 提供。客户端接收它发来的确认请求，显示工具名和完整参数，再把你选的「允许一次」或「拒绝」传回 CLI。下面的例子里，你可以先看清将要执行的测试命令。

<details>
<summary><strong>查看桌面工具确认与文件预览截图</strong></summary>

![Linux 桌面操作确认窗口显示完整测试命令，右侧仍可见所选周报的文件预览](docs/images/desktop-approval.png)

*同一示例项目，演示一次 Bash 工具请求。*

</details>

### Windows

1. 下载并运行 **Windows x64 安装程序**。它安装到当前用户目录，创建开始菜单和桌面快捷方式。首次安装需联网从 Python 官网和 PyPI 下载运行库，安装器逐个校验 SHA-256。程序未做 Authenticode 签名。[下载安装程序](https://github.com/ChenLing2345/universal-agent-app/releases/download/v0.2.1/Universal-Agent-App-Windows-x64-Setup.exe) · [810g 镜像](https://github.com/810g/universal-agent-app/releases/download/v0.2.1/Universal-Agent-App-Windows-x64-Setup.exe)
2. 在这台 Windows 电脑上装好 **Claude Code** 和 **Git for Windows**。已有安装可直接使用。在 **CC Switch → Claude** 里选中自己的 **Kimi For Coding** 配置。[Claude Code 安装](https://code.claude.com/docs/en/setup) · [Git for Windows](https://gitforwindows.org/) · [CC Switch](https://github.com/farion1231/cc-switch) · [Kimi 接入说明](https://www.kimi.com/code/docs/third-party-tools/claude-code.html)
3. 从开始菜单打开 **Universal Agent App**，点 **打开项目** 选择文件夹。第一次可以问「这个项目从哪里启动？」。窗口里的 **终端** 按钮会在这个项目目录打开独立的 PowerShell 窗口。

v0.2.0 安装包已在 GitHub 的 Windows Server 2022 x64 环境完成安装，实际打开了主窗口，重复启动会切回已有窗口。测试还覆盖了中文路径的文件拖入、Git 差异、密钥配置写入，以及与模拟 Claude CLI 进程之间的中文消息往返。在线模型和额度接口在 Linux 上另行验证；Windows 测试使用本地测试数据。[查看 Windows 测试记录](https://github.com/ChenLing2345/universal-agent-app/actions/runs/46219902211)

<a id="linux"></a>
### Linux

**Ubuntu 22.04** 可以下载 Debian 安装包，在下载目录执行下面的命令，再从应用菜单打开「通用 Agent App」。安装包使用系统 Python 和 Qt。桌面端同样需要 Claude Code 和已配置的 CC Switch。[下载 Ubuntu 安装包](https://github.com/ChenLing2345/universal-agent-app/releases/latest/download/Universal-Agent-App-Ubuntu.deb) · [810g 镜像](https://github.com/810g/universal-agent-app/releases/latest/download/Universal-Agent-App-Ubuntu.deb)

```sh
sudo apt install ./Universal-Agent-App-Ubuntu.deb
```

**搜狗拼音。** v0.2.1 修复了桌面启动器未传入 `QT_IM_MODULE` 时只能打出拼音字母的问题。程序启动时读取当前会话的输入法设置。使用搜狗时，输入 `nihao`，按空格选出「你好」，再按 Enter 发送；Shift+Enter 换行。升级前请关闭已打开的旧窗口。若会话曾手动指定其他 Qt 输入法，可在终端运行 `QT_IM_MODULE=fcitx universal-agent-app`，只为本次启动选择 Fcitx。

从源码运行时，在仓库根目录执行以下命令。内嵌项目终端使用 X11 和 xterm。

```sh
sudo apt install python3-pyqt5 python3-pil python3-xlib xterm git
/usr/bin/python3 -B kimi-workbench/app.py
```

<a id="android"></a>
## Android 伴侣

电脑关机也能用。在 **Android 8.0 或更高版本**打开 APK，点 **手机工具** 可以先在本机查看电量或分析文件夹。需要模型回答时，在顶部 **密钥** 填自己的 Kimi 开放平台（国内）API Key。手机端的人民币余额和桌面的 Kimi Code 订阅额度分别计费。手机和电脑各自保存对话。[下载 APK](https://github.com/ChenLing2345/universal-agent-app/releases/download/v0.2.0/Universal-Agent-App.apk) · [平台说明](https://www.kimi.com/code/docs/#平台对比)

| 分享文档后提问 | 选择本对话的工具 | 查看设备读数 |
| :---: | :---: | :---: |
| <img src="docs/images/android-home.png" width="215" alt="安卓对话主界面"> | <img src="docs/images/android-tools.png" width="215" alt="安卓手机工具目录"> | <img src="docs/images/android-device.png" width="215" alt="本机存储、电量和省电模式"> |

<a id="comparison"></a>
### 和其他安卓 Agent 有什么区别？

**1. 从手边的一份文件开始，后续问题可以排队。** 在电脑上，你可以把周报拖进项目对话，让 Claude Code 改脚本，再看 Git 差异。在手机上，可以从文件管理器把行程单分享到 App，先问「最晚几点到车站？」，接着发「把返程单独列出来」。两端都按顺序处理问题；手机把队列存在本机，系统打断的一轮可以手动重试。手机独立处理自己的文件和对话，无需连接电脑。

**2. 手机上，模型能查到什么，取决于这段对话拿到了什么。** 例如问「这个文件夹里什么最占空间？」时，先用系统选择器选目录。App 在本地统计文件名和大小，列出已统计文件中最大的五项。大目录的扫描有时间和条目上限，达到上限会标明「部分结果」。你点「供本对话查询」，模型才获得这份统计快照；它无法借此继续浏览目录。电量、可用空间和省电模式由另一个开关单独授权，开启后读到的是实时状态。两个授权都能撤回，已发出的消息仍留在原对话。查看统计、跳转系统设置和启用这两个工具都无需 Root 或无障碍服务。[手机工具实现](agent-android/src/main/java/cn/personal/agent/PhoneTools.java) · [安装权限](agent-android/src/main/AndroidManifest.xml)

| 如果你希望助手…… | 可以看哪个项目 |
| --- | --- |
| 在电脑里改项目，在手机上围绕选中的文档、截图或目录报告连续提问 | **通用 Agent App**。目前手机端给模型提供设备状态、最近一次目录统计两种工具。要调整存储或省电选项，可以跳转到系统设置自己操作。 |
| 直接在手机上设闹钟、用日历、调音量，或接入 MCP 工具 | **Gimi** 提供这些设备工具，也支持按需确认敏感调用。其项目说明列出了不同功能需要的权限，包括跨共享存储搜索所需的访问权。[Gimi 项目说明](https://github.com/pony-huang/Gimi/blob/9bf2db7c352d80361bfc0513ab9aea60eb79f487/README.md) |
| 让助手识别屏幕并跨应用操作，或逐个配置工具为允许、询问、拒绝 | **Operit** 提供界面自动化，可按设备和任务选择无障碍、Shizuku 或 Root 等方式。[Operit 项目说明](https://github.com/AAswordman/Operit/blob/7a39941bad80209973c535046a18195c5da9e647/README.md) |

如果关心文件工具本身，可以对照 Material Files 的目录浏览，以及 SD Maid SE 的存储分析和清理流程。本项目只统计所选目录，清理文件仍由用户在系统中操作。[Material Files](https://github.com/zhanghai/MaterialFiles) · [SD Maid SE](https://github.com/d4rken-org/sdmaid-se)

**手机附件范围。** 每次可以发一个不超过 20 MiB 的附件。文本、Markdown、CSV 和 DOCX 最多取前 48,000 个字符；PDF 最多渲染前四页，发送前会显示页数。PDF、照片和截图需选支持图像输入的模型。密钥用 Android Keystore 管理的密钥加密保存。

## 从源码构建

- **Windows 安装器**使用 NSIS 3。安装 NSIS 后，在仓库根目录执行 `makensis packaging/windows/setup.nsi`，输出在 `downloads/`。安装使用的 Python、Qt 和 Pillow 版本、下载地址与哈希都在清单中。[运行库清单](packaging/windows/runtime.json) · [Windows 验证流程](.github/workflows/windows.yml)
- **Ubuntu 安装包**在仓库根目录运行 `./packaging/linux/build-deb.sh` 生成，输出在 `downloads/`。也可直接运行 Python 入口。[桌面源码](kimi-workbench)
- **Android 版**使用 Java 和 Android 系统组件。需要 JDK 11 或更高版本、Android SDK Platform 34、Build Tools 34.0.0，以及 `zip` 和 `openssl`。[手机源码](agent-android/src/main)

```sh
export ANDROID_HOME="$HOME/Android/Sdk"
export SIGNING_DIR="$HOME/.local/share/universal-agent-signing"
./agent-android/build.sh /tmp/agent-build ./Universal-Agent-App.apk
```

首次构建 Android 版会生成签名身份；保留 `SIGNING_DIR` 才能覆盖安装自己的后续版本。发布的 Android APK 沿用 v0.1.0，已在 Android 11 模拟器上验证文件选择、分享、设备读数和设置跳转。模型请求用测试服务检查了附件内容、队列顺序和工具回传；付费开放平台的线上回复与实体手机体验尚待验证。
