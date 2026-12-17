package com.honor.bypass;

import android.app.Application;
import android.app.Instrumentation;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioTimestamp;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * Privileged playback-only loopback for a shell-UID app_process.
 *
 * This follows Android 13+ scrcpy's AudioPolicy path.  It deliberately does not
 * use an AudioRecord microphone source and therefore cannot capture ambient
 * sound.  The ActivityThread workarounds are required on Android 16 before
 * AudioPolicy#createAudioRecordSink() can enter RECORDSTATE_RECORDING.
 */
final class PlaybackAudioCapture implements AutoCloseable {
    static final int SAMPLE_RATE = 48000;
    static final int CHANNELS = 2;
    static final int BYTES_PER_FRAME = CHANNELS * 2;

    static final class ReadResult {
        final int size;
        final long presentationTimeUs;
        /** Frames the mixer had already rendered when this block was consumed. */
        final long queueFrames;

        ReadResult(int size, long presentationTimeUs, long queueFrames) {
            this.size = size;
            this.presentationTimeUs = presentationTimeUs;
            this.queueFrames = queueFrames;
        }

        ReadResult(int size, long presentationTimeUs) {
            this(size, presentationTimeUs, 0);
        }
    }

    private final AudioRecord recorder;
    private final Object audioPolicy;
    private final Class<?> audioPolicyClass;
    private final AudioTimestamp timestamp = new AudioTimestamp();
    private long framesRead;
    private long nextPtsUs;
    /** Diagnostic: frames already rendered by the mixer when a block was read. */
    long lastQueueFrames;

    private PlaybackAudioCapture(AudioRecord recorder, Object audioPolicy, Class<?> audioPolicyClass) {
        this.recorder = recorder;
        this.audioPolicy = audioPolicy;
        this.audioPolicyClass = audioPolicyClass;
    }

    static PlaybackAudioCapture create(Context shellContext, int targetUid) throws Exception {
        prepareShellApplication(shellContext);

        AudioFormat format = new AudioFormat.Builder()
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setSampleRate(SAMPLE_RATE)
                .setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                .build();

        Class<?> ruleClass = Class.forName("android.media.audiopolicy.AudioMixingRule");
        Class<?> ruleBuilderClass = Class.forName("android.media.audiopolicy.AudioMixingRule$Builder");
        Object ruleBuilder = ruleBuilderClass.getConstructor().newInstance();
        ruleBuilderClass.getMethod("setTargetMixRole", int.class).invoke(
                ruleBuilder, ruleClass.getField("MIX_ROLE_PLAYERS").getInt(null));

        if (targetUid > 0) {
            int matchUid = ruleClass.getField("RULE_MATCH_UID").getInt(null);
            ruleBuilderClass.getMethod("addMixRule", int.class, Object.class)
                    .invoke(ruleBuilder, matchUid, Integer.valueOf(targetUid));
        } else {
            int matchUsage = ruleClass.getField("RULE_MATCH_ATTRIBUTE_USAGE").getInt(null);
            ruleBuilderClass.getMethod("addMixRule", int.class, Object.class).invoke(
                    ruleBuilder, matchUsage,
                    new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).build());
        }
        Object rule = ruleBuilderClass.getMethod("build").invoke(ruleBuilder);

        Class<?> mixClass = Class.forName("android.media.audiopolicy.AudioMix");
        Class<?> mixBuilderClass = Class.forName("android.media.audiopolicy.AudioMix$Builder");
        Object mixBuilder = mixBuilderClass.getConstructor(ruleClass).newInstance(rule);
        mixBuilderClass.getMethod("setFormat", AudioFormat.class).invoke(mixBuilder, format);
        int route = mixClass.getField("ROUTE_FLAG_LOOP_BACK_RENDER").getInt(null);
        mixBuilderClass.getMethod("setRouteFlags", int.class).invoke(mixBuilder, route);
        Object mix = mixBuilderClass.getMethod("build").invoke(mixBuilder);

        Class<?> policyClass = Class.forName("android.media.audiopolicy.AudioPolicy");
        Class<?> policyBuilderClass = Class.forName("android.media.audiopolicy.AudioPolicy$Builder");
        Object policyBuilder = policyBuilderClass.getConstructor(Context.class).newInstance(shellContext);
        policyBuilderClass.getMethod("addMix", mixClass).invoke(policyBuilder, mix);
        Object policy = policyBuilderClass.getMethod("build").invoke(policyBuilder);

        Method register = AudioManager.class.getDeclaredMethod("registerAudioPolicyStatic", policyClass);
        register.setAccessible(true);
        int result = (Integer) register.invoke(null, policy);
        if (result != 0) {
            throw new IllegalStateException("registerAudioPolicyStatic returned " + result);
        }

        AudioRecord record = null;
        try {
            record = (AudioRecord) policyClass.getMethod("createAudioRecordSink", mixClass)
                    .invoke(policy, mix);
            if (record == null || record.getState() != AudioRecord.STATE_INITIALIZED) {
                throw new IllegalStateException("Playback AudioRecord is not initialized");
            }
            record.startRecording();
            if (record.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) {
                throw new IllegalStateException("Playback AudioRecord did not enter RECORDSTATE_RECORDING");
            }
            return new PlaybackAudioCapture(record, policy, policyClass);
        } catch (Throwable t) {
            if (record != null) {
                try { record.release(); } catch (Throwable ignored) {}
            }
            unregister(policy, policyClass);
            if (t instanceof Exception) throw (Exception) t;
            throw new RuntimeException(t);
        }
    }

    ReadResult read(byte[] buffer) {
        int size = recorder.read(buffer, 0, buffer.length, AudioRecord.READ_BLOCKING);
        if (size <= 0) return new ReadResult(size, 0);

        long firstFrame = framesRead;
        long frameCount = size / BYTES_PER_FRAME;
        framesRead += frameCount;

        long ptsUs = 0;
        if (recorder.getTimestamp(timestamp, AudioTimestamp.TIMEBASE_MONOTONIC) == 0) {
            long timestampFrame = timestamp.framePosition & 0xffffffffL;
            long deltaFrames = timestampFrame - firstFrame;
            // Convert the hardware capture-head timestamp to the first sample
            // returned by this read, removing AudioRecord queue latency.
            lastQueueFrames = deltaFrames;
            if (deltaFrames >= 0 && deltaFrames < SAMPLE_RATE * 2L) {
                ptsUs = timestamp.nanoTime / 1000L - (deltaFrames * 1000000L) / SAMPLE_RATE;
            }
        }
        if (ptsUs <= 0) {
            ptsUs = nextPtsUs > 0 ? nextPtsUs : System.nanoTime() / 1000L;
        }
        if (nextPtsUs > 0 && ptsUs < nextPtsUs - 2000) {
            ptsUs = nextPtsUs;
        }
        nextPtsUs = ptsUs + (frameCount * 1000000L) / SAMPLE_RATE;
        return new ReadResult(size, ptsUs, lastQueueFrames);
    }

    @Override
    public void close() {
        try { recorder.release(); } catch (Throwable ignored) {}
        unregister(audioPolicy, audioPolicyClass);
    }

    private static void unregister(Object policy, Class<?> policyClass) {
        try {
            Method unregister = AudioManager.class.getDeclaredMethod(
                    "unregisterAudioPolicyAsyncStatic", policyClass);
            unregister.setAccessible(true);
            unregister.invoke(null, policy);
        } catch (Throwable ignored) {
            try {
                Method unregister = AudioManager.class.getDeclaredMethod(
                        "unregisterAudioPolicyStatic", policyClass);
                unregister.setAccessible(true);
                unregister.invoke(null, policy);
            } catch (Throwable ignoredAgain) {}
        }
    }

    private static void prepareShellApplication(Context shellContext) throws Exception {
        Class<?> activityThreadClass = Class.forName("android.app.ActivityThread");
        Object activityThread = activityThreadClass.getMethod("currentActivityThread").invoke(null);
        if (activityThread == null) {
            activityThread = activityThreadClass.getMethod("systemMain").invoke(null);
        }

        try {
            Field systemThread = activityThreadClass.getDeclaredField("mSystemThread");
            systemThread.setAccessible(true);
            systemThread.setBoolean(activityThread, true);
        } catch (Throwable ignored) {}

        try {
            Field controllerField = activityThreadClass.getDeclaredField("mConfigurationController");
            controllerField.setAccessible(true);
            if (controllerField.get(activityThread) == null) {
                Class<?> controllerClass = Class.forName("android.app.ConfigurationController");
                Class<?> internalClass = Class.forName("android.app.ActivityThreadInternal");
                Constructor<?> ctor = controllerClass.getDeclaredConstructor(internalClass);
                ctor.setAccessible(true);
                controllerField.set(activityThread, ctor.newInstance(activityThread));
            }
        } catch (Throwable ignored) {}

        Class<?> appBindDataClass = Class.forName("android.app.ActivityThread$AppBindData");
        Constructor<?> appBindCtor = appBindDataClass.getDeclaredConstructor();
        appBindCtor.setAccessible(true);
        Object appBindData = appBindCtor.newInstance();
        ApplicationInfo appInfo = new ApplicationInfo();
        appInfo.packageName = "com.android.shell";
        Field appInfoField = appBindDataClass.getDeclaredField("appInfo");
        appInfoField.setAccessible(true);
        appInfoField.set(appBindData, appInfo);
        Field boundApplication = activityThreadClass.getDeclaredField("mBoundApplication");
        boundApplication.setAccessible(true);
        boundApplication.set(activityThread, appBindData);

        Application application = Instrumentation.newApplication(Application.class, shellContext);
        Field initialApplication = activityThreadClass.getDeclaredField("mInitialApplication");
        initialApplication.setAccessible(true);
        initialApplication.set(activityThread, application);
    }
}
