# Smartbed

智能床独立本地 Android 遥控器。源自自有设备验证项目 NearHome 的床控制实现；不依赖云、HA 或厂商 App，也不包含个人设备地址。

## 使用与安全
Android 13+。启动后授予附近设备权限，输入**自己已确认的**蓝牙 MAC 地址进行连接；仅连接服务匹配的设备，不自动执行动作。首版仅开放此前已验证的床尾抬高与停止，短按确认后发送 0.3 秒点动，长按松手、失焦或最多 3 秒发送停止。无线通信的停止命令可能失败，请在现场清空运动范围并始终准备实体遥控器；不得无人值守运行。其他方向、预设、按摩和闹钟控制均待实机确认，默认禁用。状态查询不等同于硬件能力已确认。

## 构建
使用 JDK 17、Gradle、Android SDK 35：

```sh
gradle assembleDebug
```

APK 默认位于 `build/outputs/apk/debug/`。Debug 签名仅用于测试，不应作为长期发布签名。

## 协议
参见 [docs/protocol.md](docs/protocol.md)。所有测试只使用合成数据，无家庭地址、原始抓包日志或签名私钥。

## Home Assistant 自定义集成

Smartbed BLE v0.2.0 集成位于 `custom_components/smartbed`：独立于 Android App，默认只读诊断；运动、按摩、闹钟须现场逐项确认并开启，动作仅针对一次手动授权。无线 STOP 无法保证，禁止无人值守运动。安装说明、控制限制与待实测事项见 [HA 集成说明](docs/home-assistant.md)。
