# TMC2209 噪声对照预设

这六份 JSON 可在 [WPDU V1.0.0](https://github.com/DT-DT001/Stepper-Motor_Driver/releases/tag/V1.0.0) 中导入。若想比较切入 SpreadCycle 后的持续嘶声，先看 **180 rpm 组**。若想单独判断运行电流或滞环的影响，选 **150 rpm 组**。只在同一组内比较，保持供电、泵管、负载和听音位置一致。

**导入会替换运动和驱动参数。** 预设按本项目板卡设置，使用 110 mΩ 采样电阻、每圈 200 整步、16 细分、UART 地址 0、TX 11 和 RX 12。每份预设均为定量正转，加减速 30 rpm/s，完成后释放电机，开启 DIAG 和编码器失联停机。每次会转动 **20 或 27 圈**。首次接线请先按[快速入门](../README.md#直接使用)验证方向和小行程。

## 180 rpm 组 · 比较斩波参数

设定电流 400 mA RMS，按寄存器折算约 398 mA。混动加速切换设为 150 rpm，行程 86,400 脉冲（27 圈），约 15 秒。表中四个参数与上位机「高级 → 斩波参数」的顺序一致。

| 文件 | 参数来源 | TOFF | TBL | HSTRT | HEND |
| --- | --- | ---: | ---: | ---: | ---: |
| [180rpm/A.json](180rpm/A.json) | 本组基准 | 2 | 2 | 4 | 0 |
| [180rpm/B.json](180rpm/B.json) | Klipper 的 TMC2209 默认值 | 3 | 2 | 5 | 0 |
| [180rpm/C.json](180rpm/C.json) | Marlin 的 1.8° 电机 12 V 参考值 | 3 | 1 | 0 | 2 |

B 和 C 只借用四项斩波参数。“12 V”是 Marlin 预设的名称，导入不会改变供电电压。Marlin 使用有效值，WPDU 填寄存器原码。以 C 为例，HEND 从 −1 加 3 得到 2，HSTRT 从 1 减 1 得到 0，TBL 取 1。参见 [Klipper 源码](https://github.com/Klipper3d/klipper/blob/master/klippy/extras/tmc2209.py#L76-L81)、[Marlin 2.1.3 预设](https://github.com/MarlinFirmware/Marlin/blob/2.1.3/Marlin/src/feature/tmc_util.h#L30-L42)和[寄存器换算](https://github.com/MarlinFirmware/Marlin/blob/2.1.3/Marlin/src/module/stepper/trinamic.cpp#L787-L805)。

## 150 rpm 组 · 单独改变一项设置

混动加速切换设为 100 rpm，行程 64,000 脉冲（20 圈），约 13 秒。先以 A 为基准，分别比较 B 和 C。三份文件的 TOFF、TBL、HEND 均为 2、2、0。

| 文件 | 设定电流（mA RMS） | 名义电流（mA RMS） | HSTRT | 相对 A 的变化 |
| --- | ---: | ---: | ---: | --- |
| [150rpm/A.json](150rpm/A.json) | 500 | 497 | 5 | 本组基准 |
| [150rpm/B.json](150rpm/B.json) | 490 | 490 | 5 | 只改运行电流 |
| [150rpm/C.json](150rpm/C.json) | 500 | 497 | 4 | 只改滞环起始值 |

按本项目的[电流换算](../docs/tmc2209.md#电流与保持模式)，A 和 C 选择 VSENSE=0、IRUN=8，B 选择 VSENSE=1、IRUN=15。电流档位在应用参数时确定。名义电流是计算值，实际相电流需要测量。

## 导入和比较

1. 点击表中的文件，在 GitHub 文件页选择 **Download raw file** 下载 JSON。不同组的文件同名，建议按转速分目录保存。
2. 停机释放后点击「导入」。核对接线、采样电阻、电机额定电流、方向和行程，确认泵可以完成对应圈数。先用模拟模式查看流程也可以。
3. 核对后点击「应用驱动参数」。确认驱动就绪、编码器正常、DIAG 为 0 后再点击「启动」。导入和应用都不会自动启动。出现明显抖动、停转、报警或异常温升时停止测试。
4. 观察实际斩波模式，分开记录切换瞬间的冲击和匀速约 3 秒内的持续声。停止后可导出 CSV，用 `chopper`、`rpm`、`emitted` 和 `position_deg` 比较模式、转速与位移。释放后的泵管回弹应单独记录。

编码器无法测量声音响度。比较噪声时可在固定位置、相同录音增益下录音。模拟测试只验证导入和控制流程，不能证明哪组更安静，也不能据此推断 500 rpm 下的表现。需要按电机参数计算起始值时，可参考 [ADI 调参指南](https://www.analog.com/en/resources/app-notes/an-001.html) 和 [TMC2209 计算表](https://www.analog.com/media/en/engineering-tools/design-tools/tmc2209_calculations.xlsx)。
