package com.qmedia.classifier;

import android.app.*;
import android.content.*;
import android.media.*;
import android.media.session.*;
import android.net.Uri;
import android.os.*;
import org.json.*;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.*;
import java.util.concurrent.*;

public final class PlayerService extends Service {
    public static final String[] GENRES={"other","rockPOP","blues","country","chinese","punk","hardrock","jPop","solo","metal"};
    private static final String CHANNEL="playback";
    private final ScheduledExecutorService worker=Executors.newSingleThreadScheduledExecutor();
    /** File moves (classify, restore move) run here so playback and the UI never wait on them; one at a time, in order. */
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private final java.util.concurrent.atomic.AtomicInteger moving=new java.util.concurrent.atomic.AtomicInteger();
    private final Handler main=new Handler(Looper.getMainLooper());
    public interface Listener { void changed(State state); }
    private volatile Listener listener;
    public static final int RECENT=5;
    public static final class State {
        public String title="No track selected",folder="Tap to choose a music folder",log="Tap SOURCE FOLDER to choose music",mode="SEQ",scope="SINGER",classifyFolder="";
        public boolean playing,busy,classified,classifySet; public int position,duration,index,total,volume=50,retained,moves;
        public Lyrics lyrics=Lyrics.NONE;
        /** Recently opened source folders, newest first: tree URI and readable label. */
        public List<String> recent=new ArrayList<>(),recentLabels=new ArrayList<>();
    }
    private volatile boolean playbackRequested;
    private volatile State snapshot=new State();
    public final class LocalBinder extends Binder { public PlayerService service(){return PlayerService.this;} }
    private final LocalBinder binder=new LocalBinder();
    private Store store; private Documents docs; private MediaPlayer player;
    private MediaSession session; private AudioManager audio; private AudioFocusRequest focus;
    private File cache; private Track current; private volatile Lyrics lyrics=Lyrics.NONE;
    private String root="",classifyDir="",mode="SEQ",scope="SINGER",log="Tap SOURCE FOLDER to choose music";
    private final List<String> recent=new ArrayList<>();
    private int volume=50; private boolean classified,busy,resumeOnFocus;
    private final List<Track> tracks=new ArrayList<>();
    private final List<String> queue=new ArrayList<>(),back=new ArrayList<>(),successors=new ArrayList<>();
    private final Set<String> failed=new HashSet<>();
    private final Random random=new Random(System.currentTimeMillis());
    private final BroadcastReceiver noisy=new BroadcastReceiver(){@Override public void onReceive(Context c,Intent i){pauseForEntry();}};
    private final AudioDeviceCallback audioDevices=new AudioDeviceCallback(){
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] removed){
            for(AudioDeviceInfo device:removed){
                if(!device.isSink())continue;
                int type=device.getType();
                if(type==AudioDeviceInfo.TYPE_WIRED_HEADSET||type==AudioDeviceInfo.TYPE_WIRED_HEADPHONES
                    ||type==AudioDeviceInfo.TYPE_USB_HEADSET||type==AudioDeviceInfo.TYPE_BLUETOOTH_A2DP
                    ||type==AudioDeviceInfo.TYPE_BLUETOOTH_SCO||type==AudioDeviceInfo.TYPE_BLE_HEADSET){
                    pauseForEntry();return;
                }
            }
        }
    };
    interface Task { void execute() throws Exception; }
    @Override public void onCreate() {
        super.onCreate();
        File[] stale=getCacheDir().listFiles((dir,name)->name.startsWith("playing-"));
        if(stale!=null)for(File file:stale)file.delete();
        store=new Store(this); docs=new Documents(getContentResolver());
        mode=store.get("mode","SEQ");scope=store.get("scope","SINGER");volume=Integer.parseInt(store.get("volume","50"));
        classifyDir=store.get("classify","");
        try{JSONArray a=new JSONArray(store.get("recent","[]"));for(int i=0;i<a.length();i++)recent.add(a.getString(i));}catch(Exception ignored){}
        audio=(AudioManager)getSystemService(AUDIO_SERVICE);
        audio.registerAudioDeviceCallback(audioDevices,main);
        focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setOnAudioFocusChangeListener(change->run(()->{
                if(change==AudioManager.AUDIOFOCUS_GAIN){if(player!=null)player.setVolume(volume/100f,volume/100f);if(resumeOnFocus){resumeOnFocus=false;resume();}}
                else if(change==AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK){if(player!=null)player.setVolume(volume/500f,volume/500f);}
                else pause(change==AudioManager.AUDIOFOCUS_LOSS_TRANSIENT);
            }),main).build();
        registerReceiver(noisy,new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY));
        NotificationManager nm=getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"Music playback",NotificationManager.IMPORTANCE_LOW));
        session=new MediaSession(this,"RingPlayer");
        session.setCallback(new MediaSession.Callback(){
            @Override public void onPlay(){run(()->resume());}
            @Override public void onPause(){run(()->pause(false));}
            @Override public void onSkipToNext(){next();}
            @Override public void onSkipToPrevious(){previous();}
        });
        session.setActive(true);
        startForeground(1,notification(false));
        worker.scheduleWithFixedDelay(()->{try{publish(false);}catch(Exception ignored){}},0,500,TimeUnit.MILLISECONDS);
        run(()->{
            String saved=store.get("root","");
            if(!saved.isEmpty()) openInternal(saved);
        });
    }
    @Override public IBinder onBind(Intent intent){return binder;}
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        if(intent!=null){String action=intent.getAction();if("toggle".equals(action))toggle();else if("next".equals(action))next();else if("previous".equals(action))previous();}
        return START_NOT_STICKY;
    }
    public void listen(Listener value){listener=value;if(value!=null)value.changed(snapshot);}
    private void run(Task task){
        try{worker.execute(()->{try{task.execute();}catch(Exception e){log="Error: "+message(e);}finally{busy=false;publish(true);}});}
        catch(RejectedExecutionException stopped){/* service is shutting down */}
    }
    private static String message(Exception e){return e.getMessage()==null?e.getClass().getSimpleName():e.getMessage();}
    private Track find(String uri){for(Track t:tracks)if(t.uri.equals(uri))return t;return null;}
    public void open(String source){run(()->openInternal(source));}
    private String classifyId(){return classifyDir.isEmpty()?null:Documents.documentId(docs.root(Uri.parse(classifyDir)));}
    private void openInternal(String source)throws Exception{
        playbackRequested=false;
        pause(false);
        busy=true;log="Scanning folder...";publish(true);
        Uri sourceFolder=docs.root(Uri.parse(source));
        List<Track> scanned=docs.scan(sourceFolder,classifyId());
        release();root=source;tracks.clear();tracks.addAll(scanned);back.clear();failed.clear();current=null;classified=false;
        store.set("root",root);remember(source);
        queue.clear();String saved=store.get("queue:"+root,"");
        if(saved.isEmpty()){for(Track t:tracks)queue.add(t.uri);Collections.shuffle(queue,random);}
        else {JSONArray a=new JSONArray(saved);for(int i=0;i<a.length();i++)if(find(a.getString(i))!=null)queue.add(a.getString(i));}
        Track remembered=find(store.get("current:"+root,""));
        play(remembered!=null?remembered:chooseNext(),true);
        log="Loaded "+tracks.size()+" tracks"+(classifyDir.isEmpty()?". Tap CLASSIFY to choose where genres go":"");
    }
    /** Keep the five most recent source folders; release grants that drop out of the list. */
    private void remember(String source){
        recent.remove(source);recent.add(0,source);
        while(recent.size()>RECENT){
            String dropped=recent.remove(recent.size()-1);
            if(!dropped.equals(classifyDir))try{getContentResolver().releasePersistableUriPermission(Uri.parse(dropped),Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);}catch(Exception ignored){}
        }
        store.set("recent",new JSONArray(recent).toString());
    }
    public void forgetRecent(String source){run(()->{recent.remove(source);store.set("recent",new JSONArray(recent).toString());log="Removed from recent folders";});}
    /** The folder that receives genre subfolders and the cache/ deletion lists. */
    public void setClassify(String tree){run(()->{
        String id=Documents.documentId(docs.root(Uri.parse(tree)));
        String rootId=root.isEmpty()?null:Documents.documentId(docs.root(Uri.parse(root)));
        if(id!=null&&id.equals(rootId)){log="Classify folder must differ from the music folder";return;}
        String old=classifyDir;classifyDir=tree;store.set("classify",tree);
        if(!old.isEmpty()&&!old.equals(tree)&&!recent.contains(old))try{getContentResolver().releasePersistableUriPermission(Uri.parse(old),Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);}catch(Exception ignored){}
        log="Classify folder set";
        // A classify folder inside the music folder must leave the scan.
        if(id!=null&&rootId!=null&&id.startsWith(rootId+"/")){openInternal(root);log="Classify folder set; music rescanned";}
    });}
    private void saveQueue(){store.set("queue:"+root,new JSONArray(queue).toString());}
    private Track chooseNext(){
        if(tracks.isEmpty())return null;
        if(mode.equals("RANDOM")){
            queue.removeIf(u->find(u)==null||failed.contains(u));
            if(queue.isEmpty()){
                for(Track t:tracks)if(!failed.contains(t.uri))queue.add(t.uri);
                Collections.shuffle(queue,random);
                if(queue.size()>1&&current!=null&&queue.get(0).equals(current.uri))Collections.swap(queue,0,1);
            }
            if(queue.isEmpty())return null;
            String chosen=queue.remove(0);saveQueue();return find(chosen);
        }
        if(classified)for(String u:successors){Track t=find(u);if(t!=null&&!failed.contains(u))return t;}
        int at=-1;if(current!=null)for(int i=0;i<tracks.size();i++)if(tracks.get(i).uri.equals(current.uri))at=i;
        for(int i=1;i<=tracks.size();i++){Track t=tracks.get((at+i)%tracks.size());if(!failed.contains(t.uri))return t;}
        return null;
    }
    private void release(){if(player!=null){player.release();player=null;}if(cache!=null){cache.delete();cache=null;}}
    private void play(Track track,boolean navigation)throws Exception{
        if(navigation&&current!=null&&track!=null&&!current.uri.equals(track.uri))back.add(current.uri);
        release();current=track;classified=false;successors.clear();lyrics=Lyrics.NONE;
        if(track==null){log=tracks.isEmpty()?"No tracks available":"No playable tracks";audio.abandonAudioFocusRequest(focus);return;}
        busy=true;log="Loading track...";publish(true);
        try {
            cache=File.createTempFile("playing-",".audio",getCacheDir());docs.cache(track,cache);
            player=new MediaPlayer();
            player.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build());
            player.setWakeMode(this,PowerManager.PARTIAL_WAKE_LOCK);
            player.setDataSource(cache.getAbsolutePath());player.prepare();player.setVolume(volume/100f,volume/100f);
            final MediaPlayer loaded=player;
            player.setOnCompletionListener(p->run(()->{if(player==loaded)play(chooseNext(),true);}));
            player.setOnErrorListener((p,what,extra)->{run(()->{if(player==loaded){failed.add(track.uri);play(chooseNext(),true);log="Cannot decode track; skipped";}});return true;});
            queue.remove(track.uri);saveQueue();store.set("current:"+root,track.uri);
            if(playbackRequested)resume();else log="Paused";
            publish(false);
            lyrics=Lyrics.load(docs,track,cache);
        }catch(Exception e){
            failed.add(track.uri);release();log="Cannot play: "+track.name;
            worker.execute(()->{try{play(chooseNext(),true);}catch(Exception ignored){}finally{busy=false;publish(true);}});
        }
    }
    private void resume(){playbackRequested=true;if(player!=null){if(audio.requestAudioFocus(focus)==AudioManager.AUDIOFOCUS_REQUEST_GRANTED){player.start();log="Playing";}else log="Audio focus unavailable";}}
    private void pause(boolean automatic){playbackRequested=false;resumeOnFocus=automatic&&player!=null&&player.isPlaying();if(player!=null&&player.isPlaying())player.pause();if(!automatic)audio.abandonAudioFocusRequest(focus);}
    public void pauseForEntry(){playbackRequested=false;run(()->pause(false));}
    public void toggle(){run(()->{if(player!=null){if(player.isPlaying())pause(false);else resume();}else {playbackRequested=true;play(chooseNext(),true);}});}
    public void next(){run(()->play(chooseNext(),true));}
    public void previous(){run(()->{
        Track target=null;
        if(mode.equals("RANDOM")){while(!back.isEmpty()&&target==null)target=find(back.remove(back.size()-1));}
        else if(!tracks.isEmpty()){int at=-1;for(int i=0;i<tracks.size();i++)if(current!=null&&tracks.get(i).uri.equals(current.uri))at=i;target=tracks.get(at<0?tracks.size()-1:Math.floorMod(at-1,tracks.size()));}
        if(target!=null)play(target,false);else log="No previous track";
    });}
    public void scope(String value){run(()->{scope=value.equals("ONE")?"ONE":"SINGER";store.set("scope",scope);log=scope.equals("ONE")?"Move: this song only":"Move: all songs by this singer";});}
    public void mode(String value){run(()->{mode=value;store.set("mode",mode);log=mode.equals("SEQ")?"Sequential mode":"Random mode";});}
    public void volume(int delta){run(()->{volume=Math.max(0,Math.min(100,volume+delta));store.set("volume",Integer.toString(volume));if(player!=null)player.setVolume(volume/100f,volume/100f);log="Volume "+volume+"%";});}
    private void forget(Track track){tracks.removeIf(t->t.uri.equals(track.uri));queue.remove(track.uri);saveQueue();}
    /** Take the tracks off the play list at once; the files are moved on the io thread in the background. */
    public void classify(String genre){run(()->{
        if(!Arrays.asList(GENRES).contains(genre))return;
        if(current==null||find(current.uri)==null){log=classified?"Track already classified":"Current track unavailable";return;}
        if(classifyDir.isEmpty()){log="Tap CLASSIFY to choose the classify folder first";return;}
        int index=tracks.indexOf(current);List<String> order=new ArrayList<>();for(int i=1;i<tracks.size();i++)order.add(tracks.get((index+i)%tracks.size()).uri);
        // Scope SINGER: also move every other unclassified track by the same singer. Scope ONE: this file only.
        String singer=current.singer();List<Track> batch=new ArrayList<>();batch.add(current);
        if(scope.equals("SINGER")&&!singer.isEmpty())for(Track t:tracks)if(!t.uri.equals(current.uri)&&singer.equals(t.singer()))batch.add(t);
        for(Track t:batch)forget(t);
        order.removeIf(u->find(u)==null);
        successors.clear();successors.addAll(order);classified=true;
        String what=batch.size()>1?batch.size()+" tracks by "+current.name.substring(0,current.name.indexOf(" - ")).trim():"1 track";
        final String r=root,dir=classifyDir;final long id=System.currentTimeMillis();
        moving.addAndGet(batch.size());
        log="Moving "+what+" to "+genre+"… · Still "+(player!=null&&player.isPlaying()?"playing":"paused");
        io.execute(()->moveBatch(r,dir,genre,id,batch,what));
    });}
    /** io thread: move one genre tap's files and record each for RESTORE MOVE, then report back on the worker. */
    private void moveBatch(String r,String dir,String genre,long id,List<Track> batch,String what){
        List<Track> failedMoves=new ArrayList<>();int unrecorded=0;String error=null;Uri target=null;
        for(int i=0;i<batch.size();i++){
            Track t=batch.get(i);
            try{
                if(target==null)target=docs.directory(docs.root(Uri.parse(dir)),genre);
                Uri moved=docs.move(t,target);
                try{store.addMove(r,id,genre,t,new Track(moved.toString(),target.toString(),nameOr(moved,t.name)));}catch(Exception e){unrecorded++;}
            }catch(Exception e){failedMoves.add(t);if(error==null)error=message(e);}
            finally{moving.decrementAndGet();}
            if(batch.size()>1&&i<batch.size()-1){int done=i+1;run(()->log="Moving to "+genre+": "+done+"/"+batch.size()+"…");}
        }
        try{store.pruneMoves(r);}catch(Exception ignored){}
        int moved=batch.size()-failedMoves.size(),lost=unrecorded;String firstError=error;
        run(()->{
            if(r.equals(root)&&!failedMoves.isEmpty()){
                // Failed files stay in the music folder: put them back on the play list.
                for(Track t:failedMoves)if(find(t.uri)==null){tracks.add(t);if(current==null||!current.uri.equals(t.uri))queue.add(t.uri);}
                if(current!=null&&failedMoves.stream().anyMatch(t->t.uri.equals(current.uri))){classified=false;successors.clear();}
                tracks.sort(Comparator.comparing(t->t.name.toLowerCase(Locale.ROOT)));saveQueue();
            }
            log=(moved==0?"Move to "+genre+" failed: "+firstError
                :"Moved "+(failedMoves.isEmpty()?what:moved+" of "+batch.size()+" tracks")+" to "+genre+(failedMoves.isEmpty()?"":" ("+failedMoves.size()+" failed: "+firstError+")"))
                +(lost>0?" · "+lost+" cannot be restored":"");
        });
    }
    private String nameOr(Uri uri,String fallback){try{return docs.name(uri);}catch(Exception e){return fallback;}}
    /** RESTORE MOVE: return the files of the latest genre tap (one song or a whole singer) to where they came from. */
    public void restoreMove(){run(()->{
        if(root.isEmpty()){log="Nothing to move back";return;}
        final String r=root;
        log=moving.get()>0?"Moving back after the current move finishes…":"Moving back…";
        // Queued behind any pending classify moves, so it undoes the latest tap even if that is still moving.
        io.execute(()->{
            List<Store.Moved> batch;
            try{batch=store.lastMoves(r);}catch(Exception e){run(()->log="Error: "+message(e));return;}
            if(batch.isEmpty()){run(()->log="Nothing to move back");return;}
            List<Track> originals=new ArrayList<>(),restored=new ArrayList<>();int errors=0;String error=null;
            for(Store.Moved m:batch){
                try{
                    Uri result=docs.move(new Track(m.stored.uri,m.stored.parent,m.original.name),Uri.parse(m.original.parent));
                    store.removeMove(m.id);
                    originals.add(m.original);restored.add(new Track(result.toString(),m.original.parent,nameOr(result,m.original.name)));
                }catch(Exception e){errors++;if(error==null)error=message(e);}
            }
            int failures=errors;String firstError=error,genre=batch.get(0).genre;
            run(()->{
                if(r.equals(root)){
                    for(int i=0;i<restored.size();i++){
                        Track back=restored.get(i);boolean playing=current!=null&&current.uri.equals(originals.get(i).uri);
                        if(find(back.uri)==null){tracks.add(back);if(!playing)queue.add(back.uri);}
                        if(playing){current=back;classified=false;successors.clear();store.set("current:"+root,back.uri);}
                    }
                    tracks.sort(Comparator.comparing(t->t.name.toLowerCase(Locale.ROOT)));saveQueue();
                }
                log="Moved back "+restored.size()+(restored.size()==1?" track":" tracks")+" from "+genre+(failures>0?" ("+failures+" failed: "+firstError+"; tap again to retry)":"");
            });
        });
    });}
    /** Append the deleted file name to classify/cache/YYYY-MM.txt. */
    private String recordDeletion(Track track){
        if(classifyDir.isEmpty())return " (no classify folder: deletion not listed)";
        try{
            Uri folder=docs.directory(docs.root(Uri.parse(classifyDir)),"cache");
            Date now=new Date();
            docs.appendLine(folder,new SimpleDateFormat("yyyy-MM",Locale.US).format(now)+".txt",
                new SimpleDateFormat("yyyy-MM-dd HH:mm",Locale.US).format(now)+"\t"+track.name);
            return "";
        }catch(Exception e){return " (deletion list not updated: "+e.getMessage()+")";}
    }
    private void deleteTrack(Track track)throws Exception{
        // Prune before moving: a cleanup failure never leaves an unrecorded new deletion.
        List<Store.Deleted> retained=store.trash(root);
        Uri trash=docs.directory(docs.root(Uri.parse(root)),"tmp_trash");
        for(int i=9;i<retained.size();i++){
            Store.Deleted old=retained.get(i);
            // Already removed outside the app: only the record is left to drop.
            if(docs.child(trash,old.stored.name)!=null)docs.delete(old.stored.uri());
            store.removeTrash(old.id);
        }
        Uri moved=docs.move(track,trash);
        Track stored=new Track(moved.toString(),trash.toString(),docs.name(moved));
        try{store.addTrash(root,track,stored);}catch(Exception e){docs.move(stored,Uri.parse(track.parent));throw e;}
        forget(track);
    }
    public void deleteCurrent(){run(()->{
        if(current==null||find(current.uri)==null){log=classified?"Already classified; cannot delete":"Current track unavailable";return;}
        Track old=current;int at=tracks.indexOf(old);deleteTrack(old);
        String note=recordDeletion(old);
        Track next=mode.equals("RANDOM")?chooseNext():(tracks.isEmpty()?null:tracks.get(at%tracks.size()));
        play(next,true);log="Deleted: "+old.name+note;
    });}
    public void restore(){run(()->{
        List<Store.Deleted> list=store.trash(root);if(list.isEmpty()){log="Nothing to restore";return;}
        Store.Deleted item=list.get(0);
        if(docs.child(docs.directory(docs.root(Uri.parse(root)),"tmp_trash"),item.stored.name)==null){
            store.removeTrash(item.id);log="Cannot restore, no longer in tmp_trash: "+item.original.name;return;
        }
        Track restoreSource=new Track(item.stored.uri,item.stored.parent,item.original.name);
        Uri result=docs.move(restoreSource,Uri.parse(item.original.parent));store.removeTrash(item.id);
        Track restored=new Track(result.toString(),item.original.parent,docs.name(result));
        tracks.add(restored);tracks.sort(Comparator.comparing(t->t.name.toLowerCase(Locale.ROOT)));queue.add(restored.uri);saveQueue();log="Restored";
    });}
    private Notification notification(boolean playing){
        Intent launch=new Intent(this,MainActivity.class);
        PendingIntent open=PendingIntent.getActivity(this,0,launch,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder b=new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle(current==null?"RingPlayer":current.name).setContentText(log).setContentIntent(open).setOnlyAlertOnce(true).setOngoing(playing)
            .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0,1,2));
        String[] actions={"previous","toggle","next"};String[] labels={"Previous",playing?"Pause":"Play","Next"};
        int[] icons={android.R.drawable.ic_media_previous,playing?android.R.drawable.ic_media_pause:android.R.drawable.ic_media_play,android.R.drawable.ic_media_next};
        for(int i=0;i<3;i++)b.addAction(new Notification.Action.Builder(icons[i],labels[i],PendingIntent.getService(this,i,new Intent(this,PlayerService.class).setAction(actions[i]),PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT)).build());
        return b.build();
    }
    private void publish(boolean notification){
        State s=new State();s.title=current==null?"No track selected":current.name;s.mode=mode;s.scope=scope;s.log=log;s.volume=volume;s.total=tracks.size();s.busy=busy;s.classified=classified;
        s.folder=root.isEmpty()?"Tap to choose a music folder":label(root);s.lyrics=lyrics;
        s.classifySet=!classifyDir.isEmpty();s.classifyFolder=s.classifySet?label(classifyDir):"";
        for(String r:new ArrayList<>(recent)){s.recent.add(r);s.recentLabels.add(label(r));}
        s.moves=store.moveBatches(root);
        if(current!=null)for(int i=0;i<tracks.size();i++)if(tracks.get(i).uri.equals(current.uri))s.index=i+1;
        if(player!=null){try{s.playing=player.isPlaying();s.position=player.getCurrentPosition();s.duration=player.getDuration();}catch(IllegalStateException ignored){}}
        try{s.retained=store.trash(root).size();}catch(Exception ignored){}
        snapshot=s;
        session.setPlaybackState(new PlaybackState.Builder().setActions(PlaybackState.ACTION_PLAY|PlaybackState.ACTION_PAUSE|PlaybackState.ACTION_SKIP_TO_NEXT|PlaybackState.ACTION_SKIP_TO_PREVIOUS)
            .setState(s.playing?PlaybackState.STATE_PLAYING:PlaybackState.STATE_PAUSED,s.position,s.playing?1f:0f).build());
        if(notification){session.setMetadata(new MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE,s.title).putLong(MediaMetadata.METADATA_KEY_DURATION,s.duration).build());getSystemService(NotificationManager.class).notify(1,notification(s.playing));}
        main.post(()->{Listener l=listener;if(l!=null)l.changed(s);});
    }
    /** "primary:Music/Unsorted" → "Music/Unsorted"; SD cards keep their volume id. */
    static String label(String uri){
        String id;try{id=android.provider.DocumentsContract.getTreeDocumentId(Uri.parse(uri));}catch(Exception e){return uri;}
        id=Uri.decode(id);
        return id.startsWith("primary:")?(id.length()>8?id.substring(8):"Internal storage"):id;
    }
    @Override public void onDestroy(){listener=null;unregisterReceiver(noisy);audio.unregisterAudioDeviceCallback(audioDevices);io.shutdown();worker.execute(()->{release();audio.abandonAudioFocusRequest(focus);session.release();
        // Let a move in progress finish (and be recorded) before the database closes.
        try{io.awaitTermination(60,TimeUnit.SECONDS);}catch(InterruptedException ignored){}
        store.close();});worker.shutdown();super.onDestroy();}
}
