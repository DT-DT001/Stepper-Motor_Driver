# WPDU 串口协议 v1

UART0，460800 bps，8N1，无流控。帧为 ASCII，最大 511 字节，行尾 LF。接收端以 `@` 重新同步。数据区除了命令和结果名称，数值都用十进制整数。校验采用 CRC-16/CCITT-FALSE，初值 0xFFFF，多项式 0x1021，不反射，结果不异或。仅计算 `@` 与 `*` 中间的字节，之后写四位十六进制。损坏的命令被丢弃。

```text
@C,1,HELLO,1*CB75
@A,1,OK,HELLO*0CAD
@C,2,SET,0,0,110,400,50,8,20,16,1,1,0,0,0,1,0,3,2,5,0,36,14,1,1,8,12,0,0,0,0,0,0,200,1,1,1,50*E2B6
```

## 命令和应答

命令数据区为 `C,序号,命令[,参数...]`。序号在每次握手后严格递增，范围为 1 至 2147483647。应答为 `A,序号,OK,命令` 或 `A,序号,ERR,错误码`。请同时核对成功应答的序号和命令。除握手外，超时后不要自动重发运动指令。错误码和中文提示见 [model.py](../desktop/model.py)。

| 命令 | 参数与作用 |
| --- | --- |
| HELLO | 参数 1 为协议版本。只能在停机释放时握手，开启遥测并撤销上次配置的运行许可 |
| PING | 无参数，正常无应答。握手后约每 220 ms 发送一次。超过 1.2 秒没收到 PING，会停止、释放、取消会话和运行许可 |
| SET | 停止并释放后按下表传入 36 个参数。固件验证范围和组合，配置 TMC2209 并核对读回值。成功后才可 RUN |
| RUN | 依次为百分之一 rpm、方向 1 或 -1、脉冲数、加减速 rpm/s、保持标记 0 或 1。例 `300,1,160,15,1`。脉冲数 0 表示连续。保持时可以继续下一段 |
| STOP | 无参数，停止并释放。有效帧即处理，无需已建立会话。不会清空累计位置 |
| ZERO | 无参数，在停止释放且编码器有效时请求以下一帧有效读数置零 |
| DIAG | 无参数，额外返回最近的原始读数 `D,SPI四字节十六进制,TMC寄存器十六进制,字节数,UART十六进制`。4 字节一般表示只有回显，12 字节包含 8 字节驱动回复 |
| BYE | 无参数，停机释放、退出会话并停止上报 |

SET 参数的顺序由 [FIELDS](../desktop/model.py) 和 [固件解析](../firmware/main/main.c) 对应。开关用 0 或 1。寄存器原始编码和约束参见 [TMC2209 参数表](tmc2209.md)。

| 序号 | 参数，按顺序 |
| --- | --- |
| 1–7 | address, swap_uart, rsense_mohm, run_ma, hold_pct, hold_delay, powerdown |
| 8–15 | microsteps, interpolate, spreadcycle, pwm_thrs, cool_thrs, sg_thrs, multistep_filt, index_otpw |
| 16–19 | toff, tbl, hstrt, hend |
| 20–26 | pwm_ofs, pwm_grad, pwm_freq, pwm_autograd, pwm_reg, pwm_lim, freewheel |
| 27–31 | semin, semax, seup, sedn, seimin |
| 32–36 | full_steps, reverse_dir, need_sensor, diag_stop, report_hz |

## 混动参数

混动沿用 v1 的 SET 字段。固定 StealthChop 发送 `spreadcycle=0, pwm_thrs=0`，固定 SpreadCycle 发送 `spreadcycle=1, pwm_thrs=0`，混动发送 `spreadcycle=0, pwm_thrs=P`。P 为[换算后的 TPWMTHRS](tmc2209.md#混动模式)。模式下拉框的序号 2 不进入串口协议。

上位机 v1 JSON 的顶层可选字段 `hybrid_rpm` 用于保留用户输入的加速切换转速。导入时校验其与 `config.pwm_thrs` 一致。旧文件缺少该字段时，根据寄存器值推算升速切换点。直接编辑寄存器后，若两位小数的 rpm 无法精确还原寄存器值，则仅保存原码。

## 遥测和 CSV

遥测以 `T` 开头，后续 24 项与 [Sample](../desktop/model.py) 同序。CSV 另外包含 source、angle_deg、position_deg、rpm 和 chopper。驱动就绪且无故障时，chopper 按最近一次 drv_status 的第 30 位记录 StealthChop（1）或 SpreadCycle（0），其余情况留空。上位机检测到遥测停止约 0.95 秒或命令应答超时约 0.9 秒会请求 STOP 和 BYE 并断开。

| 序号 | 字段 | 解释 |
| --- | --- | --- |
| 1 | us | 板端采样时间，开机后的微秒数 |
| 2 | state | 0 释放，1 通电预热，2 发脉冲，3 保持 |
| 3 | fault | 0 正常，1 驱动串口，2 驱动故障，3 编码器，4 DIAG，5 心跳超时，6 定时器 |
| 4 | ready | 1 表示驱动参数已验证。RUN 前还要检查传感器和 DIAG |
| 5–7 | emitted, goal, rate_mhz | 本段已发 STEP 数、目标数、当前命令频率 mHz |
| 8–9 | diag, index | DIAG 电平及本段 INDEX 上升沿数 |
| 10–12 | raw, counts, rpm1000 | 21 位绝对码、有符号相对计数、实测转速 × 1000 |
| 13–17 | valid, tracking, status, crc_errors, errors | 当前帧有效、跨圈参考有效、MT6835 状态位、累计 CRC 错误、所有无效采样数 |
| 18–24 | drv_status, gstat, tstep, sg, mscnt, actual_ma, ifcnt | TMC2209 状态及量化运行电流。实际电流需仪器测量 |

`valid=0` 时忽略该点角度和速度。累计位置还需 `tracking=1`。设备空闲时保留上次运动的已发脉冲数，须结合 state 判断是否正在运行。
