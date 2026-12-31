package it.keephz.engine;

import java.lang.reflect.Constructor;
import java.lang.reflect.Method;

public class TestVirtualDisplay {
    public static void main(String[] args) {
        System.out.println("[*] TestVirtualDisplay starting...");
        try {
            Class.forName("android.os.Looper").getMethod("prepare").invoke(null);

            int flags = 2048; // VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP
            if (args.length > 0) {
                flags = Integer.parseInt(args[0]);
            }
            System.out.println("[*] Using flags: " + flags);

            // ImageReader
            Class<?> irClass = Class.forName("android.media.ImageReader");
            Method newInstance = irClass.getMethod("newInstance", int.class, int.class, int.class, int.class);
            // 1 = RGBA_8888
            Object reader = newInstance.invoke(null, 1920, 1080, 1, 2);
            Object surface = irClass.getMethod("getSurface").invoke(reader);

            Class<?> dmClass = Class.forName("android.hardware.display.DisplayManager");
            Constructor<?> dmCtor = dmClass.getDeclaredConstructor(Class.forName("android.content.Context"));
            dmCtor.setAccessible(true);
            Object fakeContext = Class.forName("com.genymobile.scrcpy.FakeContext").getMethod("get").invoke(null);
            Object dmInstance = dmCtor.newInstance(fakeContext);

            Method createVD = dmClass.getMethod("createVirtualDisplay", String.class, int.class, int.class, int.class, Class.forName("android.view.Surface"), int.class);
            Object vd = createVD.invoke(dmInstance, "EncodeVirtualTest", 1920, 1080, 400, surface, flags);
            System.out.println("[+] VirtualDisplay created: " + vd);

            Thread.sleep(5000);
            System.out.println("[*] Releasing VirtualDisplay...");
            vd.getClass().getMethod("release").invoke(vd);
            irClass.getMethod("close").invoke(reader);
            System.out.println("[+] Done!");
        } catch (Throwable t) {
            t.printStackTrace();
        }
    }
}
