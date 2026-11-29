package cn.personal.agent;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.*;
import android.util.Base64;
import org.json.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.*;

final class Provider {
    private static final String ALIAS="assistant-api-v1";
    private final SharedPreferences prefs;
    Provider(Context context) { prefs = context.getSharedPreferences("account",Context.MODE_PRIVATE); }
    String model() { return prefs.getString("model","kimi-k3.1-pro"); }
    void model(String id) { prefs.edit().putString("model",id).apply(); }
    boolean configured() { return prefs.contains("cipher"); }
    private synchronized SecretKey wrappingKey() throws Exception {
        KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if (keys.containsAlias(ALIAS)) return (SecretKey)keys.getKey(ALIAS,null);
        KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    void saveKey(String value, String selected) throws Exception {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,wrappingKey());
        String protectedValue=Base64.encodeToString(cipher.doFinal(value.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
        boolean saved=prefs.edit().putString("iv", Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP))
                .putString("cipher",protectedValue).putString("model",selected).commit();
        if (!saved) throw new IOException("无法保存账户配置");
    }
    String key() throws Exception {
        if (!configured()) throw new IOException("请先设置开放平台 API Key");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,wrappingKey(),new GCMParameterSpec(128,Base64.decode(prefs.getString("iv",""),Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(prefs.getString("cipher",""),Base64.NO_WRAP)),StandardCharsets.UTF_8);
    }
    JSONObject request(String route,String key,JSONObject body) throws Exception {
        HttpsURLConnection conn=(HttpsURLConnection)new URL("https://api.moonshot.cn/v1/"+route).openConnection();
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(15000); conn.setReadTimeout(150000);
            conn.setRequestProperty("Authorization","Bearer "+key);
            conn.setRequestProperty("Accept","application/json");
            if (body!=null) {
                conn.setRequestMethod("POST"); conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type","application/json; charset=utf-8");
                byte[] data=body.toString().getBytes(StandardCharsets.UTF_8);
                conn.setFixedLengthStreamingMode(data.length);
                try (OutputStream out=conn.getOutputStream()) { out.write(data); }
            }
            int code=conn.getResponseCode();
            if (code==401 || code==403) throw new IOException("验证失败，请检查开放平台密钥和模型权限（"+code+"）");
            if (code==429) throw new IOException("请求受限，请检查余额或稍后再试（429）");
            if (code<200 || code>=300) throw new IOException("服务返回 "+code+"，请检查网络、模型和附件是否受支持");
            return new JSONObject(new String(Attachments.read(conn.getInputStream(),2*1024*1024),StandardCharsets.UTF_8));
        } finally { conn.disconnect(); }
    }
    List<String> models(String value) throws Exception {
        JSONArray list=request("models",value,null).getJSONArray("data");
        List<String> out=new ArrayList<>();
        for (int i=0;i<list.length();i++) {
            String id=list.getJSONObject(i).optString("id");
            if (!id.isEmpty() && !out.contains(id)) out.add(id);
        }
        if (out.isEmpty()) throw new IOException("账户未返回可用模型");
        return out;
    }
}
