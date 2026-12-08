package com.qmedia.classifier;

import android.content.*;
import android.database.Cursor;
import android.database.sqlite.*;
import org.json.*;
import java.util.*;

final class Store extends SQLiteOpenHelper {
    /** Undoable classification batches retained per source folder. */
    static final int MOVE_BATCHES=20;
    Store(Context context) { super(context,"player.db",null,2); }
    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT NOT NULL)");
        db.execSQL("CREATE TABLE trash(id INTEGER PRIMARY KEY AUTOINCREMENT,root TEXT NOT NULL,original TEXT NOT NULL,stored TEXT NOT NULL)");
        createMoves(db);
    }
    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion) {
        if (oldVersion < 2) createMoves(db);
    }
    private static void createMoves(SQLiteDatabase db) {
        // One row per moved file; rows sharing a batch were moved by one genre tap.
        db.execSQL("CREATE TABLE moves(id INTEGER PRIMARY KEY AUTOINCREMENT,root TEXT NOT NULL,batch INTEGER NOT NULL,genre TEXT NOT NULL,original TEXT NOT NULL,stored TEXT NOT NULL)");
    }
    String get(String key,String fallback) {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT v FROM settings WHERE k=?",new String[]{key})) {
            return c.moveToFirst()?c.getString(0):fallback;
        }
    }
    void set(String key,String value) {
        ContentValues v=new ContentValues();v.put("k",key);v.put("v",value);
        getWritableDatabase().insertWithOnConflict("settings",null,v,SQLiteDatabase.CONFLICT_REPLACE);
    }
    void addTrash(String root,Track original,Track stored) throws Exception {
        ContentValues v=new ContentValues();v.put("root",root);v.put("original",original.json().toString());v.put("stored",stored.json().toString());
        getWritableDatabase().insertOrThrow("trash",null,v);
    }
    static final class Deleted {
        final long id; final Track original,stored;
        Deleted(long id,Track original,Track stored) {this.id=id;this.original=original;this.stored=stored;}
    }
    List<Deleted> trash(String root) throws Exception {
        List<Deleted> out=new ArrayList<>();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,original,stored FROM trash WHERE root=? ORDER BY id DESC",new String[]{root})) {
            while(c.moveToNext()) out.add(new Deleted(c.getLong(0),Track.from(new JSONObject(c.getString(1))),Track.from(new JSONObject(c.getString(2)))));
        }
        return out;
    }
    void removeTrash(long id) { getWritableDatabase().delete("trash","id=?",new String[]{Long.toString(id)}); }

    static final class Moved {
        final long id; final String genre; final Track original,stored;
        Moved(long id,String genre,Track original,Track stored) {this.id=id;this.genre=genre;this.original=original;this.stored=stored;}
    }
    void addMove(String root,long batch,String genre,Track original,Track stored) throws Exception {
        ContentValues v=new ContentValues();v.put("root",root);v.put("batch",batch);v.put("genre",genre);
        v.put("original",original.json().toString());v.put("stored",stored.json().toString());
        getWritableDatabase().insertOrThrow("moves",null,v);
    }
    /** Keep the newest batches; older classifications simply become permanent. */
    void pruneMoves(String root) {
        getWritableDatabase().execSQL("DELETE FROM moves WHERE root=? AND batch NOT IN (SELECT DISTINCT batch FROM moves WHERE root=? ORDER BY batch DESC LIMIT "+MOVE_BATCHES+")",new Object[]{root,root});
    }
    /** Files of the most recent classification batch, current track first when present. */
    List<Moved> lastMoves(String root) throws Exception {
        List<Moved> out=new ArrayList<>();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,genre,original,stored FROM moves WHERE root=? AND batch=(SELECT MAX(batch) FROM moves WHERE root=?) ORDER BY id",new String[]{root,root})) {
            while(c.moveToNext()) out.add(new Moved(c.getLong(0),c.getString(1),Track.from(new JSONObject(c.getString(2))),Track.from(new JSONObject(c.getString(3)))));
        }
        return out;
    }
    int moveBatches(String root) {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT COUNT(DISTINCT batch) FROM moves WHERE root=?",new String[]{root})) {
            return c.moveToFirst()?c.getInt(0):0;
        }
    }
    void removeMove(long id) { getWritableDatabase().delete("moves","id=?",new String[]{Long.toString(id)}); }
}
