package cn.personal.agent;

import android.content.*;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.pdf.PdfRenderer;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.util.Xml;
import org.json.*;
import org.xmlpull.v1.XmlPullParser;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.*;
import java.nio.file.Files;
import java.util.*;
import java.util.zip.*;

final class Attachments {
    private static final int MAX_FILE = 20 * 1024 * 1024, TEXT_LIMIT = 48000, PDF_PAGES = 4;

    static byte[] read(InputStream input, int limit) throws IOException {
        try (InputStream in = input; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (in == null) throw new IOException("文件暂时无法打开");
            byte[] buf = new byte[16384];
            for (int n; (n = in.read(buf)) != -1;) {
                if (out.size() + n > limit) throw new IOException("内容超过大小限制，请选择较小的文件");
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        }
    }
    static JSONObject text(String value) throws JSONException {
        return new JSONObject().put("type", "text").put("text", value);
    }
    private static JSONObject picture(Bitmap bmp) throws Exception {
        try (ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (!bmp.compress(Bitmap.CompressFormat.JPEG, 85, out)) throw new IOException("图片转换失败");
            String url = "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
            return new JSONObject().put("type","image_url").put("image_url",new JSONObject().put("url",url));
        } finally { bmp.recycle(); }
    }
    static JSONObject open(Context ctx, Uri uri) throws Exception {
        if (uri == null || !"content".equals(uri.getScheme())) throw new IOException("请通过系统文件选择器添加文件");
        ContentResolver resolver = ctx.getContentResolver();
        String name = "附件";
        try (Cursor c = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)) {
            if (c != null && c.moveToFirst() && !c.isNull(0)) name = c.getString(0);
        }
        name = name.replaceAll("[\\p{Cntrl}]", " ").trim();
        if (name.length() > 150) name = name.substring(0,150);
        String mime = resolver.getType(uri), ext = name.toLowerCase(Locale.ROOT);
        byte[] bytes = read(resolver.openInputStream(uri), MAX_FILE);
        JSONArray parts = new JSONArray();
        String detail, preview = "";
        if ((mime != null && mime.startsWith("image/")) || ext.matches(".*\\.(png|jpe?g|webp|heic|gif)$")) {
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
            opts.inSampleSize = 1;
            while (Math.max(opts.outWidth,opts.outHeight)/opts.inSampleSize > 1800) opts.inSampleSize *= 2;
            opts.inJustDecodeBounds = false;
            Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts);
            if (bitmap == null) throw new IOException("这张图片无法解码");
            detail = "图片"; parts.put(picture(bitmap));
        } else if ("application/pdf".equals(mime) || ext.endsWith(".pdf")) {
            File tmp = File.createTempFile("pdf-", ".tmp", ctx.getCacheDir());
            try {
                Files.write(tmp.toPath(), bytes);
                try (ParcelFileDescriptor fd = ParcelFileDescriptor.open(tmp, ParcelFileDescriptor.MODE_READ_ONLY);
                     PdfRenderer pdf = new PdfRenderer(fd)) {
                    int pages = Math.min(PDF_PAGES,pdf.getPageCount());
                    if (pages == 0) throw new IOException("PDF 没有可读页面");
                    detail = "第 1–" + pages + " 页，共 " + pdf.getPageCount() + " 页";
                    for (int i=0; i<pages; i++) {
                        try (PdfRenderer.Page page = pdf.openPage(i)) {
                            float factor = 1440f / Math.max(page.getWidth(),page.getHeight());
                            Bitmap bmp = Bitmap.createBitmap(Math.max(1, Math.round(page.getWidth()*factor)),
                                    Math.max(1, Math.round(page.getHeight()*factor)), Bitmap.Config.ARGB_8888);
                            bmp.eraseColor(Color.WHITE);
                            page.render(bmp,null,null,PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                            parts.put(picture(bmp));
                        }
                    }
                }
            } finally { tmp.delete(); }
        } else {
            String body;
            if (ext.endsWith(".docx") || "application/vnd.openxmlformats-officedocument.wordprocessingml.document".equals(mime)) {
                body = word(ctx, bytes);
            } else if ((mime != null && mime.startsWith("text/")) || ext.matches(".*\\.(txt|md|csv|tsv|json|log|yaml|yml|xml)$")) {
                Charset charset = StandardCharsets.UTF_8;
                if (bytes.length >= 2 && ((bytes[0]==-1 && bytes[1]==-2) || (bytes[0]==-2 && bytes[1]==-1))) charset=StandardCharsets.UTF_16;
                try { body=charset.newDecoder().decode(ByteBuffer.wrap(bytes)).toString(); }
                catch (CharacterCodingException ex) { throw new IOException("文字编码无法识别，请另存为 UTF-8 后添加"); }
            } else throw new IOException("支持文本、Word（DOCX）、PDF 和图片");
            if (body.trim().isEmpty()) throw new IOException("没有读到可用文字");
            int used = Math.min(body.length(), TEXT_LIMIT);
            detail = (used < body.length() ? "前 " + used + " 字" : used + " 字");
            preview = body.substring(0, Math.min(used,1200));
            parts.put(text(body.substring(0,used)));
        }
        String id = UUID.randomUUID().toString();
        Files.write(new File(ctx.getFilesDir(),id).toPath(),parts.toString().getBytes(StandardCharsets.UTF_8));
        return new JSONObject().put("id",id).put("name",name).put("detail",detail).put("preview",preview);
    }
    private static String word(Context ctx, byte[] bytes) throws Exception {
        File tmp = File.createTempFile("word-", ".tmp", ctx.getCacheDir());
        try {
            Files.write(tmp.toPath(),bytes);
            try (ZipFile zip = new ZipFile(tmp)) {
                ZipEntry doc=zip.getEntry("word/document.xml");
                if (doc==null) throw new IOException("DOCX 缺少正文");
                byte[] xml=read(zip.getInputStream(doc),6*1024*1024);
                XmlPullParser x=Xml.newPullParser();
                x.setInput(new ByteArrayInputStream(xml),null);
                StringBuilder out=new StringBuilder();
                for (int e=x.next();e!=XmlPullParser.END_DOCUMENT && out.length()<=TEXT_LIMIT;e=x.next()) {
                    if (e==XmlPullParser.START_TAG && "t".equals(x.getName())) out.append(x.nextText());
                    if (e==XmlPullParser.END_TAG && "p".equals(x.getName())) out.append('\n');
                }
                return out.toString();
            }
        } finally { tmp.delete(); }
    }
    static JSONArray content(Context ctx, String prompt, JSONObject file) throws Exception {
        JSONArray result = new JSONArray();
        if (file != null) {
            result.put(text("附件：" + file.getString("name") + "（" + file.getString("detail") + "）"));
            File stored = new File(ctx.getFilesDir(), file.getString("id"));
            JSONArray blocks = new JSONArray(new String(Files.readAllBytes(stored.toPath()), StandardCharsets.UTF_8));
            for (int i=0;i<blocks.length();i++) result.put(blocks.get(i));
        }
        return result.put(text(prompt));
    }
}
