package cn.personal.agent;

import android.content.*;
import android.os.*;
import android.text.format.Formatter;
import org.json.*;
import java.io.IOException;

final class PhoneTools {
    private final Context context;
    private final SharedPreferences settings;
    PhoneTools(Context context) {
        this.context=context;
        settings=context.getSharedPreferences("phone-tools",Context.MODE_PRIVATE);
    }
    boolean statusAllowed(long chat){return settings.getBoolean("status:"+chat,false);}
    void allowStatus(long chat,boolean enabled){settings.edit().putBoolean("status:"+chat,enabled).apply();}
    String report(long chat){return settings.getString("report:"+chat,"");}
    void saveReport(long chat,String result){settings.edit().putString("report:"+chat,result).apply();}
    String status(){
        StatFs disk=new StatFs(Environment.getDataDirectory().getPath());
        Intent power=context.registerReceiver(null,new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        int level=power==null?-1:power.getIntExtra(BatteryManager.EXTRA_LEVEL,-1);
        int scale=power==null?-1:power.getIntExtra(BatteryManager.EXTRA_SCALE,-1);
        String battery=level<0||scale<=0?"未知":Math.round(level*100f/scale)+"%";
        PowerManager pm=(PowerManager)context.getSystemService(Context.POWER_SERVICE);
        return "可用存储 "+Formatter.formatFileSize(context,disk.getAvailableBytes())+" / "+Formatter.formatFileSize(context,disk.getTotalBytes())
                +"\n电量 "+battery+"  ·  省电模式"+(pm.isPowerSaveMode()?"已开启":"已关闭")+"\nAndroid "+Build.VERSION.RELEASE;
    }
    private JSONObject definition(String name,String desc)throws JSONException{
        JSONObject params=new JSONObject().put("type","object").put("properties",new JSONObject());
        return new JSONObject().put("type","function").put("function",
                new JSONObject().put("name",name).put("description",desc).put("parameters",params));
    }
    JSONArray definitions(long chat)throws JSONException{
        JSONArray tools=new JSONArray();
        if(statusAllowed(chat))tools.put(definition("phone_status","查询这部手机当前电量、剩余存储、省电模式和安卓版本。"));
        if(!report(chat).isEmpty())tools.put(definition("last_folder_report","读取用户为本对话提供的上一次文件夹占用统计和最大的五个文件名。它是扫描时的快照。"));
        return tools;
    }
    String execute(long chat,String name){
        if(name.equals("phone_status")&&statusAllowed(chat))return status();
        if(name.equals("last_folder_report")&&!report(chat).isEmpty())return report(chat);
        return "此工具未获本对话授权。";
    }
    String answer(Provider provider,String model,long chat,JSONArray messages,java.util.function.Consumer<String> trace)throws Exception{
        String key=provider.key();
        for(int round=0;round<=3;round++){
            JSONArray available=definitions(chat);
            JSONObject req=new JSONObject().put("model",model).put("messages",messages);
            if(round<3 && available.length()>0)req.put("tools",available);
            JSONObject message=provider.request("chat/completions",key,req).getJSONArray("choices")
                    .getJSONObject(0).getJSONObject("message");
            JSONArray calls=message.optJSONArray("tool_calls");
            if(calls==null || calls.length()==0){
                String content=message.optString("content","");
                if(content.trim().isEmpty()||"null".equals(content))throw new IOException("模型没有返回回答");
                return content;
            }
            if(round==3||calls.length()>8)throw new IOException("模型连续请求了过多工具，请缩小问题范围后重试。");
            messages.put(message);
            for(int i=0;i<calls.length();i++){
                JSONObject call=calls.getJSONObject(i);
                String name=call.getJSONObject("function").getString("name");
                String result=execute(chat,name);
                trace.accept(name.equals("phone_status")?"手机状态":(name.equals("last_folder_report")?"文件夹统计":"未授权的工具"));
                messages.put(new JSONObject().put("role","tool").put("tool_call_id",call.getString("id")).put("content",result));
            }
        }
        throw new IOException("无法完成工具请求");
    }
}
