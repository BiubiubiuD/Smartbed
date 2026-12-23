package local.smartbed;
import java.util.Arrays;
import java.time.LocalDateTime;
public class ProtocolTest {
    private static void equals(byte[] actual, byte[] expected) {
        if (!Arrays.equals(actual, expected)) throw new AssertionError(Arrays.toString(actual));
    }
    public static void main(String[] args) {
        equals(Protocol.movement(4), new byte[]{5,2,0,0,0,4,0});
        equals(Protocol.BED.stop(), new byte[]{5,2,0,0,0,0,0});
        equals(Protocol.BED.query(), new byte[]{0,(byte)0xb0});
        equals(Protocol.massage(2,3), new byte[]{3,3,2,3,0});
        equals(Protocol.clock(LocalDateTime.of(2026,1,1,12,30,0)), new byte[]{7,4,26,1,1,4,12,30,0});
        Protocol.Readings readings = new Protocol.Readings();
        if (readings.accept(Protocol.BED,new byte[16])) throw new AssertionError("Accepted malformed frame");
        byte[] frame = new byte[17];
        frame[0]=(byte)0xa5; frame[1]=11; frame[2]=14;
        if (!readings.accept(Protocol.BED,frame) || !readings.display().contains("按摩已关")) throw new AssertionError("Parse failure");
        frame[1]=99;
        if (readings.accept(Protocol.BED,frame)) throw new AssertionError("Accepted unknown event");
        System.out.println("Protocol tests passed");
    }
}
