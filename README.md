# Stepper-Motor_Driver · WPDU 蠕动泵控制系统

[下载 V1.0.0](https://github.com/DT-DT001/Stepper-Motor_Driver/releases/tag/V1.0.0) · [硬件工程](开源文件/工程文件/) · [原理图](开源文件/原理图/SCH_Stepper-Motor_Driver.pdf) · [固件源码](firmware/) · [上位机源码](desktop/) · [CERN-OHL-S-2.0](LICENSES/CERN-OHL-S-2.0.txt)

ESP32-S3 产生 STEP/DIR 脉冲，TMC2209 通过 UART 设置电流和细分，MT6835GT-STD 通过 SPI 实测轴角度。上位机用 Windows 串口通信。**脉冲控制为开环**，编码器用于显示、比较实际位移和判断通信有效性。系统不会自动补发丢失的步数，也没有推算液体体积。

<p align="center">
  <img src="开源文件/演示文件/3D_Drive-Sensor_Board1.png" alt="驱动与传感器板正面" width="40%">
  <img src="开源文件/演示文件/3D_Drive-Sensor_Board2.png" alt="驱动与传感器板背面" width="40%">
</p>

## 文件与下载

| 用途 | 文件 |
| --- | --- |
| Windows x64 上位机 | [WPDU.exe](https://github.com/DT-DT001/Stepper-Motor_Driver/releases/download/V1.0.0/WPDU.exe)，单文件运行，自带模拟模式 |
| TMC2209 调试预设 | [六份 JSON 和对照方法](presets/README.md)，可直接导入 V1.0.0 上位机，分别比较运行电流、滞环和斩波参数 |
| ESP32-S3 固件 | [WPDU-ESP32-S3-V1.0.0.zip](https://github.com/DT-DT001/Stepper-Motor_Driver/releases/download/V1.0.0/WPDU-ESP32-S3-V1.0.0.zip)，含引导程序、分区表、应用和烧录说明 |
| 硬件设计 | [嘉立创 EDA 专业版工程](开源文件/工程文件/ProPrj_Stepper-Motor_Driver.epro2) · [原理图 PDF](开源文件/原理图/SCH_Stepper-Motor_Driver.pdf) · [PCB PDF](开源文件/生产文件/PCB_Drive-Sensor_Board.pdf) |
| 生产资料 | [BOM](开源文件/生产文件/BOM_Drive-Sensor_Board.xlsx) · [Gerber](开源文件/生产文件/Gerber_Drive-Sensor_Board.zip) · [贴片坐标](开源文件/生产文件/PickAndPlace_Drive_Sensor_Board.xlsx) |
| 下载校验 | [SHA256SUMS.txt](https://github.com/DT-DT001/Stepper-Motor_Driver/releases/download/V1.0.0/SHA256SUMS.txt)，Windows 下可用 `Get-FileHash .\WPDU.exe -Algorithm SHA256` 对照 |

## 直接使用

新开发板请先[烧录固件](#烧录固件)。示例使用开发板的 CH343 串口 COM52，使用时请替换为实际端口。

1. 检查泵可以转动，确认电机允许的相电流、驱动模块散热、外设供电和共地。本板 R1、R2 各为 0.11 Ω，在软件里填 **110 mΩ**。导入旧配置后请重新核对。没有供电时不要通过信号线给外设反向供电。
2. 双击 WPDU.exe，选开发板串口，点击「连接设备」。关掉占用同一端口的串口监视器。只看编码器无需使能电机。没有硬件时选择「模拟模式」，其数据只来自软件模型。
3. 在「驱动」和「高级」页确认参数。首次试用的运动初值为 3 rpm、15 rpm/s、160 脉冲、完成后释放。默认 SpreadCycle、每圈 200 整步、16 细分、400 mA RMS，电流档位约 398 mA。机座尺寸 42 mm 不能确定额定电流，请以电机规格为准。
4. 勾选已核对电流和电阻，点击「应用驱动参数」。等待「TMC2209 就绪」和「MT6835 正常」，检查 DIAG 为 0。修改驱动参数后要重新应用。设备不会因连接或导入参数而自动转动。
5. 在「运动」页选择方向、目标转速、加减速、定量脉冲或连续运转，再点击「启动」。**停止按钮或 Esc 会终止脉冲并释放电机**。保持励磁状态可以改方向或行程再启动。先停止并释放才能改驱动参数或重新置零。
6. 「相对置零」重设累计位置，单圈绝对角度不变。波形可选单圈角度、累计角度、实测转速和原始计数。可选 2、5、10、30、60 秒窗口。暂停只冻结图形，采集继续。停止后可导出本次连接最近 60,000 条数据到 CSV。重新连接将清空缓存。
7. 「保存」和「导入」使用本地 JSON 文件，包含驱动和运动参数。配置保存在电脑，开发板重启或重新握手后需要重新应用。

## 混动模式

V1.0.0 支持混动。启动时默认固定 SpreadCycle。若 StealthChop 在 200 rpm 以上噪声明显，可让驱动器在进入该速度区间前切换。

1. 停机并释放电机。在「驱动 → 斩波模式」选「混动模式」，填写「加速切换 / rpm」。预填 150 rpm，按每圈 200 整步估算，加速约 150.10 rpm 转为 SpreadCycle，减速约 139.23 rpm 回到 StealthChop。回切点由芯片迟滞决定。
2. 确认每圈整步数、采样电阻及运行电流，点击「应用驱动参数」。切换速度和运动页的目标转速各自独立。设为 150 rpm 不会启动电机或改变目标速度。保存 JSON 可保留混动参数。
3. 运动时查看右下角的实际斩波模式。选择「实测转速」波形，虚线标出上位机收到模式变化的时刻。驱动状态约每 150 ms 刷新一次，标记可能滞后，短暂变化也可能错过。导出 CSV 后可对照 `chopper` 和 `rpm`。

TMC2209 按 STEP 频率自动切换，软管张力、回弹或失步可能让编码器测得的转速与脉冲折算值有差异。短行程可能在切换前就开始减速。若切换时有冲击，可降低切换转速。详见[阈值换算和限制](docs/tmc2209.md#混动模式)。

如果切入 SpreadCycle 后一直有嘶声，降低切换转速会让这段声音更早出现。可用[斩波参数对照预设](presets/README.md)比较同一转速下的表现。导入会同时替换运动设置和驱动设置，请先核对电流、方向和行程。

已在电机释放时通过 COM52 验证混动和固定模式的参数下发与状态回读。下图为 V1.0.0 的模拟模式设置页。

![混动设置与 110 mΩ 采样电阻](docs/hybrid.png)

以下波形来自模拟模式，演示加速和减速时的两次切换。实机高速噪声改善程度仍需验证。

![模拟转速波形与切换标记](docs/hybrid-demo.png)

## 原型机短测记录

原型机实际使用 110 mΩ，早期测试时软件误填 100 mΩ。按当时写入的电流档位和实际电阻重新计算，软件显示的 398、795 mA 分别对应约 **367、734 mA RMS**，这些都是估计值。旧截图保留当时的配置。V1.0.0 默认使用 110 mΩ，设定相同电流时会选择不同档位。下表仅记录原型机当时的运动结果。

| 条件 | 实机读数 |
| --- | --- |
| 旧设定 400 mA，3 rpm，160 脉冲 | 部分位置接近 18°，换一个滚轮位置时只走约 9.84°，存在失步风险 |
| 旧设定 800 mA，3 rpm，160 脉冲正转 | 使能时轴先对齐约 +1.25°，发脉冲阶段约 +18.24° |
| 保持励磁再反转 160 脉冲 | 发脉冲阶段约 −17.97° |
| 同一轮正反转短测 | 每段 INDEX 计数 2，串口坏帧 0，编码器 CRC 错误 0，最后已停止并释放 |
| 停止发送心跳 | 空闲试验约 1.2 秒后设备取消就绪状态，重新连接读到超时故障，重新配置后恢复 |

**保持时仍有电流**，完成试验请按停止释放。尚未验证长期温升、带液背压、极限速度和每圈排量。不要从一次短测推定长期工作电流。

![COM52 实机正反短转的累计角度波形](docs/test-com52.png)

首次使能可能对齐电角度，释放时滚轮负载也可能使轴回弹。程序显示的累计位置保留这些真实运动。运动页的位移比较以预热末期有效样本为参考，按编码器与电机直连估算。上述正反角度取最后一个零脉冲样本至保持阶段约 0.2 秒后的差值。截图中的累计角度还包含初次对齐动作。

## 接线与运动参数

| 信号 | ESP32-S3 GPIO | 说明 |
| --- | --- | --- |
| TMC2209 DIAG / INDEX | 13 / 10 | 故障输入及 INDEX 上升沿计数 |
| PDN_UART | 12、11 | GPIO12 为 RX，GPIO11 为 TX，外接串联 1 kΩ 电阻后接入同一 PDN。地址 0 已验证 |
| ENN / STEP / DIR | 9 / 3 / 8 | 低电平使能，STEP 上升沿计数。本机正转对应 DIR 低、编码器增加 |
| MT6835 CSN / SCK / MOSI / MISO | 18 / 17 / 16 / 15 | SPI 模式 3，500 kHz |
| 开发板串口 TX0 / RX0 | 43 / 44 | 与板载 CH343 通信，460800 bps，8N1，无流控 |

- 使用与 ESP32-S3 兼容的 3.3 V 逻辑。电机电源和逻辑电源分开核对。复位及下载时应由电路保持 ENN 为高，防止误动作。电机断电后再改线。GPIO3 是启动绑带引脚，外部电路在复位时的电平会影响启动配置。参阅 [乐鑫 ESP32-S3 硬件设计指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/schematic-checklist.html)。
- 本次固件通过 UART0 通信，运行阶段释放 GPIO19/20。ROM 下载模式仍可使用原生 USB，未烧写 eFuse。如需同时启用原生 USB Serial/JTAG，可在 menuconfig 打开 `CONFIG_USJ_ENABLE_USB_SERIAL_JTAG` 后重编译。
- 每圈脉冲数为每圈整步数 × 细分。1.8° 电机配 16 细分时每圈 3200 脉冲，160 个脉冲为 18°。0.9° 电机要改成每圈 400 整步。没有减速比或软管流量校准数据，转速均按电机轴或编码器所测轴表示。
- STEP 频率为目标 rpm × 每圈脉冲数 ÷ 60。支持 0.1 Hz 至 30 kHz，转速输入 0.01 至 3000 rpm，实际取两者交集。软件范围不表示泵能在整个范围可靠运行。定量脉冲数 1 至 2,147,483,647，连续模式协议值为 0。加减速 0 至 6000 rpm/s，0 表示直接使用目标频率。短行程可能在达到目标速度前减速。
- 启动预留约 200 ms 通电对齐。定量运行按每次 STEP 上升沿计数，使用 GPTimer 定时。急停操作立即请求释放，经 USB 和软件传递有延迟，不能代替独立硬件断电。
- 编码器约 1 kHz 采样，约 20 ms 计算一次速度。上报目标 5–100 Hz，默认 50 Hz。驱动状态轮询和系统调度可能使实际刷新率略低，波形和 CSV 使用板端时间。CRC 错误、传感器报警或跨圈参考丢失时不伪造读数。约 10 ms 连续无效会失去跟踪，停稳并恢复后点击相对置零。
- 默认开启编码器失联和 DIAG 停机。DIAG 报警、TMC2209 通信失败、驱动器故障或超时会释放电机并撤销就绪。编码器仍在输出有效角度但电机失步时，不一定触发停机。StallGuard 堵转阈值需在实际负载下标定，默认关闭。

更多说明见 [TMC2209 参数表](docs/tmc2209.md)、[MT6835 读数与报警](docs/mt6835.md) 和 [串口协议](docs/protocol.md)。

## 烧录固件

发布包适用于 ESP32-S3，8 MB Flash、DIO、40 MHz。关闭上位机并确认电机已释放。解压固件 ZIP，在含三个 BIN 的目录运行以下命令，将 COM52 替换成实际串口。该命令会覆盖引导程序、分区表和应用。

```powershell
python -m pip install "esptool>=5,<6"
python -m esptool --chip esp32s3 -p COM52 -b 460800 write-flash --flash-mode dio --flash-size detect --flash-freq 40m 0x0 bootloader.bin 0x8000 partition-table.bin 0x10000 wpdu.bin
```

## 从源码构建

固件使用 ESP-IDF 6.1 和 ESP32-S3，默认 8 MB Flash、DIO、40 MHz。在 ESP-IDF 终端进入项目目录后执行以下命令。

```powershell
Set-Location firmware
idf.py build
idf.py -p COM52 flash
```

上位机使用 Python 3.11+ 和 PySide6，自带 QtSerialPort，无需 pyserial。在普通 PowerShell 从根目录执行以下命令。

```powershell
python -m pip install -r requirements.txt
python run.py
python -m unittest discover -s tests -v
python -m pip install pyinstaller
.\package.ps1
```

测试不打开实机端口。运动测试直接编译 `motion.c`，需要本机 GCC、Clang 或 ESP-IDF 的 RISC-V GCC。可用 `release\WPDU.exe --self-test` 运行纯模拟的打包自检，退出码 0 表示通过。

## 开源许可

项目原创硬件设计、固件、上位机、测试、构建脚本和文档采用 [CERN-OHL-S-2.0 强互惠许可](LICENSES/CERN-OHL-S-2.0.txt)。完整源码及设计文件位于 [DT-DT001/Stepper-Motor_Driver](https://github.com/DT-DT001/Stepper-Motor_Driver)。第三方组件保留各自许可，详见[第三方声明与源码](THIRD_PARTY_NOTICES.md)。
