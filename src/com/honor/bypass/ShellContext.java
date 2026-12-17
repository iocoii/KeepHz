package com.honor.bypass;

import android.content.AttributionSource;
import android.content.Context;
import android.content.ContextWrapper;

public class ShellContext extends ContextWrapper {
    public ShellContext(Context base) {
        super(base);
    }

    @Override
    public String getPackageName() {
        return "com.android.shell";
    }

    @Override
    public String getOpPackageName() {
        return "com.android.shell";
    }

    public String getBasePackageName() {
        return "com.android.shell";
    }

    @Override
    public AttributionSource getAttributionSource() {
        return new AttributionSource.Builder(2000).setPackageName("com.android.shell").build();
    }
}
