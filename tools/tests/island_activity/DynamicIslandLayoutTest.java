import com.android.systemui.statusbar.phone.DynamicIslandLayout;

public class DynamicIslandLayoutTest {
    private static int checks;
    private static void expect(boolean condition, String name) {
        if (!condition) throw new AssertionError(name);
        checks++;
    }
    public static void main(String[] args) {
        var centered = DynamicIslandLayout.calculate(20, 1060, 400, 680, 500, 580, 8);
        expect(centered.leftWidth() == 372 && centered.gapWidth() == 296 && centered.rightWidth() == 372, "centered island");
        var shifted = DynamicIslandLayout.calculate(20, 1060, 700, 980, 500, 580, 8);
        expect(shifted.leftWidth() == 480 && shifted.gapWidth() == 488 && shifted.rightWidth() == 72, "off-center union with cutout");
        expect(DynamicIslandLayout.calculate(20, 1060, 0, 0, 500, 580, 8) == null, "restore on hidden island");
        expect(DynamicIslandLayout.calculate(20, 1060, 1100, 1200, 500, 580, 8) == null, "ignore island outside status content");
        expect(DynamicIslandLayout.calculate(20, 20, 0, 100, 0, 0, 8) == null, "empty status content");
        var full = DynamicIslandLayout.calculate(20, 1060, -200, 1300, 0, 0, 8);
        expect(full.leftWidth() == 0 && full.rightWidth() == 0 && full.gapWidth() == 1040, "clip bounds to display");
        for (int width : new int[]{320, 720, 1080, 1440, 2400}) {
            for (int offset = -width; offset < 2 * width; offset += 17) {
                for (int islandWidth : new int[]{1, 80, 160, 320, 640}) {
                    var space = DynamicIslandLayout.calculate(0, width, offset, offset + islandWidth, 0, 0, 8);
                    if (space == null) continue;
                    expect(space.leftWidth() >= 0 && space.rightWidth() >= 0 && space.gapWidth() >= 0, "nonnegative allocations");
                    expect(space.leftWidth() + space.gapWidth() + space.rightWidth() == width, "width conservation");
                    expect(space.leftWidth() <= Math.max(0, offset - 8), "left icon exclusion");
                    expect(width - space.rightWidth() >= Math.min(width, offset + islandWidth + 8), "right icon exclusion");
                    var mirror = DynamicIslandLayout.calculate(0, width, width - offset - islandWidth, width - offset, 0, 0, 8);
                    expect(mirror.leftWidth() == space.rightWidth() && mirror.rightWidth() == space.leftWidth(), "mirrored geometry/RTL sides");
                }
            }
        }
        System.out.println("Island geometry: " + checks + " assertions passed");
    }
}
