package local.smartbed;

import java.time.LocalDateTime;
import java.util.Locale;
import java.util.UUID;

enum Protocol {
    BED("智能床", "Smartbed", "6e40000%d-b5a3-f393-e0a9-e50e24dcca9e", 1);

    final String title, name;
    final UUID service, write, notifyId;

    Protocol(String title, String name, String pattern, int index) {
        this.title = title;
        this.name = name;
        service = UUID.fromString(String.format(Locale.ROOT, pattern, index));
        write = UUID.fromString(String.format(Locale.ROOT, pattern, index + 1));
        notifyId = UUID.fromString(String.format(Locale.ROOT, pattern, index + 2));
    }

    byte[] stop() {
        return movement(0);
    }

    byte[] query() {
        return new byte[]{0, (byte) 0xb0};
    }

    static byte[] movement(int mask) {
        return new byte[]{5, 2, (byte) (mask >>> 24), (byte) (mask >>> 16),
                (byte) (mask >>> 8), (byte) mask, 0};
    }

    static byte[] massage(int group, int level) {
        if (group < 1 || group > 4 || level < 1 || level > (group == 4 ? 4 : 3))
            throw new IllegalArgumentException("按摩档位无效");
        return new byte[]{3, 3, (byte) group, (byte) level, 0};
    }

    static byte[] clock(LocalDateTime time) {
        return new byte[]{7, 4, (byte) (time.getYear() - 2000), (byte) time.getMonthValue(),
                (byte) time.getDayOfMonth(), (byte) (time.getDayOfWeek().getValue() % 7),
                (byte) time.getHour(), (byte) time.getMinute(), (byte) time.getSecond()};
    }

    enum Wake {
        MASSAGE("按摩", 8), FLAT("平躺", 9), ZERO("零重力", 1), ANTI("止鼾", 4), M1("M1", 5), M2("M2", 6);

        final String title;
        final int code;

        Wake(String title, int code) {
            this.title = title;
            this.code = code;
        }
    }

    static byte[] alarm(int hour, int minute, int days, Wake wake) {
        if (hour < 0 || hour > 23 || minute < 0 || minute > 59 || days < 0 || days > 127)
            throw new IllegalArgumentException("闹钟时间或重复日无效");
        return new byte[]{7, 5, (byte) (days == 0 ? 0 : days | 128), (byte) wake.code,
                (byte) hour, (byte) minute, 0, 1, 0};
    }

    static byte[] alarmOff() {
        return new byte[]{7, 5, 0, 0, 0, 0, 0, 0, 0};
    }

    static String repeatText(int days) {
        if (days == 0) return "不重复";
        if (days == 127) return "每天";
        StringBuilder result = new StringBuilder("周");
        for (int day = 1; day <= 7; day++) {
            if ((days & (1 << (day % 7))) != 0) result.append("日一二三四五六".charAt(day % 7));
        }
        return result.toString();
    }

    static final class Readings {
        String first, second;
        private final String[] reports = new String[6];

        String details() {
            StringBuilder text = new StringBuilder();
            for (String line : reports) {
                if (line != null) {
                    if (text.length() > 0) text.append("\n");
                    text.append(line);
                }
            }
            return text.length() == 0 ? "暂无设备回报" : text.toString();
        }

        private static String level(int value) {
            return switch (value) {
                case 0 -> "关";
                case 1 -> "1";
                case 3 -> "2";
                case 6 -> "3";
                default -> "未知";
            };
        }

        boolean accept(Protocol device, byte[] data) {
                if (data.length != 17 || data[0] != (byte) 0xa5 || data[2] != 14) return false;
                if (data[1] == 11) {
                    first = data[7] == 0 && data[8] == 0 ? "按摩已关" : "按摩中";
                    int minutes = data[4] > 4 ? 30 : data[4] > 2 ? 20 : data[4] > 0 ? 10 : 0;
                    reports[0] = first + "    头部 " + level(data[7]) + "    脚部 " + level(data[8])
                            + "\n波形 " + (data[6] > 0 ? data[6] : "—") + "    定时档 " + minutes + " 分钟";
                } else if (data[1] == 12) {
                    second = data[9] == 1 ? String.format(Locale.ROOT, "闹钟 %02d:%02d", data[6], data[7]) : "闹钟已关";
                    String action = "类型 " + data[5];
                    for (Wake wake : Wake.values()) if (data[5] == wake.code) action = wake.title;
                    reports[1] = second + (data[9] == 1 ? "    " + repeatText(data[4] & 127) + "    " + action : "");
                } else return false;
                return true;
        }

        String display() {
            if (first == null) return second == null ? "等待设备回报" : second;
            return second == null ? first : first + " · " + second;
        }
    }
}
