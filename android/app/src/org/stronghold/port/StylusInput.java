package org.stronghold.port;

import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.view.View;

/** S Pen mouse input, ported from jpmorpixels' Sims 2 StylusInput.
 * Hover moves only; plain contact selects/drags, side-button contact clicks right
 * or, beyond touch slop, pans through the same GRAB action as a middle mouse drag.
 * Finger gestures never see a pen stream; a joining pen cancels finger input. */
final class StylusInput implements View.OnTouchListener,View.OnHoverListener {
    private static final int NONE=-1,LEFT=0,RIGHT=1;
    /** The side button. Some pens report it as the secondary mouse button. */
    private static final int SIDE=MotionEvent.BUTTON_STYLUS_PRIMARY|MotionEvent.BUTTON_SECONDARY;
    /** The game picks what lies under the cursor between frames: a press waits until the cursor has rested
     *  this long where it is (no wait after a steady hover), as the original Sims TouchLayer taps do. */
    private static final long SETTLE_MS=50;
    /** Shortest press the game sees, as the original Sims TouchLayer taps hold theirs: a quick pen tap still spans frames. */
    private static final long MIN_HOLD_MS=90;
    /** HOVER_EXIT also comes just before the pen touches; a right press held from the hover carries into
     *  that contact instead of clicking twice. Without a contact it is released after this. */
    private static final long EXIT_GRACE_MS=120;
    interface Host {
        boolean acceptsStylus();
        boolean fingerOwnsCursor();
        void releaseFingerInput();
        void clearEdges();
        void move(float x,float y);
        void button(int button,boolean down);
        void grab(float x,float y,float dx,float dy);
    }
    private final View touch;
    private final Host host;
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final float slop;
    private boolean owner;                  // this touch stream is the pen's
    private int pen=-1;                     // the pen's pointer id in it
    private int planned=NONE,held=NONE;     // the contact's button: waiting to press, pressed in the game
    private boolean hoverRight,side;        // a right press held from hover; the side button last seen
    private boolean moved;
    private boolean tapOrPan,panning,lifted;// a contact where a drag moves the camera: undecided, moving it; its tap lifted before the press
    private int panWidth,panHeight;
    private long pressedAt,anchorAt;
    private float downX,downY,penX,penY,anchorX=-1,anchorY=-1,panX,panY;

    private final java.util.ArrayList<MotionEvent> deferred=new java.util.ArrayList<>();
    private final Runnable replay=new Runnable(){public void run(){
        java.util.ArrayList<MotionEvent> events=new java.util.ArrayList<>(deferred);
        deferred.clear();
        for(MotionEvent event:events){try{touch.dispatchTouchEvent(event);}finally{event.recycle();}}
    }};
    private final Runnable press=new Runnable(){public void run(){pressPlanned();}};
    private final Runnable release=new Runnable(){public void run(){releaseHeld(true);}};
    private final Runnable exitRelease=new Runnable(){public void run(){releaseHover();}};

    StylusInput(View touch,Host host){
        this.touch=touch;this.host=host;
        slop=android.view.ViewConfiguration.get(touch.getContext()).getScaledTouchSlop();
    }

    private static boolean stylus(MotionEvent e,int index){
        int tool=e.getToolType(index);
        return tool==MotionEvent.TOOL_TYPE_STYLUS||tool==MotionEvent.TOOL_TYPE_ERASER;
    }
    private static boolean sideButton(MotionEvent e){return (e.getButtonState()&SIDE)!=0;}
    private static float unit(float v){return Math.max(0,Math.min(1,v));}
    private boolean pressing(){return planned!=NONE||held!=NONE;}

    /** The cursor to a point of the view, as TouchLayer's point(): the native side maps it to the game's resolution. */
    private void cursor(float x,float y){
        int w=touch.getWidth(),h=touch.getHeight();if(w<=0||h<=0)return;
        long now=SystemClock.uptimeMillis();
        if(anchorX<0||Math.hypot(x-anchorX,y-anchorY)>slop){anchorX=x;anchorY=y;anchorAt=now;}
        host.move(unit(x/w),unit(y/h));
    }
    private void button(int button,boolean down){host.button(button,down);}

    @Override public boolean onHover(View v,MotionEvent e){
        if(!stylus(e,0))return false;   // a mouse keeps its default hover handling
        int a=e.getActionMasked();boolean now=sideButton(e);
        if(!host.acceptsStylus()){cancel();return true;}
        if(a==MotionEvent.ACTION_HOVER_EXIT){
            host.clearEdges();
            if(hoverRight){handler.removeCallbacks(exitRelease);handler.postDelayed(exitRelease,EXIT_GRACE_MS);}
            return true;
        }
        if(a!=MotionEvent.ACTION_HOVER_ENTER&&a!=MotionEvent.ACTION_HOVER_MOVE
                &&a!=MotionEvent.ACTION_BUTTON_PRESS&&a!=MotionEvent.ACTION_BUTTON_RELEASE)return true;
        handler.removeCallbacks(exitRelease);
        if(owner||pressing())return true;   // the pen's own press (or its held release) has the cursor
        // A blocked layer, or a finger gesture or posted finger click owning the cursor: no motion, no hover clicks.
        // The cursor may be moved elsewhere meanwhile, so the next press waits for the game to pick under it again.
        if(!host.acceptsStylus()||host.fingerOwnsCursor()){releaseHover();side=now;anchorX=-1;return true;}
        cursor(e.getX(),e.getY());
        // Entering from an Android control (which took the hover there) is not a button edge.
        if(a==MotionEvent.ACTION_HOVER_ENTER&&!hoverRight)side=now;
        if(now&&!side){hoverRight=true;button(RIGHT,true);}
        else if(!now&&hoverRight)releaseHover();
        side=now;return true;
    }

    @Override public boolean onTouch(View v,MotionEvent e){
        int a=e.getActionMasked(),index=e.getActionIndex();
        // Preserve the preceding tap's settle and minimum hold before another stream can move its cursor.
        if(a==MotionEvent.ACTION_CANCEL&&!deferred.isEmpty()){cancel();owner=false;return true;}
        long wait=0;
        if(a==MotionEvent.ACTION_DOWN&&!owner){
            if(lifted)wait=Math.max(0,SETTLE_MS-(SystemClock.uptimeMillis()-anchorAt))+MIN_HOLD_MS;
            else if(held!=NONE)wait=Math.max(0,MIN_HOLD_MS-(SystemClock.uptimeMillis()-pressedAt));
        }
        if(!deferred.isEmpty()||wait>0){
            deferred.add(MotionEvent.obtain(e));
            if(deferred.size()==1)handler.postDelayed(replay,wait);
            return true;
        }
        if(a==MotionEvent.ACTION_DOWN){
            owner=false;
            flush();                                       // the preceding click has completed its minimum hold
            if(!stylus(e,index)){releaseHover();anchorX=-1;return false;} // a finger stream: TouchLayer's (it may move the cursor)
            if(!host.acceptsStylus()){releaseHover();return false;}   // TouchLayer discards it as any blocked stream
            owner=true;begin(e,index);return true;
        }
        if(!owner){
            // The pen joining a finger gesture wins: that gesture is cancelled and the rest of the stream is the pen's.
            if(a!=MotionEvent.ACTION_POINTER_DOWN||!stylus(e,index)||!host.acceptsStylus())return false;
            owner=true;begin(e,index);return true;
        }
        if(a==MotionEvent.ACTION_CANCEL){cancel();owner=false;return true;}
        // A dialog, a lost focus or a running command took input during the contact.
        if(!host.acceptsStylus())cancel();
        if(a==MotionEvent.ACTION_POINTER_DOWN){
            // The pen touching again while a finger of its stream remains.
            if(pen<0&&stylus(e,index)&&host.acceptsStylus())begin(e,index);
            return true;
        }
        int i=pen<0?-1:e.findPointerIndex(pen);
        if(a==MotionEvent.ACTION_MOVE){if(i>=0)drag(e.getX(i),e.getY(i));return true;}
        if((a==MotionEvent.ACTION_POINTER_UP||a==MotionEvent.ACTION_UP)&&index==i)finish(e.getX(i),e.getY(i));
        if(a==MotionEvent.ACTION_UP){owner=false;pen=-1;}
        return true;
    }

    private void begin(MotionEvent e,int index){
        handler.removeCallbacks(exitRelease);
        flush();
        host.releaseFingerInput();        // ends finger input without cancelling the hover press carried into this contact
        pen=e.getPointerId(index);moved=false;tapOrPan=false;
        float x=e.getX(index),y=e.getY(index);downX=penX=x;downY=penY=y;
        boolean right=sideButton(e);side=right;
        cursor(x,y);
        if(right&&hoverRight){hoverRight=false;held=RIGHT;pressedAt=SystemClock.uptimeMillis();tapOrPan=true;panWidth=touch.getWidth();panHeight=touch.getHeight();return;}
        releaseHover();
        planned=right?RIGHT:LEFT;
        // A still side-button contact clicks on lift; a drag becomes a map grab.
        tapOrPan=right;
        if(tapOrPan){panWidth=touch.getWidth();panHeight=touch.getHeight();return;}
        long wait=SETTLE_MS-(SystemClock.uptimeMillis()-anchorAt);
        if(wait>0)handler.postDelayed(press,wait);else pressPlanned();
    }
    private void pressPlanned(){
        handler.removeCallbacks(press);
        boolean tap=lifted;lifted=false;
        if(planned==NONE)return;
        if(!host.acceptsStylus()||(tapOrPan&&!stablePanOrigin())){cancel();return;}
        // The press goes where the pen touched; a drag started meanwhile follows once it is down.
        held=planned;planned=NONE;pressedAt=SystemClock.uptimeMillis();
        button(held,true);
        if(penX!=downX||penY!=downY)cursor(penX,penY);
        if(tap)handler.postDelayed(release,MIN_HOLD_MS);   // the pen has lifted already: the click completes itself
    }
    /** A pen tap's click still in progress completes before anything new: pressed if it waited, then released. */
    private void flush(){
        if(lifted)pressPlanned();
        if(held!=NONE)releaseHeld(true);
    }
    private void drag(float x,float y){
        penX=x;penY=y;
        if(!moved&&Math.hypot(x-downX,y-downY)>slop){moved=true;if(tapOrPan)startPan();}
        if(panning)panTo(x,y);
        else if(held!=NONE)cursor(x,y);
    }
    private void startPan(){
        handler.removeCallbacks(press);releaseHeld(false);
        tapOrPan=false;planned=NONE;panning=true;panX=downX;panY=downY;
    }
    /** A deferred tap and camera motion must stay in the context and geometry captured at contact. */
    private boolean stablePanOrigin(){
        return host.acceptsStylus()&&panWidth>0&&panHeight>0&&touch.getWidth()==panWidth&&touch.getHeight()==panHeight;
    }
    /** The camera follows the pen as TouchLayer.pan has it follow a finger. */
    private void panTo(float x,float y){
        int w=touch.getWidth(),h=touch.getHeight();
        if(!stablePanOrigin()){cancel();return;}
        if(x!=panX||y!=panY)host.grab(unit(x/w),unit(y/h),(x-panX)/w,(y-panY)/h);
        panX=x;panY=y;
    }
    private void endPan(){
        if(!panning)return;
        panning=false;
    }
    private void finish(float x,float y){
        if((tapOrPan||panning)&&!stablePanOrigin()){cancel();return;}
        drag(x,y);pen=-1;
        if(panning){endPan();return;}
        if(tapOrPan){
            // A tap where a drag would have moved the camera: the click goes where the pen touched,
            // once the game can pick there (TouchLayer's taps click at their down point too).
            tapOrPan=false;penX=downX;penY=downY;
            long wait=SETTLE_MS-(SystemClock.uptimeMillis()-anchorAt);
            if(wait>0&&planned!=NONE){lifted=true;handler.postDelayed(press,wait);return;}
        }
        if(planned!=NONE){
            long wait=SETTLE_MS-(SystemClock.uptimeMillis()-anchorAt);
            if(wait>0){lifted=true;handler.removeCallbacks(press);handler.postDelayed(press,wait);return;}
            pressPlanned();
        }
        if(held==NONE)return;
        long remaining=MIN_HOLD_MS-(SystemClock.uptimeMillis()-pressedAt);
        if(remaining>0)handler.postDelayed(release,remaining);else releaseHeld(true);
    }
    private void releaseHeld(boolean completed){
        handler.removeCallbacks(release);
        if(held==NONE)return;
        int button=held;held=NONE;
        button(button,false);

    }
    private void releaseHover(){
        handler.removeCallbacks(exitRelease);
        if(hoverRight){hoverRight=false;button(RIGHT,false);}
    }
    void cancel(){
        handler.removeCallbacks(replay);
        for(MotionEvent event:deferred)event.recycle();
        deferred.clear();host.clearEdges();
        handler.removeCallbacks(press);planned=NONE;pen=-1;tapOrPan=lifted=false;
        endPan();releaseHeld(false);releaseHover();
        side=false;anchorX=-1;
    }
}
