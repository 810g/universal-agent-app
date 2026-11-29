<p align="center"><img src="docs/images/agent.png" width="76" height="76" alt="通用 Agent App 图标"></p>
<h1 align="center">通用 Agent App</h1>
<p align="center">在安卓手机上读一份文档、问一张截图，或查查哪个文件占了空间。</p>
<p align="center"><a href="https://github.com/ChenLing2345/universal-agent-app/raw/refs/tags/v0.1.0/downloads/Universal-Agent-App.apk"><strong>下载 Android v0.1.0</strong></a> · <a href="#手机工具">手机工具</a> · <a href="#linux-桌面端">Linux 桌面端</a> · <a href="#从源码构建">从源码构建</a></p>

| 在手机上提问 | 选择手机工具 | 查看设备读数 |
| :---: | :---: | :---: |
| <img src="docs/images/android-home.png" width="230" alt="安卓对话首页，底部有文件和手机工具入口"> | <img src="docs/images/android-tools.png" width="230" alt="手机工具目录，包含文档、文件夹和设备工具"> | <img src="docs/images/android-device.png" width="230" alt="手机状态页展示可用存储、电量和省电模式"> |

## 在手机上开始

1. 在 **Android 8.0 或更高版本**的手机上下载并打开 APK。电脑可以关机。
2. 想先看看本机信息，可以直接点 **手机工具**。查看电量、分析文件夹、预览文本都可以在本机完成。
3. 要和模型对话，点顶部 **密钥**，输入自己的 **Kimi 开放平台（国内）API Key**。验证成功后可切换模型，点 **余额** 查询账户可用金额。当前安卓版接入 Moonshot 的开放平台接口，和桌面端的 Kimi Code 编程会员分别计费。[平台说明](https://www.kimi.com/code/docs/#平台对比)

**试一个具体的问题。** 从文件管理器把一份行程单分享到应用，输入「我最晚几点要到车站？请指出原文依据」。上一条还在回答时，也可以继续发送，消息会依次执行。对话和队列保存在手机上，系统中断的一轮可手动重试。

## 手机工具

| 入口 | 能做什么 |
| --- | --- |
| **＋ 文件 / 系统分享** | 接收文本、Markdown、CSV、DOCX 正文、图片和 PDF。文本可先在本机预览，发送后可继续追问。 |
| **分析文件夹占用** | 自己选择文件夹，按实际字节数列出其中最大的五个文件。可以把报告加入问题，或允许当前对话以后查询这份快照。 |
| **查看手机状态** | 读取当前电量、可用存储、Android 版本和省电模式。打开本对话的状态工具后，模型可在回答时主动查询最新读数。 |
| **存储 / 省电设置** | 从工具目录直接打开 Android 系统设置，由你决定具体调整。 |

输入框中的 **手机工具** 也是权限入口。可随时关闭本对话的设备状态查询、撤回文件夹统计。撤回会阻止后续工具调用，先前已发送给模型的消息仍在该轮对话中。应用声明的 Android 安装权限只有联网。文件和目录由系统选择器授权，密钥用 Android Keystore 管理的密钥加密保存。

一次发送可附一个不超过 20 MiB 的文件。文本和 DOCX 最多取前 48,000 个字符；PDF 转成页面图片，最多发送前四页，发送前显示页数。PDF、照片和截图需要选择支持图像输入的模型。

## Linux 桌面端

桌面端适合在已有项目里工作。它把消息交给本机 Claude Code，由 Claude Code 请求读写文件和运行命令；项目历史、消息队列和工具确认留在电脑上。安卓端和桌面端各自维护会话。

在 Ubuntu 上安装 Python 依赖；项目终端使用 X11 和 xterm。

```sh
sudo apt install python3-pyqt5 python3-pil python3-xlib xterm git
```

按官方说明安装 Claude Code，并在 CC Switch 中为 Claude 选好 Kimi For Coding。当前启动器从 `~/.local/bin/claude` 调用 CLI。然后在仓库根目录运行：

```sh
/usr/bin/python3 -B kimi-workbench/app.py
```

顶部可选模型、换密钥、看订阅剩余额度；项目文件可以拖入聊天区。按 `Enter` 发送，`Shift+Enter` 换行。[Claude Code 安装](https://code.claude.com/docs/en/setup) · [CC Switch](https://github.com/farion1231/cc-switch) · [Kimi Code 配置](https://www.kimi.com/code/docs/third-party-tools/claude-code.html)

## 从源码构建

[Android 源码](agent-android/src/main) 使用 Java 和 Android 系统组件。构建环境需要 JDK 11 或更高版本、Android SDK Platform 34、Build Tools 34.0.0，以及 `zip` 和 `openssl`。在 Linux 仓库根目录执行：

```sh
export ANDROID_HOME="$HOME/Android/Sdk"
export SIGNING_DIR="$HOME/.local/share/universal-agent-signing"
./agent-android/build.sh /tmp/agent-build ./Universal-Agent-App.apk
```

首次构建会生成自己的签名身份。保留 `SIGNING_DIR` 以便后续版本覆盖安装；自行签名的 APK 与本仓库分发的 APK 属于不同签名。桌面端源码在 [Python 客户端目录](kimi-workbench)。

**v0.1.0 的验证环境**为 Android 11 模拟器。系统文件选择、分享、设备读数和设置跳转使用了真实的 Android 接口。模型请求使用测试服务核对了附件内容、排队顺序和工具调用回传。真机表现和付费开放平台账户的在线回复还需实际验证。

## 值得读的安卓开源项目

| 项目 | 可以从中了解什么 |
| --- | --- |
| [Gimi](https://github.com/pony-huang/Gimi) | 安卓原生个人助手。把模型、设备工具和每段对话的权限组合在一起，也支持日历与闹钟。 |
| [Operit](https://github.com/AAswordman/Operit) | 更完整的安卓 Agent 平台。可参考它如何呈现工具执行过程，以及怎样逐项允许、询问或拒绝。 |
| [Material Files](https://github.com/zhanghai/MaterialFiles) | Android 文件管理和文档提供器，适合了解用户选择的目录如何映射成可访问的文件树。 |
| [SD Maid SE](https://github.com/d4rken-org/sdmaid-se) | 安卓存储分析和重复文件识别。可参考它如何让用户先看清空间占用，再决定怎样处理。 |

这些项目作为设计参考。此仓库的手机版本直接调用 Android API 实现上表中的本机工具。
