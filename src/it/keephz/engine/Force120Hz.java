package it.keephz.engine;

import java.lang.reflect.Constructor;
import java.lang.reflect.Method;

public class Force120Hz {
    public static void main(String[] args) {
        System.out.println("[*] Force120Hz tool starting...");
        try {
            float targetFps = 120.0f;
            if (args.length > 0) {
                targetFps = Float.parseFloat(args[0]);
            }
            System.out.println("[*] Target refresh rate: " + targetFps + " Hz");

            Class<?> scClass = Class.forName("android.view.SurfaceControl");
            Method getPhysicalDisplayTokenMethod = scClass.getMethod("getPhysicalDisplayToken", long.class);
            long physicalDisplayId = 4630947251269534339L;
            Object token = getPhysicalDisplayTokenMethod.invoke(null, physicalDisplayId);
            if (token == null) {
                Method getInternalToken = scClass.getMethod("getInternalDisplayToken");
                token = getInternalToken.invoke(null);
            }
            System.out.println("[*] Physical display token: " + token);

            if (token != null) {
                Class<?> specsClass = Class.forName("android.view.SurfaceControl$DesiredDisplayModeSpecs");
                Class<?> rangesClass = Class.forName("android.view.SurfaceControl$RefreshRateRanges");
                Class<?> rangeClass = Class.forName("android.view.SurfaceControl$RefreshRateRange");

                Constructor<?> rangeCtor = rangeClass.getConstructor(float.class, float.class);
                Object physicalRange = rangeCtor.newInstance(targetFps, targetFps);
                Object renderRange = rangeCtor.newInstance(targetFps, targetFps);

                Constructor<?> rangesCtor = rangesClass.getConstructor(rangeClass, rangeClass);
                Object primaryRanges = rangesCtor.newInstance(physicalRange, renderRange);
                Object appRequestRanges = rangesCtor.newInstance(physicalRange, renderRange);

                // Mode ID in SurfaceFlinger: 2 is 120Hz, 1 is 144Hz, 0 is 60Hz, 3 is 90Hz
                int sfModeId = (targetFps == 144.0f) ? 1 : ((targetFps == 120.0f) ? 2 : ((targetFps == 90.0f) ? 3 : 0));

                Constructor<?> specsCtor = specsClass.getConstructor(int.class, boolean.class, rangesClass, rangesClass, Class.forName("android.view.SurfaceControl$IdleScreenRefreshRateConfig"));
                Object specs = specsCtor.newInstance(sfModeId, false, primaryRanges, appRequestRanges, null);

                Method setSpecsMethod = scClass.getMethod("setDesiredDisplayModeSpecs", Class.forName("android.os.IBinder"), specsClass);
                boolean success = (boolean) setSpecsMethod.invoke(null, token, specs);
                System.out.println("[+] SurfaceControl.setDesiredDisplayModeSpecs(" + targetFps + "Hz, mode=" + sfModeId + ") -> result: " + success);
            }
        } catch (Throwable t) {
            t.printStackTrace();
        }
    }
}
