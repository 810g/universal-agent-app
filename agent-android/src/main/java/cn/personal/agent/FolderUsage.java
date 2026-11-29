package cn.personal.agent;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.CancellationSignal;
import android.os.SystemClock;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.text.format.Formatter;
import java.io.IOException;
import java.util.*;

final class FolderUsage {
    private static final int FILE_LIMIT=5000;
    private static final class Entry {
        final String name; final long size;
        Entry(String name,long size){this.name=name;this.size=size;}
    }
    static String measure(Context context, Uri tree, CancellationSignal cancel) throws IOException {
        ArrayDeque<String[]> dirs=new ArrayDeque<>();
        dirs.add(new String[]{DocumentsContract.getTreeDocumentId(tree),""});
        Set<String> visited=new HashSet<>();
        PriorityQueue<Entry> largest=new PriorityQueue<>(Comparator.comparingLong(e->e.size));
        String[] columns={Document.COLUMN_DOCUMENT_ID,Document.COLUMN_DISPLAY_NAME,Document.COLUMN_MIME_TYPE,Document.COLUMN_SIZE};
        int count=0,unsized=0,unreadable=0,seen=0; long total=0,deadline=SystemClock.elapsedRealtime()+20000;
        boolean cutoff=false;
        scan: while(!dirs.isEmpty()){
            cancel.throwIfCanceled();
            String[] parent=dirs.removeFirst();
            if(!visited.add(parent[0]))continue;
            Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(tree,parent[0]);
            try(Cursor c=context.getContentResolver().query(children,columns,null,null,null,cancel)){
                if(c==null){unreadable++;continue;}
                while(c.moveToNext()){
                    cancel.throwIfCanceled();
                    if(++seen>FILE_LIMIT || SystemClock.elapsedRealtime()>deadline){cutoff=true;break scan;}
                    String path=parent[1]+c.getString(1);
                    if(Document.MIME_TYPE_DIR.equals(c.getString(2))){dirs.add(new String[]{c.getString(0),path+"/"});continue;}
                    count++;
                    if(c.isNull(3)||c.getLong(3)<0){unsized++;continue;}
                    long bytes=c.getLong(3);total+=bytes;
                    largest.add(new Entry(path,bytes));if(largest.size()>5)largest.poll();
                }
            }catch(SecurityException ex){unreadable++;}
        }
        if(count==0 && unreadable>0)throw new IOException("未能读取该目录，请重新选择可以访问的文件夹。");
        List<Entry> ranked=new ArrayList<>(largest);ranked.sort((a,b)->Long.compare(b.size,a.size));
        StringBuilder s=new StringBuilder("已统计 ").append(count).append(" 个文件，可计入大小的共 ")
                .append(Formatter.formatFileSize(context,total)).append("。");
        if(cutoff)s.append("\n这是部分结果，较大目录可分成子目录分别查看。");
        if(unsized>0)s.append("\n其中 ").append(unsized).append(" 个文件未提供大小。");
        if(unreadable>0)s.append("\n有 ").append(unreadable).append(" 个目录无法读取。");
        if(!ranked.isEmpty())s.append("\n\n占用较多的文件");
        for(Entry item:ranked)s.append("\n").append(Formatter.formatFileSize(context,item.size)).append("  ").append(item.name);
        return s.toString();
    }
}
