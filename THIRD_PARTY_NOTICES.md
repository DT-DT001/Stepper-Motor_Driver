# 第三方组件、版权与源码

本页列出 Windows 上位机和 ESP32-S3 固件随附的主要第三方组件。各组件的版权归原作者及贡献者所有，按各自许可证分发。项目的 CERN-OHL-S-2.0 声明不改变这些条款。转发二进制时请一并保留本页和 [第三方许可文本](LICENSES/third-party/)。

## Windows 上位机

| 组件和相应源码 | 版权与许可 |
| --- | --- |
| [CPython 3.14.5](https://github.com/python/cpython/tree/v3.14.5) 解释器及标准库 | Python Software Foundation 及其他贡献者。[PSF 许可、历史许可和随发行版提供的第三方声明](LICENSES/third-party/CPython.txt) |
| [Qt Base 6.10.3](https://download.qt.io/archive/qt/6.10/6.10.3/submodules/qtbase-everywhere-src-6.10.3.zip)、[Qt Serial Port](https://download.qt.io/archive/qt/6.10/6.10.3/submodules/qtserialport-everywhere-src-6.10.3.zip)、[Qt 翻译资源](https://download.qt.io/archive/qt/6.10/6.10.3/submodules/qttranslations-everywhere-src-6.10.3.zip) | The Qt Company Ltd. 及贡献者。Qt Core、Gui、Widgets、Network、SerialPort 与相应平台、图像插件以 [LGPL v3](LICENSES/third-party/LGPL-3.0-only.txt) 提供。另见 [Qt 6.10 第三方声明](https://doc.qt.io/qt-6.10/licenses-used-in-qt.html) |
| [PySide6 和 Shiboken6 6.10.3](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.3-src/pyside-setup-everywhere-src-6.10.3.zip) | The Qt Company Ltd. 及贡献者。本次使用 [LGPL v3](LICENSES/third-party/LGPL-3.0-only.txt)，同时附上其引用的 [GPL v3](LICENSES/third-party/GPL-3.0-only.txt) 全文 |
| [PyInstaller 6.20.0](https://github.com/pyinstaller/pyinstaller/tree/v6.20.0) | PyInstaller Development Team 及其他作者。启动器适用 GPL v2 或后续版本与启动器例外，运行时钩子适用 Apache-2.0。见 [原版许可和例外](LICENSES/third-party/PyInstaller.txt) |
| [OpenSSL 3.0.20](https://github.com/openssl/openssl/tree/openssl-3.0.20) | The OpenSSL Project Authors。随 Python 提供的 libcrypto 和 libssl 适用 [Apache-2.0](LICENSES/third-party/Apache-2.0.txt) |
| Microsoft Visual C++ 及通用 C 运行库 | Microsoft Corporation。适用微软的[运行库再分发条款](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) |

### 替换 Qt 或 Python 绑定

上表提供与构建版本对应的 Qt、PySide6 和 Shiboken6 源码。上位机使用这些库的动态链接版本。你可以修改、替换和重新链接这些库，也可为调试此类修改进行逆向工程。

应用源码见 [desktop](desktop/) 和 [run.py](run.py)。在 Windows 的独立 Python 环境中安装与解释器兼容的 PySide6、Shiboken6 及 Qt 动态库，运行 `python run.py` 即可使用该环境中的库。用修改后的库重新打包时，在同一环境安装 PyInstaller，执行 [package.ps1](package.ps1)。随附的 [构建配置](WPDU.spec) 列出保留的 Qt 模块和插件。运行 `release\WPDU.exe --self-test` 可在模拟模式下检查打包结果。

## ESP32-S3 固件

| 组件和相应源码 | 版权与许可 |
| --- | --- |
| [ESP-IDF v6.1](https://github.com/espressif/esp-idf/tree/v6.1) | Espressif Systems (Shanghai) CO LTD 及贡献者。框架主许可为 [Apache-2.0](LICENSES/third-party/Apache-2.0.txt)，子组件保留各自条款 |
| [FreeRTOS Kernel V10.5.1，ESP-IDF 修改版](https://github.com/espressif/esp-idf/tree/v6.1/components/freertos/FreeRTOS-Kernel) | Copyright (C) 2021 Amazon.com, Inc. or its affiliates. All Rights Reserved. 含 Espressif 的修改。[MIT](LICENSES/third-party/FreeRTOS.txt) |
| [TLSF 内存分配器](https://github.com/espressif/tlsf) | Copyright (c) 2006–2016 Matthew Conte。[BSD-3-Clause](LICENSES/third-party/TLSF.txt) |
| [Picolibc 1.8.10](https://github.com/picolibc/picolibc/tree/1.8.10) | Keith Packard、The Newlib Project 及其他作者。详见[工具链随附的逐文件版权与许可清单](LICENSES/third-party/Picolibc.txt) |
| [Xtensa GCC 运行库](https://github.com/espressif/gcc) | Free Software Foundation 及其他贡献者。相应运行库文件适用 [GPL v3](LICENSES/third-party/GPL-3.0-only.txt) 与 [GCC 运行库例外 3.1](LICENSES/third-party/GCC-exception-3.1.txt) |

固件源文件及默认编译选项见 [firmware](firmware/)。重建时请使用包含子模块的 ESP-IDF 检出版本。上表中发行版附带的许可清单也可能覆盖本次构建未使用的文件。
