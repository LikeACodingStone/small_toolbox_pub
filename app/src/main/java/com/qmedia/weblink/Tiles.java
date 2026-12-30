package com.qmedia.weblink;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;

import java.util.Locale;

/** Draws the coloured square of a link, the same for the app and the widget. */
final class Tiles {
    /** The tile colours. White on each of them has a contrast of at least 4.5:1. */
    static final int[] COLORS = {0xFF00698F, 0xFF2E6B34, 0xFF8A4B08, 0xFFB3261E, 0xFF6A4BA3, 0xFF37474F};
    static final String[] COLOR_NAMES = {"Blue", "Green", "Brown", "Red", "Purple", "Grey"};

    private Tiles() {}

    static Bitmap draw(Context context, Link link, int sizeDp) {
        int size = Math.round(sizeDp * context.getResources().getDisplayMetrics().density);
        Bitmap bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(link.color);
        float radius = size * 2 / 7f;
        canvas.drawRoundRect(0, 0, size, size, radius, radius, paint);

        Icons.Icon icon = Icons.find(link.icon);
        if (icon != null) {
            Drawable shape = context.getDrawable(icon.drawable);
            int inset = Math.round(size * 3 / 14f);
            shape.setBounds(inset, inset, size - inset, size - inset);
            shape.draw(canvas);
        } else {
            paint.setColor(Color.WHITE);
            paint.setTypeface(Typeface.DEFAULT_BOLD);
            paint.setTextAlign(Paint.Align.CENTER);
            paint.setTextSize(size * 0.46f);
            canvas.drawText(letter(link.name), size / 2f, size / 2f - (paint.ascent() + paint.descent()) / 2, paint);
        }
        return bitmap;
    }

    private static String letter(String name) {
        String text = name.trim();
        if (text.isEmpty()) return "?";
        return text.substring(0, text.offsetByCodePoints(0, 1)).toUpperCase(Locale.getDefault());
    }
}
