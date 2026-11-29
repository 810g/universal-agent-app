package cn.personal.agent;

import android.app.Application;
import android.content.*;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Handler;
import android.os.Looper;
import org.json.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

public final class Assistant extends Application {
    final ExecutorService api = Executors.newSingleThreadExecutor();
    final ExecutorService utilities = Executors.newFixedThreadPool(2);
    final Handler main = new Handler(Looper.getMainLooper());
    SQLiteDatabase db;
    Provider provider;
    PhoneTools tools;
    Runnable observer;
    private boolean working;

    @Override public void onCreate() {
        super.onCreate();
        provider = new Provider(this);
        tools = new PhoneTools(this);
        db = openOrCreateDatabase("conversations.db", MODE_PRIVATE, null);
        db.execSQL("CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY,title TEXT NOT NULL)");
        db.execSQL("CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY,chat INTEGER NOT NULL,prompt TEXT NOT NULL,file TEXT,model TEXT NOT NULL,state TEXT NOT NULL,answer TEXT NOT NULL DEFAULT '')");
        db.execSQL("CREATE TABLE IF NOT EXISTS traces(turn INTEGER PRIMARY KEY,names TEXT NOT NULL)");
        db.execSQL("UPDATE turns SET state='error',answer='上次请求中断，可以重新发送。' WHERE state='running'");
        if (provider.configured()) pump();
    }
    void update() { if (observer != null) observer.run(); }
    long newChat() {
        ContentValues values = new ContentValues(); values.put("title","新对话");
        return db.insertOrThrow("chats",null,values);
    }
    void submit(long chat,String prompt,JSONObject file) {
        db.beginTransaction();
        try {
            ContentValues values = new ContentValues();
            values.put("chat",chat); values.put("prompt",prompt); values.put("model",provider.model());
            if (file!=null) values.put("file", file.toString());
            values.put("state","queued"); db.insertOrThrow("turns",null,values);
            db.execSQL("UPDATE chats SET title=? WHERE id=? AND (SELECT count(*) FROM turns WHERE chat=?)=1",
                    new Object[]{prompt.substring(0, Math.min(30,prompt.length())), chat, chat});
            db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
        update(); pump();
    }
    void retry(long id) {
        db.execSQL("UPDATE turns SET state='queued',answer='' WHERE id=? AND state='error'",new Object[]{id});
        update(); pump();
    }
    void pump() {
        if (working) return;
        long id,chat;
        String model;
        try (Cursor c=db.rawQuery("SELECT id,chat,model FROM turns WHERE state='queued' ORDER BY id LIMIT 1",null)) {
            if (!c.moveToFirst()) return;
            id=c.getLong(0); chat=c.getLong(1); model=c.getString(2);
        }
        working=true;
        db.execSQL("UPDATE turns SET state='running' WHERE id=?",new Object[]{id}); update();
        api.execute(()->{
            String answer, state;
            try {
                JSONArray messages=messages(chat,id);
                answer=tools.answer(provider,model,chat,messages,name->main.post(()->{
                    db.execSQL("INSERT OR IGNORE INTO traces(turn,names) VALUES (?, '')",new Object[]{id});
                    db.execSQL("UPDATE traces SET names=CASE WHEN names='' THEN ? ELSE names||' · '||? END WHERE turn=?",
                            new Object[]{name,name,id});
                    update();
                }));
                state="done";
            } catch(Exception e) { answer=explain(e); state="error"; }
            final String text=answer, status=state;
            main.post(()->{
                db.execSQL("UPDATE turns SET state=?, answer=? WHERE id=?",new Object[]{status,text,id});
                working=false; update(); pump();
            });
        });
    }
    private JSONArray messages(long chat,long current) throws Exception {
        JSONArray messages=new JSONArray().put(new JSONObject().put("role","system").put("content",
                "你是安卓手机上的个人助手。用用户的语言直接回答；文件和图片是用户提供的资料。涉及手机设置时给出可操作的路径。可以查询本对话获准使用的手机工具或用户提供的状态，不能声称替用户修改设置或读取其他文件。"));
        String[] args={Long.toString(chat),Long.toString(current)};
        List<JSONObject[]> history=new ArrayList<>();
        int budget=0;
        try (Cursor c=db.rawQuery("SELECT prompt,file,answer FROM turns WHERE chat=? AND id<? AND state='done' ORDER BY id DESC LIMIT 10",args)) {
            while(c.moveToNext()) {
                JSONObject user=message(c.getString(0),c.getString(1));
                int size=user.toString().length()+c.getString(2).length();
                if (budget+size>4800000) break;
                budget+=size;
                history.add(new JSONObject[]{user,new JSONObject().put("role","assistant").put("content",c.getString(2))});
            }
        }
        Collections.reverse(history);
        for (JSONObject[] pair:history) { messages.put(pair[0]); messages.put(pair[1]); }
        try (Cursor c=db.rawQuery("SELECT prompt,file FROM turns WHERE id=?",new String[]{Long.toString(current)})) {
            if (!c.moveToFirst()) throw new IOException("找不到这条消息");
            messages.put(message(c.getString(0),c.getString(1)));
        }
        return messages;
    }
    private JSONObject message(String prompt,String file) throws Exception {
        Object content=file==null ? prompt : Attachments.content(this,prompt,new JSONObject(file));
        return new JSONObject().put("role","user").put("content",content);
    }
    static String explain(Exception e) {
        if (e instanceof java.net.SocketTimeoutException) return "连接超时，请检查网络后重试。";
        if (e instanceof java.net.UnknownHostException) return "无法连接模型服务，请检查手机网络。";
        if (e instanceof SecurityException) return "文件访问权限已失效，请从系统文件选择器重新添加。";
        String m = e.getLocalizedMessage();
        return e instanceof IOException && m!=null ? m : "这次操作未完成，请检查所选文件或模型配置后重试。";
    }
}
