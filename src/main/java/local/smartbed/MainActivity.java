package local.smartbed;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowInsets;
import android.widget.*;
import java.time.LocalDateTime;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.function.IntConsumer;

public final class MainActivity extends Activity {
    private static final String[] PERMISSIONS = {Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT};
    private static final int INK = 0xff173b36, MUTED = 0xff536962, GREEN = 0xff155850;
    private static final int WHITE = 0xffffffff, MINT = 0xffc9f5dc;
    private String selectedAddress;
    private BleSession session;
    private final List<Button> commands = new ArrayList<>();
    private final ArrayDeque<String> history = new ArrayDeque<>();
    private LinearLayout page, sections;
    private ScrollView scroll;
    private Button connect, refresh, stop, held, debug;
    private TextView state, values, info, details, logText;
    private int section;
    private AlertDialog prompt;

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        if (saved != null) {
            section = saved.getInt("section");
        }
        showRemote();
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable shape(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setCornerRadius(dp(radius));
        background.setColor(color);
        return background;
    }

    private LinearLayout group(LinearLayout parent, int orientation, int top, int color) {
        LinearLayout view = new LinearLayout(this);
        view.setOrientation(orientation);
        view.setGravity(Gravity.CENTER_VERTICAL);
        if (color != 0) view.setBackground(shape(color, 22));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(top);
        parent.addView(view, params);
        return view;
    }

    private TextView label(LinearLayout parent, String title, int size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(title);
        view.setTextSize(size);
        view.setTextColor(color);
        if (bold) view.setTypeface(Typeface.DEFAULT_BOLD);
        view.setPadding(0, dp(4), 0, dp(4));
        parent.addView(view, parent.getOrientation() == LinearLayout.HORIZONTAL
                ? new LinearLayout.LayoutParams(0, -2, 1) : new LinearLayout.LayoutParams(-1, -2));
        return view;
    }

    private Button button(LinearLayout parent, String title, int width, int height,
                          int background, int foreground, Runnable click) {
        Button button = new Button(this);
        button.setText(title);
        button.setTextColor(foreground);
        button.setTextSize(16);
        button.setAllCaps(false);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setStateListAnimator(null);
        button.setPadding(dp(4), 0, dp(4), 0);
        button.setBackground(new android.graphics.drawable.RippleDrawable(
                android.content.res.ColorStateList.valueOf(0x29115950), shape(background, 15), null));
        button.setOnClickListener(view -> click.run());
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(dp(width), dp(height), width == 0 ? 1 : 0);
        if (parent.getChildCount() > 0) params.setMarginStart(dp(6));
        parent.addView(button, params);
        return button;
    }

    private void showRemote() {
        commands.clear();
        session = new BleSession(this, this::render, history);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            var bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        setContentView(root);
        LinearLayout upper = group(root, 1, 0, 0);
        upper.setPadding(dp(16), dp(6), dp(16), 0);

        LinearLayout header = group(upper, 0, 0, 0);
        label(header, "Smartbed", 23, INK, true);
        debug = button(header, "蓝牙日志", 94, 48, 0, GREEN, () -> showSection(section == 3 ? 0 : 3));
        LinearLayout panel = group(upper, 1, 10, GREEN);
        panel.setPadding(dp(14), dp(8), dp(14), dp(8));
        LinearLayout top = group(panel, 0, 0, 0);
        state = label(top, "", 14, WHITE, true);
        connect = button(top, "", 88, 48, MINT, INK, this::connect);
        info = label(panel, "", 13, 0xffd5e8e4, false);

        LinearLayout status = group(upper, 0, 2, 0);
        values = label(status, "", 14, MUTED, false);
        refresh = button(status, "刷新", 62, 48, 0, GREEN, () -> session.query());
        sections = group(upper, 0, 0, 0);
        scroll = new ScrollView(this);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(16), dp(6), dp(16), dp(12));
        scroll.addView(page);
        LinearLayout bottom = group(root, 0, 0, 0);
        bottom.setPadding(dp(16), dp(6), dp(16), dp(8));
        stop = button(bottom, "■   停止运动", 0, 56, 0xfffce0dc, 0xffa02922, () -> {
            held = null;
            session.stop();
        });
        showSection(section);
    }

    private void showSection(int index) {
        section = index;
        commands.clear();
        logText = details = null;
        sections.removeAllViews();
        page.removeAllViews();
        String[] titles = {"姿态", "按摩状态", "闹钟状态"};
        for (int i = 0; i < titles.length; i++) {
            int target = i;
            boolean selected = index == i;
            button(sections, titles[i], 0, 48, selected ? GREEN : WHITE, selected ? WHITE : GREEN,
                    () -> showSection(target)).setSelected(selected);
        }
        debug.setText(index == 3 ? "返回遥控" : "蓝牙日志");
        if (index == 3) {
            LinearLayout row = group(page, 0, 6, 0);
            button(row, "复制日志", 0, 48, MINT, INK, () ->
                    getSystemService(ClipboardManager.class).setPrimaryClip(
                            ClipData.newPlainText("Smartbed", String.join("\n", history))));
            button(row, "清空", 84, 48, WHITE, MUTED, () -> {
                history.clear();
                render();
            });
            note("本次打开期间最近 120 条，最新在上。TX 为发送请求，RX 为设备回包，GATT 0 表示蓝牙写入成功。");
            logText = label(page, "", 13, INK, false);
            logText.setTypeface(Typeface.MONOSPACE);
            logText.setTextIsSelectable(true);
        } else {
            if (index == 0) posture();
            else {
                reports();
                note("已知协议字段可读取；当前硬件能力未经验证，因此不开放按摩、闹钟或自动运动控制。");
            }
        }
        scroll.scrollTo(0, 0);
        render();
    }

    private void note(String text) {
        label(page, text, 14, MUTED, false);
    }

    private void reports() {
        label(page, "设备回报", 17, INK, true);
        LinearLayout panel = group(page, 1, 4, WHITE);
        panel.setPadding(dp(12), dp(8), dp(12), dp(8));
        details = label(panel, "", 15, GREEN, false);
        details.setLineSpacing(dp(4), 1);
    }

    private LinearLayout row(String title) {
        LinearLayout row = group(page, 0, 8, WHITE);
        row.setPadding(dp(8), dp(6), dp(6), dp(6));
        if (!title.isEmpty()) label(row, title, 15, INK, true);
        return row;
    }

    private Button command(LinearLayout row, String title, Runnable action) {
        Button control = button(row, title, 0, 50, 0xffe4f3ed, GREEN, action);
        commands.add(control);
        return control;
    }

    private void choices(String title, String[] names, IntConsumer action) {
        LinearLayout row = row(title);
        for (int i = 0; i < names.length; i++) {
            int value = i;
            command(row, names[i], () -> action.accept(value));
        }
    }

    private void confirm(String title, String message, Runnable action) {
        BleSession current = session;
        prompt = new AlertDialog.Builder(this).setTitle(title).setMessage(message)
                .setNegativeButton("取消", null)
                .setPositiveButton("执行", (dialog, which) -> {
                    if (current == session && session.idle()) action.run();
                }).show();
    }

    private void posture() {
        note("请先清空床体活动范围、准备好实体遥控器；短按需确认后点动 0.3 秒。每次长按最多 3 秒，松手或失焦发送停止。只有已核实的床尾抬高动作开放；其他方向及预设待现场确认。");
        direction(row("床尾"), "↑ 抬高", 4);
        note("待验证（禁用）：床尾降低、床头升降、同步升降、平躺、零重力、止鼾、M1/M2。蓝牙异常时立即使用实体遥控器停止。");
    }

    @SuppressLint("ClickableViewAccessibility")
    private void direction(LinearLayout row, String title, int mask) {
        Button control = command(row, title, () -> confirm("点动 0.3 秒", "请确认床体活动范围安全。",
                () -> session.move(mask, false)));
        control.setOnLongClickListener(view -> {
            if (held == null && session.idle() && hasWindowFocus()) {
                held = control;
                view.getParent().requestDisallowInterceptTouchEvent(true);
                session.move(mask, true);
            }
            return true;
        });
        control.setOnTouchListener((view, event) -> {
            int action = event.getActionMasked();
            boolean outside = event.getX() < 0 || event.getY() < 0
                    || event.getX() >= view.getWidth() || event.getY() >= view.getHeight();
            if (held == control && (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL
                    || action == MotionEvent.ACTION_POINTER_DOWN || outside)) release();
            return false;
        });
    }

    private void release() {
        held = null;
        session.pause();
        render();
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused && held != null) release();
    }

    private boolean permitted() {
        for (String permission : PERMISSIONS)
            if (checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) return false;
        return true;
    }

    @SuppressLint("MissingPermission")
    private void connect() {
        if (session.active) {
            session.disconnect();
            return;
        }
        if (!permitted()) {
            requestPermissions(PERMISSIONS, 1);
            return;
        }
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            info.setText("请先在系统设置中开启蓝牙");
            return;
        }
        session = new BleSession(this, this::render, history);
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint("AA:BB:CC:DD:EE:FF");
        if (selectedAddress != null) input.setText(selectedAddress);
        prompt = new AlertDialog.Builder(this).setTitle("选择自己的智能床")
                .setMessage("填入您自己已确认的智能床蓝牙 MAC 地址。连接后核对设备服务；不会自动发送运动控制。")
                .setView(input).setNegativeButton("取消", null)
                .setPositiveButton("连接", (dialog, which) -> {
                    String address = input.getText().toString().trim().toUpperCase(Locale.ROOT);
                    if (!BluetoothAdapter.checkBluetoothAddress(address)) {
                        Toast.makeText(this, "蓝牙地址格式不正确", Toast.LENGTH_SHORT).show();
                        return;
                    }
                    selectedAddress = address;
                    session.connect(adapter, address);
                }).show();
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request != 1) return;
        if (permitted()) connect();
        else info.setText("连接需要「附近的设备」权限，请在应用设置中允许");
    }

    private void render() {
        state.setText("Smartbed" + "\n" + (session.ready ? "●  已连接" : session.active ? "●  连接中" : "○  未连接"));
        connect.setText(session.ready ? "断开" : session.active ? "取消连接" : "搜索连接");
        values.setText(session.ready ? session.readings() : "暂无设备状态");
        info.setText(session.message);
        if (details != null) details.setText(session.ready ? session.details() : "连接后显示设备回报");
        if (logText != null) logText.setText(history.isEmpty() ? "暂无记录" : String.join("\n", history));
        boolean canLeave = !session.ready || session.idle();
        debug.setEnabled(canLeave);
        for (int index = 0; index < sections.getChildCount(); index++) sections.getChildAt(index).setEnabled(canLeave);
        connect.setEnabled(canLeave);
        for (Button command : commands) {
            command.setEnabled(session.idle() || command == held);
            command.setAlpha(command.isEnabled() ? 1 : 0.53f);
        }
        refresh.setEnabled(session.idle());
        refresh.setAlpha(session.idle() ? 1 : 0.45f);
        stop.setEnabled(session.ready);
        stop.setAlpha(session.ready ? 1 : 0.55f);
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        out.putInt("section", section);
        super.onSaveInstanceState(out);
    }

    @Override protected void onPause() {
        if (prompt != null) prompt.dismiss();
        held = null;
        session.pause();
        super.onPause();
    }

    @Override protected void onStop() {
        session.disconnect();
        super.onStop();
    }
}
