package com.qmedia.classifier;

import android.app.*;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.*;
import android.net.Uri;
import android.os.*;
import android.text.*;
import android.text.style.ForegroundColorSpan;
import android.util.TypedValue;
import android.view.*;
import android.widget.*;
import java.util.*;

public final class MainActivity extends Activity {
    private static final int SOURCE=10,CLASSIFY=11;
    private static final int BG=0xffF2F6FA,INK=0xff182D42,MUTED=0xff62758A,BLUE=0xff007FAD,RED=0xffC63D47,TEAL=0xff0F8C7E,AMBER=0xffB7791F;
    /** Text colour and pale background per genre, in PlayerService.GENRES order. */
    private static final int[][] GENRE_COLORS={
        {0xff546474,0xffECEFF3},{0xffD63A73,0xffFCE6EE},{0xff2563C9,0xffE2EBFB},{0xffA86A12,0xffFAEFD9},{0xffC8411E,0xffFBE6DF},
        {0xff7B3FE4,0xffEEE6FC},{0xffA3202B,0xffF8E1E3},{0xff0F8C7E,0xffDDF3EF},{0xff4F46B8,0xffE7E6F8},{0xff2F3B48,0xffDDE2E8}};
    private PlayerService service; private boolean bound,compact; private String pendingSource,pendingClassify,pendingGenre;
    private TextView title,folder,count,elapsed,duration,volume,log,lyricsSource;
    private Button play,classifyButton,restore,restoreMove;
    private ImageButton eye,modeButton,scopeButton,recentButton;
    private ScrollView scroll,lyricsScroll; private LinearLayout genres,lyricsPanel,lyricsLines;
    // Views resized by applyDensity(): lyrics mode narrows every control so the lyrics panel grows.
    private TextView brand,sourceCaption; private LinearLayout sourceText,now,times,transport,volumes,modes,bottomBar;
    private View sourceDivider,spaceTop,spaceSource,spaceCaption,spaceTitle,spaceTimes,spaceNow,spaceModes,spaceGenres,spaceAfterGenres;
    private Drawable classifyIcon,sourceIcon; private int titleSize=19;
    private String renderedMode="",renderedScope="";
    private Boolean renderedClassify;
    private Lyrics renderedLyrics; private int highlighted=-1; private long lyricsTouched;
    private PlayerService.State state=new PlayerService.State();
    private Typeface medium,bold;
    private final List<View> actions=new ArrayList<>();
    private final ServiceConnection connection=new ServiceConnection(){
        @Override public void onServiceConnected(ComponentName n,IBinder binder){service=((PlayerService.LocalBinder)binder).service();service.listen(MainActivity.this::render);submitPending();}
        @Override public void onServiceDisconnected(ComponentName n){service=null;}
    };
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        compact=getPreferences(0).getBoolean("compact",false);
        if(saved!=null){pendingSource=saved.getString("pendingSource");pendingClassify=saved.getString("pendingClassify");pendingGenre=saved.getString("pendingGenre");}
        medium=Typeface.create("sans-serif-medium",Typeface.NORMAL);bold=Typeface.create("sans-serif",Typeface.BOLD);
        buildUi();
        startForegroundService(new Intent(this,PlayerService.class));
    }
    @Override protected void onStart(){super.onStart();bound=bindService(new Intent(this,PlayerService.class),connection,BIND_AUTO_CREATE);}
    @Override protected void onStop(){if(service!=null)service.listen(null);if(bound){unbindService(connection);bound=false;}service=null;super.onStop();}
    @Override protected void onSaveInstanceState(Bundle out){super.onSaveInstanceState(out);out.putString("pendingSource",pendingSource);out.putString("pendingClassify",pendingClassify);out.putString("pendingGenre",pendingGenre);}

    // ---- view helpers ---------------------------------------------------------------------
    private int dp(float value){return (int)(value*getResources().getDisplayMetrics().density+.5f);}
    private GradientDrawable shape(int color){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(14));return d;}
    private Drawable background(int color){return new RippleDrawable(ColorStateList.valueOf(0x22182D42),shape(color),null);}
    private LinearLayout column(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    private TextView text(String value,int size,int color,boolean strong){TextView v=new TextView(this);v.setText(value);v.setTextSize(size);v.setTextColor(color);if(strong)v.setTypeface(bold);return v;}
    private TextView caption(String value,int color){TextView v=text(value,10,color,false);v.setTypeface(medium);v.setLetterSpacing(.12f);return v;}
    private View space(LinearLayout l,int size){View v=new View(this);l.addView(v,new LinearLayout.LayoutParams(1,dp(size)));return v;}
    private void height(View v,int size){ViewGroup.LayoutParams p=v.getLayoutParams();p.height=dp(size);v.setLayoutParams(p);}
    private void move(View v,LinearLayout to,int index,LinearLayout.LayoutParams p){((ViewGroup)v.getParent()).removeView(v);to.addView(v,index,p);}
    private void add(LinearLayout l,View v){l.addView(v,new LinearLayout.LayoutParams(-1,-2));}
    private LinearLayout row(LinearLayout parent){LinearLayout l=new LinearLayout(this);l.setGravity(Gravity.CENTER_VERTICAL);add(parent,l);return l;}
    private LinearLayout.LayoutParams slot(int height){LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(height),1);p.setMargins(dp(3),dp(3),dp(3),dp(3));return p;}
    /**
     * Centre a label exactly: one line, no extra font padding, no vertical padding. A label that
     * no longer fits shrinks (down to 9sp) instead of wrapping onto a clipped, off-centre second line.
     */
    private void centre(Button b,float size){
        b.setGravity(Gravity.CENTER);b.setIncludeFontPadding(false);b.setMaxLines(1);
        b.setAutoSizeTextTypeUniformWithConfiguration(9,Math.max(10,Math.round(size)),1,TypedValue.COMPLEX_UNIT_SP);
    }
    /** Text button: medium weight, slight tracking, explicit colours. */
    private Button button(LinearLayout row,String label,int fill,int ink,int height,float size,Runnable callback){
        Button b=new Button(this);b.setText(label);b.setTextSize(size);b.setAllCaps(false);b.setTypeface(medium);b.setLetterSpacing(.06f);
        b.setTextColor(ink);b.setBackground(background(fill));b.setStateListAnimator(null);b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(0);b.setMinimumHeight(0);b.setPadding(dp(6),0,dp(6),0);
        centre(b,size);row.addView(b,slot(height));b.setOnClickListener(v->callback.run());actions.add(b);return b;
    }
    private ImageButton icon(LinearLayout row,String description,Runnable callback){
        ImageButton b=new ImageButton(this);b.setScaleType(ImageView.ScaleType.CENTER);b.setPadding(0,0,0,0);b.setContentDescription(description);b.setTooltipText(description);
        row.addView(b,slot(50));b.setOnClickListener(v->callback.run());actions.add(b);return b;
    }
    private void style(ImageButton b,int drawable,int fill,int ink,String description){
        b.setImageResource(drawable);b.setImageTintList(ColorStateList.valueOf(ink));b.setBackground(background(fill));
        b.setContentDescription(description);b.setTooltipText(description);
    }
    private void withService(java.util.function.Consumer<PlayerService> action){if(service!=null)action.accept(service);}
    private LinearLayout card(LinearLayout parent){LinearLayout c=column();c.setPadding(dp(16),dp(14),dp(16),dp(14));c.setBackground(shape(Color.WHITE));c.setElevation(dp(1));add(parent,c);return c;}
    private void showText(CharSequence value){new AlertDialog.Builder(this).setMessage(value).setPositiveButton("Close",null).show();}
    private void fullText(TextView v){v.setOnLongClickListener(view->{showText(v.getTag()==null?v.getText():v.getTag().toString());return true;});}

    // ---- layout ---------------------------------------------------------------------------
    private void buildUi(){
        LinearLayout outer=column();outer.setBackgroundColor(BG);outer.setPadding(dp(12),dp(8),dp(12),dp(8));setContentView(outer);

        // Header: two-tone brand + CLASSIFY (box 1): stores the classify folder, path not displayed.
        LinearLayout header=row(outer);
        SpannableString brandText=new SpannableString("RingPlayer");brandText.setSpan(new ForegroundColorSpan(BLUE),4,10,0);
        brand=text("",24,INK,true);brand.setText(brandText);brand.setTypeface(Typeface.create("sans-serif",Typeface.BOLD));brand.setLetterSpacing(-.01f);brand.setGravity(Gravity.CENTER_VERTICAL);
        header.addView(brand,new LinearLayout.LayoutParams(0,dp(56),1));
        classifyButton=new Button(this);classifyButton.setAllCaps(false);classifyButton.setTypeface(medium);classifyButton.setLetterSpacing(.08f);classifyButton.setTextSize(13);
        classifyButton.setTextColor(Color.WHITE);classifyButton.setStateListAnimator(null);classifyButton.setMinWidth(0);classifyButton.setMinimumWidth(0);classifyButton.setPadding(dp(14),0,dp(16),0);
        classifyButton.setGravity(Gravity.CENTER);classifyButton.setIncludeFontPadding(false);classifyButton.setMaxLines(1);
        classifyIcon=getDrawable(R.drawable.ic_folder).mutate();classifyIcon.setTint(Color.WHITE);classifyIcon.setBounds(0,0,dp(18),dp(18));
        classifyButton.setCompoundDrawables(classifyIcon,null,null,null);classifyButton.setCompoundDrawablePadding(dp(8));
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-2,dp(48));cp.setMargins(dp(3),0,dp(3),0);header.addView(classifyButton,cp);
        classifyButton.setOnClickListener(v->pick(CLASSIFY));
        classifyButton.setOnLongClickListener(v->{showText(state.classifySet?"Classify folder:\n"+state.classifyFolder+"\n\nTap CLASSIFY to choose another folder.":"No classify folder yet. Tap CLASSIFY to choose one.");return true;});
        actions.add(classifyButton);

        scroll=new ScrollView(this);scroll.setFillViewport(false);outer.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout body=column();scroll.addView(body);spaceTop=space(body,8);

        // Source folder (box 2): tap to open the picker, chevron for the five recent folders.
        LinearLayout source=new LinearLayout(this);source.setGravity(Gravity.CENTER_VERTICAL);source.setBackground(shape(Color.WHITE));source.setElevation(dp(1));add(body,source);
        sourceText=column();sourceText.setGravity(Gravity.CENTER_VERTICAL);sourceText.setPadding(dp(16),dp(12),dp(8),dp(12));sourceText.setBackground(new RippleDrawable(ColorStateList.valueOf(0x22182D42),null,shape(Color.WHITE)));
        source.addView(sourceText,new LinearLayout.LayoutParams(0,-1,1));
        sourceCaption=caption("SOURCE FOLDER · TAP TO OPEN",MUTED);add(sourceText,sourceCaption);
        folder=text("Tap to choose a music folder",15,INK,true);folder.setSingleLine();folder.setEllipsize(TextUtils.TruncateAt.START);folder.setGravity(Gravity.CENTER_VERTICAL);add(sourceText,folder);
        sourceIcon=getDrawable(R.drawable.ic_folder).mutate();sourceIcon.setTint(BLUE);sourceIcon.setBounds(0,0,dp(18),dp(18));folder.setCompoundDrawablePadding(dp(10));
        sourceText.setOnClickListener(v->pick(SOURCE));
        sourceText.setOnLongClickListener(v->{showText(folder.getText());return true;});
        sourceDivider=new View(this);sourceDivider.setBackgroundColor(0xffDCE5EE);LinearLayout.LayoutParams dv=new LinearLayout.LayoutParams(dp(1),dp(32));source.addView(sourceDivider,dv);
        recentButton=new ImageButton(this);recentButton.setScaleType(ImageView.ScaleType.CENTER);recentButton.setPadding(0,0,0,0);style(recentButton,R.drawable.ic_chevron_down,Color.WHITE,BLUE,"Recent folders");
        recentButton.setBackground(new RippleDrawable(ColorStateList.valueOf(0x22182D42),null,shape(Color.WHITE)));
        source.addView(recentButton,new LinearLayout.LayoutParams(dp(56),dp(56)));recentButton.setOnClickListener(v->showRecent());

        spaceSource=space(body,12);now=card(body);
        LinearLayout cap=row(now);TextView label=caption("NOW PLAYING",BLUE);cap.addView(label,new LinearLayout.LayoutParams(0,-2,1));count=text("0 / 0",12,MUTED,false);cap.addView(count);
        spaceCaption=space(now,10);title=text("No track selected",19,INK,true);title.setSingleLine();title.setEllipsize(TextUtils.TruncateAt.END);fullText(title);add(now,title);
        spaceTitle=space(now,18);times=row(now);elapsed=text("00:00",14,INK,true);times.addView(elapsed,new LinearLayout.LayoutParams(0,-2,1));duration=text("00:00",14,MUTED,false);times.addView(duration);
        spaceTimes=space(now,12);transport=row(now);
        button(transport,"PREV",BG,BLUE,50,13,()->withService(PlayerService::previous));
        play=button(transport,"PLAY",BLUE,Color.WHITE,50,14,()->withService(PlayerService::toggle));play.setTypeface(bold);
        button(transport,"NEXT",BG,BLUE,50,13,()->withService(PlayerService::next));

        spaceNow=space(body,10);volumes=row(body);
        button(volumes,"VOL −",Color.WHITE,INK,50,13,()->withService(s->s.volume(-10)));
        volume=text("50%",14,MUTED,true);volume.setGravity(Gravity.CENTER);volume.setIncludeFontPadding(false);volumes.addView(volume,new LinearLayout.LayoutParams(0,dp(48),1));
        button(volumes,"VOL +",Color.WHITE,INK,50,13,()->withService(s->s.volume(10)));

        // One icon each: genres/lyrics, sequence/random, one song/whole singer.
        spaceModes=space(body,6);modes=row(body);
        eye=icon(modes,"Show or hide genres",()->setCompact(!compact));
        modeButton=icon(modes,"Sequential or random",()->withService(s->s.mode(renderedMode.equals("RANDOM")?"SEQ":"RANDOM")));
        scopeButton=icon(modes,"Move this song or the whole singer",()->withService(s->s.scope(renderedScope.equals("ONE")?"SINGER":"ONE")));

        spaceGenres=space(body,12);genres=column();add(body,genres);
        LinearLayout genreHead=row(genres);genreHead.addView(caption("MOVE TO GENRE",MUTED),new LinearLayout.LayoutParams(0,-2,1));genreHead.addView(caption("PLAYBACK CONTINUES",BLUE));
        space(genres,6);
        for(int i=0;i<PlayerService.GENRES.length;i+=2){LinearLayout r=row(genres);for(int j=i;j<i+2;j++){String genre=PlayerService.GENRES[j];
            Button g=button(r,genre,GENRE_COLORS[j][1],GENRE_COLORS[j][0],46,15,()->classify(genre));g.setTypeface(bold);g.setLetterSpacing(.02f);}}
        spaceAfterGenres=space(body,8);

        // Lyrics replace the genre grid while genres are hidden.
        lyricsPanel=column();lyricsPanel.setBackground(shape(Color.WHITE));lyricsPanel.setPadding(dp(16),dp(12),dp(16),dp(4));
        LinearLayout lyricsHead=row(lyricsPanel);lyricsHead.addView(caption("LYRICS",BLUE),new LinearLayout.LayoutParams(0,-2,1));lyricsSource=caption("",MUTED);lyricsHead.addView(lyricsSource);
        lyricsScroll=new ScrollView(this);lyricsScroll.setVerticalFadingEdgeEnabled(true);lyricsScroll.setFadingEdgeLength(dp(36));
        lyricsLines=column();lyricsLines.setPadding(0,dp(8),0,dp(8));lyricsScroll.addView(lyricsLines);
        lyricsPanel.addView(lyricsScroll,new LinearLayout.LayoutParams(-1,0,1));
        lyricsScroll.setOnTouchListener((v,e)->{lyricsTouched=SystemClock.uptimeMillis();return false;});
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,0,1);lp.setMargins(0,0,0,dp(8));outer.addView(lyricsPanel,lp);

        log=text("Tap SOURCE FOLDER to choose music",12,0xff276648,false);log.setPadding(dp(12),dp(10),dp(12),dp(10));log.setBackground(shape(0xffE2F2E9));log.setMaxLines(2);log.setEllipsize(TextUtils.TruncateAt.END);fullText(log);add(outer,log);space(outer,4);
        // Smaller bottom bar: delete current, undo the last genre move, restore the last deletion.
        bottomBar=row(outer);
        button(bottomBar,"DEL",0xffFCE8E9,0xffAC3540,40,12,()->withService(PlayerService::deleteCurrent));
        restoreMove=button(bottomBar,"RESTORE MOVE",0xffEEE6FC,0xff6B36C9,40,12,()->withService(PlayerService::restoreMove));
        restore=button(bottomBar,"RESTORE",0xffDDF3EF,TEAL,40,12,()->withService(PlayerService::restore));
        setCompact(compact);
    }
    private void setCompact(boolean value){
        compact=value;
        genres.setVisibility(value?View.GONE:View.VISIBLE);lyricsPanel.setVisibility(value?View.VISIBLE:View.GONE);
        // Compact: controls take their natural height and lyrics fill the rest.
        scroll.setLayoutParams(new LinearLayout.LayoutParams(-1,value?-2:0,value?0:1));
        applyDensity(value);
        style(eye,value?R.drawable.ic_eye_off:R.drawable.ic_eye,value?BLUE:Color.WHITE,value?Color.WHITE:INK,value?"Lyrics shown · tap to show genres":"Genres shown · tap to show lyrics");
        getPreferences(0).edit().putBoolean("compact",value).apply();
        renderedLyrics=null;if(service!=null)render(state);
    }
    /**
     * Lyrics mode (c) narrows every control so the lyrics panel takes the freed height
     * (design/android12-lyrics-expanded.svg): header 56→44 dp, source card one line, elapsed and
     * total times either side of PREV/PAUSE/NEXT, volume and the three toggles in one row, a
     * one-line log and a lower bottom bar. Genre mode keeps the full-size layout.
     */
    private void applyDensity(boolean c){
        height(brand,c?44:56);brand.setTextSize(c?20:24);
        height(classifyButton,c?40:48);classifyButton.setTextSize(c?12:13);
        classifyIcon.setBounds(0,0,dp(c?16:18),dp(c?16:18));classifyButton.setCompoundDrawables(classifyIcon,null,null,null);
        height(spaceTop,c?6:8);

        // Source card: a folder icon replaces the caption line.
        sourceCaption.setVisibility(c?View.GONE:View.VISIBLE);
        sourceText.setPadding(dp(c?14:16),dp(c?8:12),dp(8),dp(c?8:12));
        folder.setTextSize(c?14:15);folder.setCompoundDrawables(c?sourceIcon:null,null,null,null);
        height(sourceDivider,c?24:32);
        LinearLayout.LayoutParams rp=(LinearLayout.LayoutParams)recentButton.getLayoutParams();rp.width=rp.height=dp(c?44:56);recentButton.setLayoutParams(rp);
        height(spaceSource,c?8:12);

        // Now playing: smaller title; the times move beside the transport buttons.
        now.setPadding(dp(c?14:16),dp(c?10:14),dp(c?14:16),dp(c?8:14));
        count.setTextSize(c?11:12);height(spaceCaption,c?4:10);
        titleSize=c?16:19;title.setTag(null);fitTitle(title.getText().toString());
        elapsed.setTextSize(c?12:14);duration.setTextSize(c?12:14);
        if(c&&elapsed.getParent()==times){
            LinearLayout.LayoutParams ep=new LinearLayout.LayoutParams(-2,-2);ep.setMarginEnd(dp(2));move(elapsed,transport,0,ep);
            LinearLayout.LayoutParams tp=new LinearLayout.LayoutParams(-2,-2);tp.setMarginStart(dp(2));move(duration,transport,transport.getChildCount(),tp);
        }else if(!c&&elapsed.getParent()==transport){
            move(elapsed,times,0,new LinearLayout.LayoutParams(0,-2,1));move(duration,times,1,new LinearLayout.LayoutParams(-2,-2));
        }
        times.setVisibility(c?View.GONE:View.VISIBLE);spaceTitle.setVisibility(c?View.GONE:View.VISIBLE);height(spaceTimes,c?6:12);
        for(int i=0;i<transport.getChildCount();i++){View v=transport.getChildAt(i);if(v instanceof Button){height(v,c?42:50);((Button)v).setAutoSizeTextTypeUniformWithConfiguration(9,v==play?(c?13:14):(c?12:13),1,TypedValue.COMPLEX_UNIT_SP);}}

        // Volume and the three toggles share one row; an 8 dp gap separates the two groups.
        height(spaceNow,c?8:10);
        ImageButton[] toggles={eye,modeButton,scopeButton};
        for(int i=0;i<toggles.length;i++){
            LinearLayout.LayoutParams p=slot(c?42:50);if(c&&i==0)p.setMarginStart(dp(11));
            move(toggles[i],c?volumes:modes,c?volumes.getChildCount():i,p);
        }
        modes.setVisibility(c?View.GONE:View.VISIBLE);spaceModes.setVisibility(c?View.GONE:View.VISIBLE);
        for(int i=0;i<volumes.getChildCount();i++){View v=volumes.getChildAt(i);if(v instanceof Button){height(v,c?42:50);((Button)v).setAutoSizeTextTypeUniformWithConfiguration(9,c?12:13,1,TypedValue.COMPLEX_UNIT_SP);}}
        volume.setTextSize(c?12:14);height(volume,c?42:48);
        height(spaceGenres,c?8:12);spaceAfterGenres.setVisibility(c?View.GONE:View.VISIBLE);

        // One-line log and a lower bottom bar.
        log.setTextSize(c?11:12);log.setPadding(dp(12),dp(c?7:10),dp(12),dp(c?7:10));log.setMaxLines(c?1:2);
        for(int i=0;i<bottomBar.getChildCount();i++)height(bottomBar.getChildAt(i),c?38:40);
    }
    private void classify(String genre){
        if(!state.classifySet){pendingGenre=genre;Toast.makeText(this,"Choose the classify folder first",Toast.LENGTH_SHORT).show();pick(CLASSIFY);return;}
        withService(s->s.classify(genre));
    }
    private void showRecent(){
        PopupMenu menu=new PopupMenu(this,recentButton,Gravity.END);
        Menu m=menu.getMenu();
        String root=state.recent.isEmpty()?"":state.recent.get(0);
        for(int i=0;i<state.recent.size();i++)m.add(0,i,i,(i==0&&state.total+state.index>0?"✓  ":"     ")+state.recentLabels.get(i));
        if(state.recent.isEmpty())m.add(0,-2,0,"No recent folders").setEnabled(false);
        m.add(1,-1,99,"Choose another folder…");
        menu.setOnMenuItemClickListener(item->{
            if(item.getItemId()==-1){pick(SOURCE);return true;}
            if(item.getItemId()<0)return true;
            String uri=state.recent.get(item.getItemId());
            if(uri.equals(root)&&item.getItemId()==0)return true;
            if(hasGrant(uri))withService(s->s.open(uri));
            else{Toast.makeText(this,"Access to this folder expired. Choose it again.",Toast.LENGTH_LONG).show();withService(s->s.forgetRecent(uri));pick(SOURCE);}
            return true;
        });
        menu.show();
    }
    private boolean hasGrant(String uri){
        for(UriPermission p:getContentResolver().getPersistedUriPermissions())if(p.getUri().toString().equals(uri)&&p.isReadPermission()&&p.isWritePermission())return true;
        return false;
    }

    // ---- rendering ------------------------------------------------------------------------
    private void fitTitle(String value){
        if(value.equals(title.getTag()))return;
        title.setText(value);
        title.setTag(value);title.post(()->{
            int available=title.getWidth()-title.getPaddingLeft()-title.getPaddingRight();if(available<=0)return;
            title.setTextSize(titleSize);title.setLetterSpacing(0);
            for(float spacing=0;spacing>=-.06f&&title.getPaint().measureText(value)>available;spacing-=.02f)title.setLetterSpacing(spacing);
            for(int size=titleSize-1;size>=12&&title.getPaint().measureText(value)>available;size--)title.setTextSize(size);
        });
    }
    private static String time(int ms){int seconds=ms/1000;return String.format(Locale.US,"%02d:%02d",seconds/60,seconds%60);}
    private void updateText(TextView view,String value){if(!value.contentEquals(view.getText()))view.setText(value);}
    private void render(PlayerService.State s){
        state=s;
        fitTitle(s.title);updateText(folder,s.folder);updateText(count,String.format(Locale.US,"%d / %d",s.index,s.total));
        updateText(elapsed,time(s.position));updateText(duration,time(s.duration));updateText(volume,String.format(Locale.US,"%d%%",s.volume));updateText(play,s.playing?"PAUSE":"PLAY");updateText(log,s.log);log.setTag(s.log);
        if(!renderedMode.equals(s.mode)){renderedMode=s.mode;boolean random=s.mode.equals("RANDOM");
            style(modeButton,random?R.drawable.ic_shuffle:R.drawable.ic_repeat,random?RED:Color.WHITE,random?Color.WHITE:BLUE,random?"Random · tap for sequential":"Sequential · tap for random");}
        if(!renderedScope.equals(s.scope)){renderedScope=s.scope;boolean singer=s.scope.equals("SINGER");
            style(scopeButton,singer?R.drawable.ic_people:R.drawable.ic_person,singer?TEAL:Color.WHITE,singer?Color.WHITE:TEAL,singer?"Move all songs by this singer · tap for this song only":"Move this song only · tap for the whole singer");}
        if(renderedClassify==null||renderedClassify!=s.classifySet){renderedClassify=s.classifySet;
            classifyButton.setText(s.classifySet?"CLASSIFY":"SET CLASSIFY");classifyButton.setBackground(background(s.classifySet?BLUE:AMBER));}
        updateText(restore,s.retained>0?"RESTORE ("+s.retained+")":"RESTORE");
        restore.setAlpha(s.retained>0?1f:.5f);restoreMove.setAlpha(s.moves>0?1f:.5f);
        for(View b:actions)if(b.isEnabled()==s.busy)b.setEnabled(!s.busy);
        if(compact)renderLyrics(s);
    }
    private TextView lyricLine(String value,int color){
        TextView v=text(value.isEmpty()?" ":value,17,color,false);v.setGravity(Gravity.CENTER_HORIZONTAL);v.setPadding(dp(4),dp(5),dp(4),dp(5));v.setLineSpacing(0,1.1f);return v;
    }
    /** Current line: blue, bold, 19sp; the lines either side: dark; the rest: muted. */
    private boolean lyricStyle(int i,int color,boolean current){
        if(i<0||i>=lyricsLines.getChildCount())return false;
        TextView v=(TextView)lyricsLines.getChildAt(i);v.setTextColor(color);v.setTypeface(current?bold:Typeface.DEFAULT);v.setTextSize(current?19:17);return true;
    }
    private void renderLyrics(PlayerService.State s){
        Lyrics l=s.lyrics;
        if(l!=renderedLyrics){
            renderedLyrics=l;highlighted=-1;lyricsLines.removeAllViews();lyricsScroll.scrollTo(0,0);
            updateText(lyricsSource,l.empty()?"":l.source+(l.timed?" · SYNCED":""));
            if(l.empty()){
                TextView none=lyricLine(s.title.equals("No track selected")?"No track selected":"No lyrics for this song",MUTED);none.setPadding(dp(4),dp(28),dp(4),dp(4));add(lyricsLines,none);
                TextView hint=text("Put Song.lrc beside Song.mp3, or embed lyrics in the file.",12,MUTED,false);hint.setGravity(Gravity.CENTER_HORIZONTAL);add(lyricsLines,hint);
            }else for(Lyrics.Line line:l.lines)add(lyricsLines,lyricLine(line.text,l.timed?MUTED:INK));
        }
        if(l.empty())return;
        boolean userScrolling=SystemClock.uptimeMillis()-lyricsTouched<3500;
        if(l.timed){
            int at=l.lineAt(s.position);
            if(at!=highlighted){
                for(int i=highlighted-1;i<=highlighted+1;i++)lyricStyle(i,MUTED,false);
                highlighted=at;lyricStyle(at-1,INK,false);lyricStyle(at+1,INK,false);
                if(lyricStyle(at,BLUE,true)){TextView cur=(TextView)lyricsLines.getChildAt(at);
                    if(!userScrolling)cur.post(()->lyricsScroll.smoothScrollTo(0,Math.max(0,cur.getTop()+cur.getHeight()/2-lyricsScroll.getHeight()/2)));}
            }
        }else if(!userScrolling&&s.duration>0){
            int range=lyricsLines.getHeight()-lyricsScroll.getHeight();
            int target=range<=0?0:(int)((long)range*s.position/s.duration);
            if(Math.abs(target-lyricsScroll.getScrollY())>2)lyricsScroll.smoothScrollTo(0,target);
        }
    }

    // ---- folders --------------------------------------------------------------------------
    private void submitPending(){
        if(service==null)return;
        if(pendingClassify!=null){String c=pendingClassify;pendingClassify=null;service.setClassify(c);
            if(pendingGenre!=null){String g=pendingGenre;pendingGenre=null;service.classify(g);}}
        if(pendingSource!=null){String source=pendingSource;pendingSource=null;service.open(source);}
    }
    private void pick(int code){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION|Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        try{startActivityForResult(i,code);}catch(ActivityNotFoundException e){showText("No folder picker is available on this device.");}
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=SOURCE&&request!=CLASSIFY)return;
        if(result!=RESULT_OK||data==null||data.getData()==null){if(request==CLASSIFY)pendingGenre=null;return;}
        Uri uri=data.getData();
        try{
            int flags=data.getFlags()&(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            if(flags!=(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION))throw new SecurityException("Folder must allow writing");
            getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            if(request==SOURCE)pendingSource=uri.toString();else pendingClassify=uri.toString();
            submitPending();
        }catch(Exception e){pendingGenre=null;new AlertDialog.Builder(this).setTitle("Folder access failed").setMessage(e.getMessage()).setPositiveButton("Close",null).show();}
    }
}
