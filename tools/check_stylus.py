"""jpmorpixels Sims 2 stylus selfcheck adapted for Stronghold; no APK build."""
import os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
JDK=Path(os.environ.get("JAVA_HOME",r"C:\Portable\jdk-24.0.1"))
EXE=".exe" if os.name=="nt" else ""
STUBS={
'android/content/Context.java': """package android.content;
public class Context {public android.content.res.Resources getResources(){return new android.content.res.Resources();}}""",
'android/content/res/Resources.java': """package android.content.res;
public class Resources {public android.util.DisplayMetrics getDisplayMetrics(){return new android.util.DisplayMetrics();}}""",
'android/util/DisplayMetrics.java': """package android.util; public class DisplayMetrics {public float density=2;}""",
'android/os/Looper.java': """package android.os; public class Looper {public static Looper getMainLooper(){return new Looper();}}""",
'android/os/SystemClock.java': """package android.os; public class SystemClock {public static long uptimeMillis(){return Handler.now;}}""",
'android/os/Handler.java': """package android.os;
import java.util.*;
public class Handler {
    public static long now=1000;
    static final class Job {final Runnable r;final long at;final long order;Job(Runnable r,long at,long order){this.r=r;this.at=at;this.order=order;}}
    static final List<Job> jobs=new ArrayList<>();static long serial;
    public Handler(Looper l){}
    public boolean postDelayed(Runnable r,long delay){jobs.add(new Job(r,now+Math.max(0,delay),serial++));return true;}
    public void removeCallbacks(Runnable r){jobs.removeIf(j->j.r==r);}
    public static void advance(long ms){
        long end=now+ms;
        while(true){
            Job next=null;for(Job j:jobs)if(j.at<=end&&(next==null||j.at<next.at||j.at==next.at&&j.order<next.order))next=j;
            if(next==null)break;jobs.remove(next);now=Math.max(now,next.at);next.r.run();
        }
        now=end;
    }
}""",
'android/view/View.java': """package android.view;
public class View {
    public interface OnTouchListener {boolean onTouch(View v,MotionEvent e);}
    public interface OnHoverListener {boolean onHover(View v,MotionEvent e);}
    private final android.content.Context context;public View(android.content.Context c){context=c;}
    public android.content.Context getContext(){return context;}
    public int width=2000,height=1000;
    public int getWidth(){return width;}public int getHeight(){return height;}
    public boolean dispatchTouchEvent(MotionEvent e){if(touchListener.onTouch(this,e))return true;org.stronghold.port.StylusCheck.fingers++;return true;}
    public OnTouchListener touchListener;public OnHoverListener hoverListener;
    public void setOnTouchListener(OnTouchListener l){touchListener=l;}
    public void setOnHoverListener(OnHoverListener l){hoverListener=l;}
}""",
'android/view/MotionEvent.java': """package android.view;
public class MotionEvent {
    public static final int ACTION_DOWN=0,ACTION_UP=1,ACTION_MOVE=2,ACTION_CANCEL=3,ACTION_POINTER_DOWN=5,ACTION_POINTER_UP=6,
        ACTION_HOVER_MOVE=7,ACTION_HOVER_ENTER=9,ACTION_HOVER_EXIT=10,ACTION_BUTTON_PRESS=11,ACTION_BUTTON_RELEASE=12;
    public static final int TOOL_TYPE_UNKNOWN=0,TOOL_TYPE_FINGER=1,TOOL_TYPE_STYLUS=2,TOOL_TYPE_MOUSE=3,TOOL_TYPE_ERASER=4;
    public static final int BUTTON_PRIMARY=1,BUTTON_SECONDARY=2,BUTTON_STYLUS_PRIMARY=32,BUTTON_STYLUS_SECONDARY=64;
    final int action,index,buttons;final int[] ids,tools;final float[] xs,ys;
    public MotionEvent(int action,int index,int buttons,int[] ids,int[] tools,float[] xs,float[] ys){
        this.action=action;this.index=index;this.buttons=buttons;this.ids=ids;this.tools=tools;this.xs=xs;this.ys=ys;}
    public static MotionEvent obtain(MotionEvent e){return new MotionEvent(e.action,e.index,e.buttons,e.ids.clone(),e.tools.clone(),e.xs.clone(),e.ys.clone());}
    public void recycle(){}
    public int getActionMasked(){return action;}public int getActionIndex(){return index;}public int getButtonState(){return buttons;}
    public int getToolType(int i){return tools[i];}public int getPointerId(int i){return ids[i];}public int getPointerCount(){return ids.length;}
    public float getX(){return xs[0];}public float getY(){return ys[0];}public float getX(int i){return xs[i];}public float getY(int i){return ys[i];}
    public int findPointerIndex(int id){for(int i=0;i<ids.length;i++)if(ids[i]==id)return i;return -1;}
}""",
'android/view/ViewConfiguration.java': """package android.view; public class ViewConfiguration { public static ViewConfiguration get(android.content.Context c){return new ViewConfiguration();} public int getScaledTouchSlop(){return 16;} }""",
'org/stronghold/port/TouchLayer.java': """package org.stronghold.port;
final class TouchLayer extends android.view.View implements StylusInput.Host {
 boolean accepts=true,fingerCursor;int releases,edges,clears;StylusInput input;
 TouchLayer(android.content.Context c){super(c);}
 public boolean acceptsStylus(){return accepts;} public boolean fingerOwnsCursor(){return fingerCursor;}
 public void clearEdges(){edges=0;clears++;}
 public void releaseFingerInput(){releases++;} public void move(float x,float y){GameActivity.nativeMouseMove(x,y,false);}
 public void button(int b,boolean d){GameActivity.nativeMouseButton(b,d);} public void grab(float x,float y,float dx,float dy){GameActivity.events.add("grab");}
}""",
'org/stronghold/port/GameActivity.java': """package org.stronghold.port;
import java.util.*;
final class GameActivity {
    static final List<String> events=new ArrayList<>();static int hitKind=2,context=128;static long token=0,size=1000,epoch=1;
    static long nativeTouchGameSize(){return size;}
    static long nativeTouchLayoutEpoch(){return epoch;}
    static int nativeTouchContext(){return context;}
    static long nativeTouchToolToken(){return token;}
    static boolean nativeTouchPan(float fx,float fy,float tx,float ty){events.add(String.format(Locale.ROOT,"pan %.3f %.3f %.3f %.3f",fx,fy,tx,ty));return true;}
    static void nativeTouchCameraContact(boolean active){events.add("camera "+(active?"on":"off"));}
    static void nativeMouseMove(float x,float y,boolean relative){events.add(String.format(Locale.ROOT,"move %.3f %.3f%s",x,y,relative?" rel":""));}
    static void nativeMouseButton(int button,boolean down){events.add((button==0?"left ":button==1?"right ":"button"+button+" ")+(down?"down":"up"));}
    static int nativeTouchHitKind(float x,float y){return hitKind;}
    static void touchTextRequested(float x,float y){events.add(String.format(Locale.ROOT,"text %.3f %.3f",x,y));}
}""",
}
CHECK=r"""package org.stronghold.port;
import android.os.Handler;import android.view.MotionEvent;import java.util.*;
public class StylusCheck {
    static final int PEN=MotionEvent.TOOL_TYPE_STYLUS,FINGER=MotionEvent.TOOL_TYPE_FINGER,SIDE=MotionEvent.BUTTON_STYLUS_PRIMARY;
    public static int fingers;
    static TouchLayer t;
    static MotionEvent one(int action,int tool,int buttons,float x,float y){return new MotionEvent(action,0,buttons,new int[]{0},new int[]{tool},new float[]{x},new float[]{y});}
    static boolean touch(MotionEvent e){return t.touchListener.onTouch(t,e);}
    static boolean hover(int action,int buttons,float x,float y){return t.hoverListener.onHover(t,one(action,PEN,buttons,x,y));}
    static List<String> buttons(){List<String> r=new ArrayList<>();for(String s:GameActivity.events)if(!s.startsWith("move"))r.add(s);return r;}
    static void expect(List<String> actual,String... wanted){if(!actual.equals(Arrays.asList(wanted)))throw new AssertionError("expected "+Arrays.asList(wanted)+" got "+actual);}
    static void fresh(){Handler.advance(10000);t=new TouchLayer(new android.content.Context());t.input=new StylusInput(t,t);t.setOnTouchListener(t.input);t.setOnHoverListener(t.input);GameActivity.events.clear();}
    static void hoverOnlyMoves(){
        fresh();
        assert hover(MotionEvent.ACTION_HOVER_ENTER,0,500,250);
        assert hover(MotionEvent.ACTION_HOVER_MOVE,0,1000,500);
        assert hover(MotionEvent.ACTION_HOVER_MOVE,0,1500,750);
        assert hover(MotionEvent.ACTION_HOVER_EXIT,0,1500,750);
        Handler.advance(500);
        expect(GameActivity.events,"move 0.250 0.250","move 0.500 0.500","move 0.750 0.750");
        // A mouse's hover is not the pen's.
        assert !t.hoverListener.onHover(t,one(MotionEvent.ACTION_HOVER_MOVE,MotionEvent.TOOL_TYPE_MOUSE,0,10,10));
    }
    static void steadyHoverTap(){
        fresh();
        hover(MotionEvent.ACTION_HOVER_ENTER,0,800,400);Handler.advance(200);hover(MotionEvent.ACTION_HOVER_EXIT,0,800,400);
        GameActivity.events.clear();
        assert touch(one(MotionEvent.ACTION_DOWN,PEN,0,802,401));
        expect(buttons(),"left down");                          // the cursor rested there: no wait
        Handler.advance(20);assert touch(one(MotionEvent.ACTION_UP,PEN,0,802,401));
        expect(buttons(),"left down");                          // a quick tap is held for the game's frames
        Handler.advance(69);expect(buttons(),"left down");
        Handler.advance(1);expect(buttons(),"left down","left up");
        assert t.releases==1:"a pen contact ends what a finger gesture left";
    }
    static void tapWithoutHoverSettles(){
        fresh();
        assert touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));
        expect(GameActivity.events,"move 0.500 0.500");          // cursor first, press once the game can pick there
        Handler.advance(49);expect(buttons());
        Handler.advance(1);expect(buttons(),"left down");
        Handler.advance(100);touch(one(MotionEvent.ACTION_UP,PEN,0,1000,500));
        expect(buttons(),"left down","left up");
    }
    static void upBeforeSettlePresses(){
        fresh();
        touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));Handler.advance(10);
        touch(one(MotionEvent.ACTION_MOVE,PEN,0,1100,500));      // no cursor motion before the press
        touch(one(MotionEvent.ACTION_UP,PEN,0,1100,500));
        expect(GameActivity.events,"move 0.500 0.500","left down","move 0.550 0.500");
        Handler.advance(89);expect(buttons(),"left down");Handler.advance(1);expect(buttons(),"left down","left up");
    }
    static void penDrag(){
        fresh();
        hover(MotionEvent.ACTION_HOVER_MOVE,0,400,400);Handler.advance(100);GameActivity.events.clear();
        touch(one(MotionEvent.ACTION_DOWN,PEN,0,400,400));
        for(int x=420;x<=600;x+=60)touch(one(MotionEvent.ACTION_MOVE,PEN,0,x,400));
        Handler.advance(200);touch(one(MotionEvent.ACTION_UP,PEN,0,600,400));
        expect(GameActivity.events,"move 0.200 0.400","left down","move 0.210 0.400","move 0.240 0.400","move 0.270 0.400","move 0.300 0.400","move 0.300 0.400","left up");
    }
    static void fingersStayTouchLayers(){
        fresh();
        assert !touch(one(MotionEvent.ACTION_DOWN,FINGER,0,100,100));
        assert !touch(one(MotionEvent.ACTION_MOVE,FINGER,0,300,100));
        assert !touch(one(MotionEvent.ACTION_UP,FINGER,0,300,100));
        Handler.advance(500);expect(GameActivity.events);assert t.releases==0;
        // While a finger gesture or its posted click owns the cursor the hover does not move it.
        t.fingerCursor=true;hover(MotionEvent.ACTION_HOVER_MOVE,0,10,10);expect(GameActivity.events);t.fingerCursor=false;
    }
    static void sideButtonContactIsRight(){
        fresh();
        hover(MotionEvent.ACTION_HOVER_ENTER,0,600,300);Handler.advance(100);GameActivity.events.clear();
        touch(one(MotionEvent.ACTION_DOWN,PEN,SIDE,600,300));Handler.advance(150);touch(one(MotionEvent.ACTION_UP,PEN,SIDE,600,300));
        expect(buttons(),"right down","right up");
        // Lifting with the button still held is not a new press.
        hover(MotionEvent.ACTION_HOVER_ENTER,SIDE,600,300);hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,600,300);
        hover(MotionEvent.ACTION_HOVER_MOVE,0,600,300);Handler.advance(500);
        expect(buttons(),"right down","right up");
        // Some pens report the side button as the secondary button.
        GameActivity.events.clear();touch(one(MotionEvent.ACTION_DOWN,PEN,MotionEvent.BUTTON_SECONDARY,600,300));
        Handler.advance(150);touch(one(MotionEvent.ACTION_UP,PEN,MotionEvent.BUTTON_SECONDARY,600,300));
        expect(buttons(),"right down","right up");
    }
    static void hoverSideButtonClicks(){
        fresh();
        hover(MotionEvent.ACTION_HOVER_ENTER,0,600,300);hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,600,300);
        expect(GameActivity.events,"move 0.300 0.300","move 0.300 0.300","right down");
        hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,610,300);hover(MotionEvent.ACTION_HOVER_MOVE,0,610,300);
        expect(buttons(),"right down","right up");
        // Held side button, then the pen touches: one right press carried into the contact, not two.
        GameActivity.events.clear();
        hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,610,300);hover(MotionEvent.ACTION_HOVER_EXIT,SIDE,610,300);Handler.advance(5);
        touch(one(MotionEvent.ACTION_DOWN,PEN,SIDE,610,300));touch(one(MotionEvent.ACTION_MOVE,PEN,SIDE,700,300));
        Handler.advance(200);touch(one(MotionEvent.ACTION_UP,PEN,SIDE,700,300));Handler.advance(500);
        expect(buttons(),"right down","right up");
        // Held side button and the pen leaving the screen's range: released after the exit grace.
        GameActivity.events.clear();
        hover(MotionEvent.ACTION_HOVER_ENTER,0,610,300);hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,610,300);hover(MotionEvent.ACTION_HOVER_EXIT,SIDE,610,300);
        Handler.advance(119);expect(buttons(),"right down");Handler.advance(1);expect(buttons(),"right down","right up");
    }
    static void blockedSendsNothing(){
        fresh();t.accepts=false;
        assert hover(MotionEvent.ACTION_HOVER_MOVE,0,500,500);
        assert !touch(one(MotionEvent.ACTION_DOWN,PEN,0,500,500)):"a blocked stream goes to TouchLayer, which discards it";
        assert !touch(one(MotionEvent.ACTION_UP,PEN,0,500,500));
        Handler.advance(500);expect(GameActivity.events);
        // Blocked during a contact: the press is released at once and the rest of the stream ignored.
        fresh();hover(MotionEvent.ACTION_HOVER_MOVE,0,500,500);Handler.advance(100);GameActivity.events.clear();
        touch(one(MotionEvent.ACTION_DOWN,PEN,0,500,500));t.accepts=false;
        touch(one(MotionEvent.ACTION_MOVE,PEN,0,700,500));touch(one(MotionEvent.ACTION_UP,PEN,0,700,500));Handler.advance(500);
        expect(GameActivity.events,"move 0.250 0.500","left down","left up");
        // Blocked while the press still waits for the cursor to settle: no press at all.
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,500,500));t.accepts=false;Handler.advance(100);
        expect(buttons());t.accepts=true;touch(one(MotionEvent.ACTION_UP,PEN,0,500,500));Handler.advance(500);expect(buttons());
        // A cancelled stream releases its press.
        fresh();hover(MotionEvent.ACTION_HOVER_MOVE,0,500,500);Handler.advance(100);GameActivity.events.clear();
        touch(one(MotionEvent.ACTION_DOWN,PEN,0,500,500));touch(one(MotionEvent.ACTION_CANCEL,PEN,0,500,500));
        expect(buttons(),"left down","left up");
    }
    static void penJoinsFingerGesture(){
        fresh();
        assert !touch(one(MotionEvent.ACTION_DOWN,FINGER,0,100,900));
        MotionEvent join=new MotionEvent(MotionEvent.ACTION_POINTER_DOWN,1,0,new int[]{0,1},new int[]{FINGER,PEN},new float[]{100,1000},new float[]{900,500});
        assert touch(join)&&t.releases==1:"the finger gesture is cancelled";
        Handler.advance(50);
        assert touch(new MotionEvent(MotionEvent.ACTION_MOVE,0,0,new int[]{0,1},new int[]{FINGER,PEN},new float[]{300,1100},new float[]{900,500}));
        assert touch(new MotionEvent(MotionEvent.ACTION_POINTER_UP,1,0,new int[]{0,1},new int[]{FINGER,PEN},new float[]{300,1100},new float[]{900,500}));
        Handler.advance(100);
        assert touch(one(MotionEvent.ACTION_UP,FINGER,0,300,900)):"the rest of the stream stays the pen's";
        expect(GameActivity.events,"move 0.500 0.500","left down","move 0.550 0.500","move 0.550 0.500","left up");
    }
    static void exitClearsEdges(){
        fresh();hover(MotionEvent.ACTION_HOVER_MOVE,0,0,0);t.edges=1;
        hover(MotionEvent.ACTION_HOVER_EXIT,0,0,0);assert t.edges==0;
        t.edges=1;t.input.cancel();assert t.edges==0;
    }
    static void rapidStreamsKeepHold(){
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));
        Handler.advance(10);touch(one(MotionEvent.ACTION_UP,PEN,0,1000,500));
        touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));touch(one(MotionEvent.ACTION_UP,PEN,0,1000,500));
        Handler.advance(129);expect(buttons(),"left down");
        Handler.advance(1);expect(buttons(),"left down","left up","left down");
        Handler.advance(89);expect(buttons(),"left down","left up","left down");
        Handler.advance(1);expect(buttons(),"left down","left up","left down","left up");
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));Handler.advance(50);
        touch(one(MotionEvent.ACTION_UP,PEN,0,1000,500));fingers=0;
        assert touch(one(MotionEvent.ACTION_DOWN,FINGER,0,10,10));
        assert touch(one(MotionEvent.ACTION_UP,FINGER,0,10,10));
        Handler.advance(89);expect(buttons(),"left down");assert fingers==0;
        Handler.advance(1);expect(buttons(),"left down","left up");assert fingers==2;
    }
    public static void main(String[] args){
        exitClearsEdges();rapidStreamsKeepHold();
        hoverOnlyMoves();steadyHoverTap();tapWithoutHoverSettles();penDrag();fingersStayTouchLayers();blockedSendsNothing();penJoinsFingerGesture();
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,1000,500));Handler.advance(10);touch(one(MotionEvent.ACTION_UP,PEN,0,1000,500));Handler.advance(39);expect(buttons());Handler.advance(1);expect(buttons(),"left down");Handler.advance(89);expect(buttons(),"left down");Handler.advance(1);expect(buttons(),"left down","left up");
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,SIDE,400,400));touch(one(MotionEvent.ACTION_UP,PEN,SIDE,400,400));Handler.advance(140);expect(buttons(),"right down","right up");
        fresh();hover(MotionEvent.ACTION_HOVER_ENTER,0,400,400);hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,400,400);hover(MotionEvent.ACTION_HOVER_MOVE,0,400,400);expect(buttons(),"right down","right up");
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,SIDE,400,400));touch(one(MotionEvent.ACTION_MOVE,PEN,SIDE,500,400));expect(buttons(),"grab");t.input.cancel();touch(one(MotionEvent.ACTION_MOVE,PEN,SIDE,600,400));Handler.advance(500);expect(buttons(),"grab");
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,400,400));t.input.cancel();Handler.advance(500);expect(buttons());
        fresh();touch(one(MotionEvent.ACTION_DOWN,PEN,0,400,400));Handler.advance(50);t.input.cancel();Handler.advance(500);expect(buttons(),"left down","left up");
        fresh();hover(MotionEvent.ACTION_HOVER_ENTER,0,400,400);hover(MotionEvent.ACTION_HOVER_MOVE,SIDE,400,400);assert !touch(one(MotionEvent.ACTION_DOWN,FINGER,0,800,600));expect(buttons(),"right down","right up");
        fresh();hover(MotionEvent.ACTION_HOVER_ENTER,0,400,400);hover(MotionEvent.ACTION_BUTTON_PRESS,SIDE,400,400);hover(MotionEvent.ACTION_HOVER_EXIT,SIDE,400,400);
        touch(one(MotionEvent.ACTION_DOWN,PEN,SIDE,400,400));expect(buttons(),"right down");
        touch(one(MotionEvent.ACTION_UP,PEN,SIDE,400,400));Handler.advance(140);expect(buttons(),"right down","right up");
        System.out.println("Stylus input: PASS");
    }
}
"""

def main():
    # The actual activity host must retire the mouse exit timer on both takeover and motion.
    activity=(ROOT/"android/app/src/org/stronghold/port/GameActivity.java").read_text(encoding="utf-8")
    host=activity.split("stylus = new StylusInput(touch, new StylusInput.Host() {",1)[1].split("});",1)[0]
    clear=host.split("public void clearEdges() {",1)[1].split("}",1)[0]
    for required in ("root.removeCallbacks(edgeExit)", "exitEdges = 0", "nativeMouseEdges(0)"):
        assert required in clear, required
    for method in ("releaseFingerInput()", "move(float x, float y)"):
        assert "clearEdges();" in host.split("public void "+method+" {",1)[1].split("}",1)[0]

    with tempfile.TemporaryDirectory(prefix="stronghold-stylus-") as folder:
        base=Path(folder);paths=[]
        for name,source in {**STUBS,"org/stronghold/port/StylusCheck.java":CHECK}.items():
            path=base/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(source,encoding="utf-8");paths.append(str(path))
        paths.append(str(ROOT/"android/app/src/org/stronghold/port/StylusInput.java"))
        subprocess.run([str(JDK/"bin"/("javac"+EXE)),"--release","8","-d",str(base),*paths],check=True)
        subprocess.run([str(JDK/"bin"/("java"+EXE)),"-ea","-cp",str(base),"org.stronghold.port.StylusCheck"],check=True)
if __name__=="__main__":main()
