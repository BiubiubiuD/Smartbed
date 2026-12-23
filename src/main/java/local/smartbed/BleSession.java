package local.smartbed;

import android.annotation.SuppressLint;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayDeque;
import java.util.List;
import java.util.UUID;

@SuppressLint("MissingPermission")
final class BleSession extends BluetoothGattCallback {
    private static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");
    private enum Write { QUERY, ALARM, CLOCK, CONTROL, MOVE, STOP }

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Context context;
    private final Protocol device = Protocol.BED;
    private String address;
    private final Runnable changed;
    private final ArrayDeque<String> history;
    private final Protocol.Readings readings = new Protocol.Readings();
    private BluetoothLeScanner scanner;
    private BluetoothGatt link;
    private BluetoothGattCharacteristic output;
    private Write pending;
    private int writeType;
    private boolean moving, stopRequested, closing;
    private byte[] nextAlarm, heldFrame;
    private long endAt;
    private final Runnable repeat = this::repeatMove;
    private final Runnable timeout = () -> close("连接或写入超时，请靠近设备重试");
    private final Runnable brake = this::stop;
    private final Runnable followUp = () -> send(new byte[]{0, (byte) 0xc0}, Write.ALARM);
    private final Runnable missing = () -> status("未收到状态，请重试查询");
    private final Runnable refresh = this::query;
    boolean active, ready;
    String message = "靠近设备，断开其他遥控应用后连接";

    BleSession(Context context, Runnable changed, ArrayDeque<String> history) {
        this.context = context.getApplicationContext();
        this.changed = changed;
        this.history = history;
    }

    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("HH:mm:ss.SSS");

    private void log(String event, byte[] frame) {
        StringBuilder line = new StringBuilder(TIME.format(LocalTime.now())).append(' ')
                .append( "床 ").append(event);
        if (frame != null) {
            String hex = "0123456789ABCDEF";
            for (byte value : frame) line.append(' ').append(hex.charAt((value >> 4) & 15))
                    .append(hex.charAt(value & 15));
        }
        history.addFirst(line.toString());
        if (history.size() > 120) history.removeLast();
    }

    private void status(String text) {
        message = text;
        log(text, null);
        changed.run();
    }

    String readings() {
        return readings.display();
    }

    String details() {
        return readings.details();
    }

    boolean idle() {
        return ready && !moving && !stopRequested && pending == null && !closing;
    }

    private void deadline(int milliseconds) {
        handler.removeCallbacks(timeout);
        handler.postDelayed(timeout, milliseconds);
    }

    void connect(BluetoothAdapter adapter, String selectedAddress) {
        this.address = selectedAddress;
        scanner = adapter.getBluetoothLeScanner();
        if (scanner == null) {
            status("请开启手机蓝牙后重试");
            return;
        }
        active = true;
        status("正在搜索 " + device.name);
        deadline(12000);
        ScanFilter filter = new ScanFilter.Builder().setDeviceAddress(address).build();
        ScanSettings settings = new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build();
        scanner.startScan(List.of(filter), settings, scan);
    }

    private void stopScan() {
        if (scanner != null) {
            try {
                scanner.stopScan(scan);
            } catch (IllegalStateException | SecurityException ignored) {}
            scanner = null;
        }
    }

    private final ScanCallback scan = new ScanCallback() {
        @Override public void onScanFailed(int code) {
            if (scanner != null) close("扫描失败 (" + code + ")，请稍后重试");
        }

        @Override public void onScanResult(int type, ScanResult result) {
            if (scanner == null || !address.equals(result.getDevice().getAddress())) return;
            stopScan();
            status("已发现设备，正在连接 · " + result.getRssi() + " dBm");
            deadline(12000);
            link = result.getDevice().connectGatt(context, false, BleSession.this, BluetoothDevice.TRANSPORT_LE);
            if (link == null) close("无法建立连接");
        }
    };

    @Override public void onConnectionStateChange(BluetoothGatt gatt, int code, int state) {
        handler.post(() -> {
            if (gatt != link) return;
            if (code != BluetoothGatt.GATT_SUCCESS || state == BluetoothProfile.STATE_DISCONNECTED) {
                close("连接已断开 (" + code + ")");
            } else if (state == BluetoothProfile.STATE_CONNECTED && !gatt.discoverServices()) {
                close("无法读取蓝牙服务");
            }
        });
    }

    @Override public void onServicesDiscovered(BluetoothGatt gatt, int code) {
        handler.post(() -> {
            if (gatt != link) return;
            BluetoothGattService service = gatt.getService(device.service);
            if (code != 0 || service == null) {
                close("设备服务不匹配，已断开");
                return;
            }
            output = service.getCharacteristic(device.write);
            BluetoothGattCharacteristic input = service.getCharacteristic(device.notifyId);
            BluetoothGattDescriptor descriptor = input == null ? null : input.getDescriptor(CCCD);
            if (output == null || descriptor == null) {
                close("未找到读写通道");
                return;
            }
            int properties = output.getProperties();
            boolean response = (properties & BluetoothGattCharacteristic.PROPERTY_WRITE) != 0;
            boolean noResponse = (properties & BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE) != 0;
            if (!response && !noResponse) {
                close("设备不支持写入");
                return;
            }
            writeType = noResponse && !response
                    ? BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE : BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT;
            if (!gatt.setCharacteristicNotification(input, true) ||
                    gatt.writeDescriptor(descriptor, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE) != BluetoothStatusCodes.SUCCESS) {
                close("无法订阅设备状态");
            }
        });
    }

    @Override public void onDescriptorWrite(BluetoothGatt gatt, BluetoothGattDescriptor descriptor, int code) {
        handler.post(() -> {
            if (gatt != link) return;
            if (code != 0) {
                close("订阅失败 (" + code + ")");
                return;
            }
            ready = true;
            query();
        });
    }

    @Override public void onCharacteristicChanged(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic, byte[] data) {
        handler.post(() -> {
            if (link != gatt || !ready || !device.notifyId.equals(characteristic.getUuid())) return;
            log("RX", data);
            if (readings.accept(device, data)) {
                handler.removeCallbacks(missing);
                if (!moving && !stopRequested) message = "收到设备状态 · " + TIME.format(LocalTime.now());
            } else log("未解析的回包", null);
            changed.run();
        });
    }

    void query() {
        if (!idle()) return;
        handler.removeCallbacks(refresh);
        handler.removeCallbacks(missing);
        handler.postDelayed(missing, 3500);
        status("正在查询设备状态");
        send(device.query(), Write.QUERY);
    }

    void control(byte[] data) {
        if (!idle()) return;
        cancelQueries();
        status("正在发送指令");
        send(data, Write.CONTROL);
    }

    void setAlarm(byte[] alarm) {
        if (!idle()) return;
        cancelQueries();
        nextAlarm = alarm;
        status("同步床体时间后设置闹钟");
        send(Protocol.clock(LocalDateTime.now()), Write.CLOCK);
    }

    void move(int mask, boolean hold) {
        if (!idle()) return;
        cancelQueries();
        moving = true;
        byte[] frame = Protocol.movement(mask);
        handler.postDelayed(brake, hold ? 3000 : 300);
        if (hold) {
            heldFrame = frame;
            endAt = SystemClock.uptimeMillis() + 3000;
            handler.postDelayed(repeat, 300);
        }
        status(hold ? "升降中，松手即发停止" : "点动中，约 0.3 秒后发送停止");
        send(frame, Write.MOVE);
    }

    private void repeatMove() {
        if (heldFrame == null || !ready) return;
        if (SystemClock.uptimeMillis() >= endAt) {
            stop();
            return;
        }
        if (pending == null) send(heldFrame, Write.MOVE);
        if (ready) handler.postDelayed(repeat, 300);
    }

    private void cancelQueries() {
        handler.removeCallbacks(missing);
        handler.removeCallbacks(followUp);
        handler.removeCallbacks(refresh);
    }

    void stop() {
        if (!ready || pending == Write.STOP || (stopRequested && pending != null)) return;
        cancelQueries();
        handler.removeCallbacks(brake);
        handler.removeCallbacks(repeat);
        nextAlarm = heldFrame = null;
        stopRequested = true;
        if (pending == null) send(device.stop(), Write.STOP);
        else {
            status("等待蓝牙写入结束，优先发送停止");
            deadline(650);
        }
    }

    private void send(byte[] data, Write kind) {
        if (!ready || pending != null || (kind == Write.ALARM && !idle())) return;
        pending = kind;
        deadline(kind == Write.MOVE || kind == Write.STOP ? 900 : 3000);
        log("TX " + kind, data);
        if (link.writeCharacteristic(output, data, writeType) != BluetoothStatusCodes.SUCCESS) {
            close("蓝牙写入失败，已断开");
        } else changed.run();
    }

    @Override public void onCharacteristicWrite(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic, int code) {
        handler.post(() -> {
            if (gatt != link || pending == null) return;
            handler.removeCallbacks(timeout);
            Write finished = pending;
            pending = null;
            log("GATT " + finished + " · " + code, null);
            if ((stopRequested || (moving && code != 0)) && finished != Write.STOP) {
                stop();
                return;
            }
            if (code != 0) {
                close("写入失败 (" + code + ")");
                return;
            }
            switch (finished) {
                case CLOCK -> {
                    byte[] alarm = nextAlarm;
                    nextAlarm = null;
                    if (alarm != null) send(alarm, Write.CONTROL);
                    else status("已取消设置闹钟");
                }
                case STOP -> {
                    moving = stopRequested = false;
                    if (closing) close("已断开");
                    else status("停止指令已发送，请确认设备已停");
                }
                case CONTROL -> {
                    status("指令已发送，请确认实际效果");
                    handler.postDelayed(refresh, 850);
                }
                case QUERY -> {
                    handler.postDelayed(followUp, 420);
                    if (handler.hasCallbacks(missing)) status("查询已发送");
                    else changed.run();
                }
                case ALARM, MOVE -> changed.run();
            }
        });
    }

    void pause() {
        nextAlarm = null;
        if (moving && !stopRequested) stop();
    }

    void disconnect() {
        if (ready && (moving || stopRequested)) {
            closing = true;
            stop();
        } else close("已断开");
    }

    private void close(String reason) {
        handler.removeCallbacksAndMessages(null);
        stopScan();
        if (link != null) {
            if (moving || stopRequested) {
                reason = "停止未确认，请立即使用实体遥控器";
                log("尝试补发停止", device.stop());
                link.writeCharacteristic(output, device.stop(), writeType);
            }
            link.close();
            link = null;
        }
        ready = active = false;
        status(reason);
    }
}
