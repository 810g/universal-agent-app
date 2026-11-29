package cn.personal.agent;

import android.app.*;
import android.os.*;
import android.content.*;
import android.database.Cursor;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.provider.Settings;
import android.text.*;
import android.text.format.Formatter;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import org.json.*;
import java.io.File;
import java.util.*;

public final class MainActivity extends Activity {
    private static final int BASE=0xff131917, CARD=0xff202925, PANEL=0xff2b3730, INK=0xffedf3ed,
            MUTED=0xffb7c6bb, GREEN=0xffa3e3c2, DARK=0xff143826;
    private Assistant assistant;
    private SharedPreferences prefs;
    private long chat;
    private boolean restoring, importing;
    private JSONObject attachment;
    private LinearLayout root, thread;
    private ScrollView scroll;
    private EditText input;
    private Button modelBtn, balanceBtn, fileBtn;
    private TextView attachmentLine;
    private final Runnable observer=this::render;
    private List<String> models=Collections.emptyList();

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        assistant=(Assistant)getApplication(); prefs=getSharedPreferences("ui",MODE_PRIVATE);
        chat=prefs.getLong("current",0);
        if (chat==0) chat=assistant.newChat();
        prefs.edit().putLong("current",chat).apply();
        root=column(); root.setPadding(dp(16),dp(6),dp(16),dp(8)); root.setBackgroundColor(BASE);
        setContentView(root);
        LinearLayout header=row();
        TextView brand=label("通用 Agent App",21,INK); strong(brand);
        header.addView(brand,flex()); header.addView(button("对话",v->conversations()));
        root.addView(header);
        LinearLayout tools=row();
        modelBtn=button("",v->chooseModel()); modelBtn.setSingleLine(true); modelBtn.setEllipsize(TextUtils.TruncateAt.END);
        tools.addView(modelBtn,flex());
        tools.addView(button("密钥",v->editKey()));
        balanceBtn=button("余额",v->balance()); tools.addView(balanceBtn); root.addView(tools);
        scroll=new ScrollView(this); scroll.setFillViewport(true);
        thread=column(); thread.setPadding(0,dp(12),0,dp(12)); scroll.addView(thread);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout compose=column(); compose.setPadding(dp(10),dp(6),dp(10),dp(6));
        compose.setBackground(shape(CARD,18)); root.addView(compose);
        attachmentLine=label("",13,GREEN); attachmentLine.setMinHeight(dp(44)); attachmentLine.setGravity(Gravity.CENTER_VERTICAL);
        attachmentLine.setOnClickListener(v->attachmentMenu()); compose.addView(attachmentLine);
        input=new EditText(this); input.setTextColor(INK); input.setHintTextColor(MUTED);
        input.setTextSize(16); input.setSingleLine(false); input.setMaxLines(5); input.setMinLines(1);
        input.setHint("提问，或添加手机里的文件"); input.setBackgroundColor(CARD);
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        input.setImeOptions(EditorInfo.IME_ACTION_SEND|EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        input.setOnEditorActionListener((v,action,e)->{
            if (action==EditorInfo.IME_ACTION_SEND) { send(); return true; } return false;
        });
        input.setOnKeyListener((v,key,event)->{
            if ((key==KeyEvent.KEYCODE_ENTER || key==KeyEvent.KEYCODE_NUMPAD_ENTER) && !event.isShiftPressed()
                    && android.view.inputmethod.BaseInputConnection.getComposingSpanStart(input.getText())<0) {
                if (event.getAction()==KeyEvent.ACTION_DOWN && event.getRepeatCount()==0) send(); return true;
            } return false;
        });
        compose.addView(input);
        LinearLayout actions=row(); fileBtn=button("＋ 文件",v->pick()); actions.addView(fileBtn);
        actions.addView(button("手机工具",v->toolbox()));
        actions.addView(new Space(this),flex());
        Button send=button("发送",v->send()); send.setBackground(shape(GREEN,12)); send.setTextColor(DARK); actions.addView(send);
        compose.addView(actions);
        input.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int st,int n,int a){}
            public void onTextChanged(CharSequence s,int st,int before,int count){ if (!restoring) saveDraft(); }
            public void afterTextChanged(Editable e){}
        });
        root.setFocusableInTouchMode(true); root.requestFocus();
        restore(); render();
        if(state==null) shared(getIntent());
    }
    @Override protected void onNewIntent(Intent i){ super.onNewIntent(i); setIntent(i); shared(i); }
    @Override protected void onStart(){ super.onStart(); assistant.observer=observer; restore(); render(); }
    @Override protected void onStop(){ if(assistant.observer==observer) assistant.observer=null; super.onStop(); }
    private boolean alive(){return !isFinishing()&&!isDestroyed();}
    private int dp(int v){ return Math.round(getResources().getDisplayMetrics().density*v); }
    private LinearLayout column(){LinearLayout l=new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l;}
    private LinearLayout row(){LinearLayout l=new LinearLayout(this); l.setGravity(Gravity.CENTER_VERTICAL); return l;}
    private LinearLayout.LayoutParams flex(){return new LinearLayout.LayoutParams(0,-2,1);}
    private GradientDrawable shape(int color,int r){GradientDrawable d=new GradientDrawable(); d.setColor(color); d.setCornerRadius(dp(r)); return d;}
    private TextView label(String value,int size,int color){TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(color);t.setIncludeFontPadding(true);return t;}
    private void strong(TextView text){text.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));}
    private Button button(String name,View.OnClickListener handler){
        Button b=new Button(this,null,android.R.attr.borderlessButtonStyle);
        b.setText(name);b.setTextSize(14);b.setTextColor(GREEN);b.setAllCaps(false);b.setMinWidth(dp(48));
        b.setMinimumWidth(dp(48));b.setMinimumHeight(dp(48));b.setPadding(dp(8),0,dp(8),0);b.setOnClickListener(handler);
        return b;
    }
    private void tell(String message){if(alive())new AlertDialog.Builder(this).setMessage(message).setPositiveButton("知道了",null).show();}
    private void toast(String msg){if(alive())Toast.makeText(this,msg,Toast.LENGTH_SHORT).show();}
    private void saveDraft(){
        prefs.edit().putString("text"+chat,input.getText().toString())
            .putString("file"+chat,attachment==null?"":attachment.toString()).apply();
    }
    private void restore(){
        restoring=true;
        String text=prefs.getString("text"+chat,"");
        if(!text.contentEquals(input.getText())){ input.setText(text); input.setSelection(input.length()); }
        String file=prefs.getString("file"+chat,""); attachment=null;
        try{ if(!file.isEmpty()) attachment=new JSONObject(file); }catch(JSONException ignored){}
        restoring=false; showAttachment();
    }
    private void showAttachment(){
        attachmentLine.setVisibility(attachment==null?View.GONE:View.VISIBLE);
        if(attachment!=null) attachmentLine.setText(attachment.optString("name")+" · "+attachment.optString("detail")+"  ▾");
        fileBtn.setText(importing?"读取中…":"＋ 文件"); fileBtn.setEnabled(!importing);
    }
    private void attachmentMenu(){if(attachment!=null)new AlertDialog.Builder(this).setTitle(attachment.optString("name"))
        .setMessage(attachment.optString("detail")+"。点发送后，所示范围的内容将交给当前模型。"
                +(attachment.optString("preview").isEmpty()?"":"\n\n正文预览\n"+attachment.optString("preview")))
        .setNegativeButton("返回",null).setPositiveButton("移除附件",(d,w)->{discardDraftFile();saveDraft();showAttachment();}).show();}
    private void discardDraftFile(){ if(attachment!=null)new File(getFilesDir(),attachment.optString("id")).delete(); attachment=null; }
    private void pick(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        startActivityForResult(i,1);
    }
    @Override protected void onActivityResult(int req,int res,Intent i){
        super.onActivityResult(req,res,i);
        if(res!=RESULT_OK || i==null || i.getData()==null)return;
        if(req==1)attach(i.getData());
        if(req==2)scanFolder(i.getData());
    }
    private void shared(Intent i){
        if(i==null || !Intent.ACTION_SEND.equals(i.getAction()))return;
        Uri uri=i.getParcelableExtra(Intent.EXTRA_STREAM);
        if(uri!=null){attach(uri);return;}
        CharSequence txt=i.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if(txt!=null) input.append((input.length()==0?"":"\n")+txt);
    }
    private void attach(Uri uri){
        if(importing){toast("正在读取上一个附件");return;}
        if(attachment!=null){
            new AlertDialog.Builder(this).setTitle("替换当前附件？").setMessage(attachment.optString("name"))
                .setNegativeButton("保留",null).setPositiveButton("替换",(d,w)->loadFile(uri)).show();
        }else loadFile(uri);
    }
    private void loadFile(Uri uri){
        importing=true; showAttachment(); long target=chat;
        assistant.utilities.execute(()->{
            try {
                JSONObject file=Attachments.open(this,uri);
                assistant.main.post(()->{
                    String old=prefs.getString("file"+target,"");
                    try{if(!old.isEmpty())new File(getFilesDir(),new JSONObject(old).getString("id")).delete();}catch(Exception ignored){}
                    prefs.edit().putString("file"+target,file.toString()).apply();
                    importing=false;
                    if(alive()){ if(target==chat)restore(); showAttachment(); }
                    if(assistant.observer!=null && assistant.observer!=observer)assistant.update();
                });
            }catch(Exception e){assistant.main.post(()->{importing=false;if(alive()){showAttachment();tell(Assistant.explain(e));}});}
        });
    }
    private void send(){
        if(importing){toast("请等待附件读取完成");return;}
        if(!assistant.provider.configured()){editKey();return;}
        String q=input.getText().toString().trim(); if(q.isEmpty()&&attachment==null)return;
        if(q.isEmpty())q="请帮我看一下这份附件，并总结重点。";
        if(q.length()>48000){tell("单条问题最多 48000 字，可以拆分发送。");return;}
        assistant.submit(chat,q,attachment);
        attachment=null; input.setText(""); saveDraft();showAttachment();
    }
    private void switchChat(long id){saveDraft();chat=id;prefs.edit().putLong("current",id).apply();restore();render();}
    private void conversations(){
        ArrayList<Long> ids=new ArrayList<>();ArrayList<String> names=new ArrayList<>();names.add("＋ 新对话");
        try(Cursor c=assistant.db.rawQuery("SELECT id,title FROM chats ORDER BY id DESC",null)){
            while(c.moveToNext()){ids.add(c.getLong(0));names.add((c.getLong(0)==chat?"●  ":"")+c.getString(1));}
        }
        new AlertDialog.Builder(this).setTitle("对话").setItems(names.toArray(new String[0]),(d,i)->
            switchChat(i==0?assistant.newChat():ids.get(i-1))).show();
    }
    private void render(){
        if(!alive() || thread==null)return;
        modelBtn.setText("模型 · "+(assistant.provider.configured()?assistant.provider.model():"选择"));
        restore();
        int oldY=scroll.getScrollY();
        boolean bottom=thread.getHeight()-scroll.getHeight()-oldY<dp(80);
        thread.removeAllViews();
        try(Cursor c=assistant.db.rawQuery("SELECT * FROM (SELECT id,prompt,file,state,answer,model,(SELECT names FROM traces WHERE turn=turns.id) FROM turns WHERE chat=? ORDER BY id DESC LIMIT 100) ORDER BY id",new String[]{Long.toString(chat)})){
            if(c.getCount()==0){
                thread.setGravity(Gravity.CENTER_VERTICAL);
                TextView hi=label("有什么想问？",28,INK);strong(hi);thread.addView(hi);
                actionCard("读一份手机文件","选择文档、图片或截图",v->pick());
                actionCard("看看手机状态","查看存储和电量，获取设置建议",v->device());return;
            }
            thread.setGravity(Gravity.TOP);
            while(c.moveToNext()){
                String question=c.getString(1);
                try{ if(!c.isNull(2))question+="\n附件 · "+new JSONObject(c.getString(2)).optString("name"); }catch(JSONException ignored){}
                message("我",question,true);String st=c.getString(3);
                String ans="queued".equals(st)?"已排队":("running".equals(st)?"正在回答…":c.getString(4));
                message(c.getString(5)+(c.isNull(6)?"":"  ·  工具："+c.getString(6)),ans,false);
                if("error".equals(st)){long id=c.getLong(0);thread.addView(button("重新发送",v->assistant.retry(id)));}
            }
        }
        scroll.post(()->scroll.scrollTo(0,bottom?thread.getHeight():oldY));
    }
    private void actionCard(String title,String detail,View.OnClickListener click){
        LinearLayout box=column();box.setPadding(dp(16),dp(12),dp(16),dp(12));box.setBackground(shape(CARD,14));
        TextView titleView=label(title,17,INK);strong(titleView);box.addView(titleView);
        box.addView(label(detail,14,MUTED));box.setOnClickListener(click);box.setFocusable(true);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.topMargin=dp(12);thread.addView(box,lp);
    }
    private void message(String who,String value,boolean mine){
        LinearLayout box=column();int pad=dp(12);box.setPadding(pad,dp(8),pad,pad);
        if(mine)box.setBackground(shape(PANEL,14));
        box.addView(label(who,12,mine?GREEN:MUTED));
        TextView text=label(value,16,INK);text.setTextIsSelectable(true);text.setLineSpacing(dp(3),1);
        box.addView(text);LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(8);
        if(mine)lp.leftMargin=dp(30);thread.addView(box,lp);
    }
    private void editKey(){
        LinearLayout form=column();form.setPadding(dp(22),dp(12),dp(22),0);
        TextView note=label("输入 Kimi 开放平台密钥。问题和选中的附件会在发送时交给该平台。",14,MUTED);
        EditText field=new EditText(this);
        field.setSingleLine(true);field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        field.setHint("开放平台 API Key");field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        form.addView(note);form.addView(field);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("模型账户").setView(form)
                .setPositiveButton("验证并保存",null).setNegativeButton("取消",null).create();
        dialog.show();
        dialog.getButton(-1).setOnClickListener(v->{
            String key=field.getText().toString().trim();
            if(key.isEmpty()){field.setError("请输入密钥");return;}
            if(key.startsWith("sk-kimi-")){field.setError("此处需要开放平台密钥，编程会员密钥使用另一套接口");return;}
            field.setEnabled(false);dialog.getButton(-1).setEnabled(false);note.setText("正在获取账户模型…");
            assistant.utilities.execute(()->{
                try{
                    List<String> offered=assistant.provider.models(key);
                    String prior=assistant.provider.model();
                    String chosen=offered.contains(prior)?prior:offered.get(0);
                    assistant.main.post(()->{
                        if(!alive()||!dialog.isShowing())return;
                        try{
                            assistant.provider.saveKey(key,chosen);models=offered;field.setText("");dialog.dismiss();
                            balanceBtn.setText("余额");render();toast("密钥已验证");
                        }catch(Exception e){field.setEnabled(true);dialog.getButton(-1).setEnabled(true);note.setText("手机未能保存密钥，请重试");}
                    });
                }catch(Exception e){assistant.main.post(()->{
                    if(!alive()||!dialog.isShowing())return;
                    field.setEnabled(true);dialog.getButton(-1).setEnabled(true);note.setText(Assistant.explain(e));
                });}
            });
        });
    }
    private void chooseModel(){
        if(!assistant.provider.configured()){editKey();return;}
        if(!models.isEmpty()){modelList();return;}
        modelBtn.setEnabled(false);
        assistant.utilities.execute(()->{
            try{List<String> list=assistant.provider.models(assistant.provider.key());
                assistant.main.post(()->{if(alive()){modelBtn.setEnabled(true);models=list;modelList();}});
            }catch(Exception e){assistant.main.post(()->{if(alive()){modelBtn.setEnabled(true);tell(Assistant.explain(e));}});}
        });
    }
    private void modelList(){
        String[] items=models.toArray(new String[0]);
        new AlertDialog.Builder(this).setTitle("选择模型").setSingleChoiceItems(items,models.indexOf(assistant.provider.model()),
                (d,i)->{assistant.provider.model(items[i]);d.dismiss();render();}).setNegativeButton("返回",null).show();
    }
    private void balance(){
        if(!assistant.provider.configured()){editKey();return;}
        balanceBtn.setEnabled(false);
        assistant.utilities.execute(()->{
            try{double amount=assistant.provider.request("users/me/balance",assistant.provider.key(),null)
                    .getJSONObject("data").getDouble("available_balance");
                assistant.main.post(()->{if(alive()){balanceBtn.setEnabled(true);balanceBtn.setText(String.format(Locale.CHINA,"¥%.2f",amount));}});
            }catch(Exception e){assistant.main.post(()->{if(alive()){balanceBtn.setEnabled(true);tell(Assistant.explain(e));}});}
        });
    }
    private void settings(String action){
        try{startActivity(new Intent(action));}
        catch(ActivityNotFoundException e){startActivity(new Intent(Settings.ACTION_SETTINGS));}
    }
    private void toolbox(){
        boolean allowed=assistant.tools.statusAllowed(chat);
        ArrayList<String> labels=new ArrayList<>(Arrays.asList("读取文档或截图","查看手机状态","分析文件夹占用","打开存储设置","打开省电设置",
                allowed?"关闭本对话的手机状态工具":"允许本对话的模型查询手机状态"));
        if(!assistant.tools.report(chat).isEmpty())labels.add("撤回本对话的文件夹统计");
        new AlertDialog.Builder(this).setTitle("手机工具").setItems(labels.toArray(new String[0]),(d,i)->{
            switch(i){
                case 0: pick();break;
                case 1: device();break;
                case 2: startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE),2);break;
                case 3: settings(Settings.ACTION_INTERNAL_STORAGE_SETTINGS);break;
                case 4: settings(Settings.ACTION_BATTERY_SAVER_SETTINGS);break;
                case 5: assistant.tools.allowStatus(chat,!allowed);toast(allowed?"已关闭":"模型现在可在本对话查询电量、存储和省电状态");break;
                case 6: assistant.tools.saveReport(chat,"");toast("已撤回");break;
            }
        }).setNegativeButton("关闭",null).show();
    }
    private void scanFolder(Uri uri){
        CancellationSignal cancel=new CancellationSignal();
        AlertDialog progress=new AlertDialog.Builder(this).setTitle("正在统计文件夹")
                .setMessage("在手机上读取文件名和大小…").setNegativeButton("取消",(d,w)->cancel.cancel()).create();
        progress.setOnCancelListener(d->cancel.cancel()); progress.show();
        assistant.utilities.execute(()->{
            try{
                String result=FolderUsage.measure(this,uri,cancel);
                assistant.main.post(()->{
                    if(!alive()||cancel.isCanceled())return;
                    progress.dismiss();
                    new AlertDialog.Builder(this).setTitle("文件夹占用").setMessage(result)
                        .setNeutralButton("供本对话查询",(d,w)->{
                            assistant.tools.saveReport(chat,java.text.DateFormat.getDateTimeInstance().format(new java.util.Date())+" 扫描\n"+result);
                            toast("模型可查询这次统计，可在手机工具中撤回");
                        }).setNegativeButton("关闭",null).setPositiveButton("用这些数据提问",(d,w)->appendReport(result)).show();
                });
            }catch(Exception e){assistant.main.post(()->{
                if(alive()&&!cancel.isCanceled()){progress.dismiss();tell(Assistant.explain(e));}
            });}
        });
    }
    private void appendReport(String result){
        String prefix=input.getText().toString().trim();
        input.setText((prefix.isEmpty()?"请根据下面的信息给我具体建议。":prefix)+"\n"+result);
        input.setSelection(input.length());
    }
    private void device(){
        StatFs disk=new StatFs(Environment.getDataDirectory().getPath());
        long free=disk.getAvailableBytes(),total=disk.getTotalBytes();
        String stats=assistant.tools.status();
        LinearLayout panel=column();panel.setPadding(dp(22),dp(12),dp(22),0);
        panel.addView(label(stats,17,INK));
        if(total>0 && (double)free/total<0.1)panel.addView(label("可用空间低于一成，可到存储设置查看占用较多的类别。",14,GREEN));
        Button scan=button("分析一个文件夹",v->{});
        panel.addView(scan);
        panel.addView(button("打开存储设置",v->settings(Settings.ACTION_INTERNAL_STORAGE_SETTINGS)));
        panel.addView(button("打开省电设置",v->settings(Settings.ACTION_BATTERY_SAVER_SETTINGS)));
        AlertDialog status=new AlertDialog.Builder(this).setTitle("手机状态").setView(panel).setNegativeButton("关闭",null)
            .setPositiveButton("用这些数据提问",(d,w)->{
                String prefix=input.getText().toString().trim();
                input.setText((prefix.isEmpty()?"请根据以下手机状态，给我具体的使用建议。":prefix)+"\n"+stats);
                input.setSelection(input.length());
            }).show();
        scan.setOnClickListener(v->{status.dismiss();startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE),2);});
    }
}
