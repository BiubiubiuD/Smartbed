# Smartbed 自定义 HA 集成（只读初版 0.1.0）

独立于 Android App 安装；不运行服务器、不需要互联网控制，不要求小爱音箱。使用 Home Assistant 自带 Bluetooth 集成与 bleak-retry-connector；后者由 HA Bluetooth 管理依赖版本，不额外锁定。

## 安装

1. 将本仓库的 `custom_components/smartbed` 文件夹拷贝到 HA 配置目录的 `custom_components/` 下；确认最终路径为 `/config/custom_components/smartbed/manifest.json`。
2. 重启 HA，确认 Bluetooth 集成已启用。近距离可使用 HA 主机的蓝牙；远距离可使用已配置的 ESPHome Bluetooth Proxy（需要主动连接支持，而非仅广播）。
3. 在设置 → 设备和服务添加 Smartbed BLE（也可能自动发现）。从已发现的 Smartbed 设备中选择自己的设备地址并确认；不会根据广播名称自动连接，也没有硬编码地址。
4. 独占蓝牙连接的原 App 暂时退出；接入后约每分钟查询一次。观察实体值，不需尝试任何运动。

## 实体
- 按摩头部、脚部协议状态码（诊断字段，并非按摩能力证据）。
- 闹钟开关回报、闹钟时间回报（诊断字段，不提供设置功能）。
- 某字段没有有效新数据时显示不可用，而非 0 或旧值。一次查询可能只收到其中一种回包，未收到字段不会沿用上次数据；整次失败则所有实体不可用。

每次通过 HA 的 `async_ble_device_from_address(connectable=True)` 获取 BLEDevice，连接后核验 GATT service 与 characteristic，订阅通知，仅发送两个固定查询帧，结束释放连接和通知。未确认的协议字段不作为实物能力。本版不提供任何 motor、massage、alarm 设置服务，不开放原始写入 API；实际活动依旧使用实体遥控器。

## 验收

- 真实 HA 和 ESPHome 代理尚未在开发环境验证；目标建议 HA 2026.1 或更高，初次在有权限的本地测试环境安装。
- 观察两次以上轮询是否成功；退出官方 App 后若仍不可用，检查 BLE 接收范围、可用主动连接槽和广播名称。让设备离开范围后，在下一轮查询检查实体是否不可用；恢复后应自动刷新。
- 检查诊断值：按摩码为 0 不可解释为床装有按摩电机；闹钟关时闹钟时间可显示不可用。
- 卸载集成，无后续查询；不要用无人值守运动测试。

离线合成测试：`python3 -m unittest discover -s tests -p 'test_smartbed_ha.py'`。

参考：[Home Assistant Bluetooth 开发指南](https://developers.home-assistant.io/docs/core/integration/bluetooth/)、[BLE retry connector](https://github.com/Bluetooth-Devices/bleak-retry-connector)。本实现独立编写，只复用仓库已记录的协议事实。
