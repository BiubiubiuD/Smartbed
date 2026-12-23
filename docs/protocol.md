# Smartbed BLE 协议范围

基于 SmartBed 2.4.2 / CB1221 / CB24 的已知帧格式。GATT 使用标准形式的 NUS UUID；协议实现见 Protocol.java。连接后先只读查询状态。以下数据属于协议能力描述，不代表具体设备均有对应硬件。

- 运动：7 字节帧，前缀 05 02，随后 32 位大端掩码和 00 结尾；掩码为零表示停止。
- 已验证的床尾向上、停止命令分别对应掩码 4 和 0。其他已知掩码见原协议参考，未验证，界面禁用。
- 只读状态：按摩查询及闹钟查询。17 字节回报包含状态字段；按摩状态为零不证明实际安装按摩电机。未知帧不作为有效回报。
- 其他已知协议：按摩强度、重复周期、唤醒动作、时间同步。编码保留在源码供审查；Android 验证版不开放这类写入。HA 独立集成 v0.2.0 提供确认后的手动操作，详见 HA 文档；姿态类定时唤醒不开放。
- 实机参考仅限先前测试摘要，发布包不含用户数据。

社区协议资料：[ha-adjustable-bed SmartBed 文档](https://github.com/kristofferR/ha-adjustable-bed/blob/main/docs/beds/smartbed.md)。本项目不复制该社区项目源码。

## 指令索引（除床尾抬高与停止外，仅为已知协议，待实机逐项验证）

| 操作 | 帧/参数 |
|---|---|
| 床头抬高、降低 | movement(1), movement(2) |
| 床尾抬高、降低 | movement(4), movement(8) |
| 同步抬高、降低 | movement(5), movement(10) |
| 停止 | movement(0) |
| 平躺 | movement(0x08000000) |
| 零重力 | movement(0x1000) |
| 止鼾 | movement(0x8000) |
| 记忆 M1、M2 | movement(0x10000), movement(0x40000) |
| 按摩切换 | movement(0x100) |
| 按摩整体档位 | movement(0x80000 << 档位索引[0..2]) |
| 按摩强度分区、定时和波形 | massage(group, level)：定时1，头部2，脚部3，波形4 |
| 只读按摩状态查询 | 00 B0 |
| 只读闹钟状态查询 | 00 C0 |
| 时间同步与闹钟轮询 | 见 Protocol.clock、alarm、alarmOff 编码函数 |

运行协议合成测试：`tests/run_protocol.sh`。
