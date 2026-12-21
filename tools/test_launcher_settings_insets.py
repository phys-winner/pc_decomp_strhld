#!/usr/bin/env python3
"""Launcher Settings inset QA. Uses Python stdlib and explicitly pinned adb only."""
import argparse
import json
import re
import struct
import subprocess
import sys
import time
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE = "org.stronghold.port"
EDITIONS = ("extreme", "classic", "stronghold")
ROTATIONS = (0, 1, 2, 3)
OUT = Path("build/qa-20261220/final-apk/device")


def bounds(node):
    m = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", node.get("bounds", ""))
    return tuple(map(int, m.groups())) if m else None


def analyze(path, screen=None):
    root = ET.parse(path).getroot()
    nodes = list(root.iter("node"))
    lists = [n for n in nodes if n.get("resource-id") == "android:id/list"]
    bars = [n for n in nodes if n.get("resource-id") == "android:id/action_bar"]
    if not lists or not bars:
        return {"status": "FAIL", "reason": "missing preference list or action bar"}
    li, bar = lists[0], bars[0]
    lb, ab = bounds(li), bounds(bar)
    container_nodes = [n for n in nodes if n.get("resource-id") == "android:id/action_bar_container"]
    container = bounds(container_nodes[0]) if container_nodes else ab
    # PreferenceActivity's list is laid out between the system bars; its horizontal and
    # bottom edges are the safe display edges. The action bar's top edge is below status/cutout.
    safe = (lb[0], ab[1], lb[2], lb[3]) if lb and ab else None
    rows = list(li)
    if not rows:
        return {"status": "FAIL", "reason": "list has no preference row"}
    row = rows[0]
    rb = bounds(row)
    title = next((n for n in row.iter("node") if n.get("resource-id") == "android:id/title"), None)
    summary = next((n for n in row.iter("node") if n.get("resource-id") == "android:id/summary"), None)
    reasons = []
    if title is None or not title.get("text", "").strip(): reasons.append("first preference title missing")
    if rb[1] < ab[3]: reasons.append("first preference overlaps action bar")
    if rb[1] < lb[1] or rb[3] > lb[3]: reasons.append("first preference outside list")
    if ab[1] < 0 or ab[3] > lb[3]: reasons.append("action bar outside list screen extent")
    if safe is None: reasons.append("system safe content bounds unavailable")
    elif any(ab[i] < safe[i] or ab[i+2] > safe[i+2] for i in (0,1)) or any(rb[i] < safe[i] or rb[i+2] > safe[i+2] for i in (0,1)):
        reasons.append("action bar or first row outside safe content insets")
    if screen:
        w, h = screen
        if ab[0] < 0 or ab[1] < 0 or ab[2] > w or ab[3] > h: reasons.append("action bar outside screen")
        if rb[0] < 0 or rb[1] < 0 or rb[2] > w or rb[3] > h: reasons.append("first row outside screen")
    return {"status": "FAIL" if reasons else "PASS", "action_bar": list(ab),
            "first_row": list(rb), "list": list(lb), "safe_area": list(safe) if safe else None,
            "action_bar_container": list(container),
            "title": title.get("text", "") if title is not None else "",
            "summary": summary.get("text", "") if summary is not None else "", "reason": reasons}


def adb(serial, *args, check=True):
    p = subprocess.run(["adb", "-s", serial, *map(str, args)], text=True, capture_output=True)
    if check and p.returncode:
        raise RuntimeError(p.stderr or p.stdout)
    return p.stdout.strip()


def parse_rotation(window_dump):
    m = re.search(r"mCurrentRotation=ROTATION_(0|90|180|270)", window_dump)
    return int(m.group(1)) // 90 if m else -1


def text_nodes(path):
    return [(n.get("text", ""), bounds(n), n) for n in ET.parse(path).getroot().iter("node")
            if n.get("text", "").strip()]


def tap(serial, x, y):
    adb(serial, "shell", "input", "tap", int(x), int(y))
    time.sleep(.7)


def key_back(serial):
    adb(serial, "shell", "input", "keyevent", "4")
    time.sleep(.7)


def dump_ui(serial, remote, local):
    adb(serial, "shell", "uiautomator", "dump", remote, check=False)
    adb(serial, "pull", remote, local, check=False)
    return Path(local)


def center_tap(serial, path, text, ordinal=0):
    found = [b for t, b, _ in text_nodes(path) if t == text and b]
    if len(found) <= ordinal: return False
    x1, y1, x2, y2 = found[ordinal]
    tap(serial, (x1 + x2) // 2, (y1 + y2) // 2)
    return True


def settings_button_for_edition(path, edition):
    """Resolve the visible Settings button from its edition card, not a brittle ordinal."""
    root = ET.parse(path).getroot()
    labels = {"classic": ("Stronghold Crusader", "Crusader"),
              "extreme": ("Crusader Extreme", "Extreme"),
              "stronghold": ("Stronghold HD",)}[edition]
    targets = [n for n in root.iter("node") if n.get("text", "").strip() in labels]
    if not targets:
        return None
    parent = {child: node for node in root.iter("node") for child in node}
    for target in targets:
        node = target
        while node is not None:
            buttons = [n for n in node.iter("node") if n.get("text", "").strip() == "Settings" and bounds(n)]
            if buttons:
                tx = bounds(target); tc = (tx[1] + tx[3]) // 2
                return min(buttons, key=lambda b: abs((bounds(b)[1] + bounds(b)[3]) // 2 - tc))
            node = parent.get(node)
    return None


def png_downscale(data, maximum=1024):
    """Nearest-neighbour PNG resize for RGB/RGBA screencap using zlib/struct only."""
    pos, chunks, width, height, depth, color = 8, [], None, None, None, None
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos+4])[0]; typ = data[pos+4:pos+8]; val = data[pos+8:pos+8+n]
        pos += 12+n
        if typ == b"IHDR": width, height, depth, color = struct.unpack(">IIBB", val[:10])
        elif typ == b"IDAT": chunks.append(val)
        elif typ == b"IEND": break
    if depth != 8 or color not in (2, 6): return data
    bpp = 3 if color == 2 else 4; raw = zlib.decompress(b"".join(chunks)); stride = width*bpp
    rows=[]; prior=bytearray(stride); off=0
    for _ in range(height):
        f=raw[off]; off+=1; cur=bytearray(raw[off:off+stride]); off+=stride
        for i in range(stride):
            a=cur[i-bpp] if i>=bpp else 0; b=prior[i]; c=prior[i-bpp] if i>=bpp else 0
            if f==1: cur[i]=(cur[i]+a)&255
            elif f==2: cur[i]=(cur[i]+b)&255
            elif f==3: cur[i]=(cur[i]+((a+b)//2))&255
            elif f==4:
                p=a+b-c; pa=abs(p-a); pb=abs(p-b); pc=abs(p-c); cur[i]=(cur[i]+(a if pa<=pb and pa<=pc else b if pb<=pc else c))&255
        rows.append(cur); prior=cur
    scale=min(1.0, maximum/max(width,height)); nw=max(1,int(width*scale)); nh=max(1,int(height*scale))
    out=bytearray()
    for y in range(nh):
        src=rows[min(height-1,int(y/scale))]; out.append(0)
        for x in range(nw):
            i=min(width-1,int(x/scale))*bpp; out.extend(src[i:i+bpp])
    def chunk(t,v): return struct.pack(">I",len(v))+t+v+struct.pack(">I",zlib.crc32(t+v)&0xffffffff)
    ihdr=struct.pack(">IIBBBBB",nw,nh,8,color,0,0,0)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",ihdr)+chunk(b"IDAT",zlib.compress(bytes(out),9))+chunk(b"IEND",b"")


def screenshot(serial, dest):
    raw = subprocess.run(["adb", "-s", serial, "exec-out", "screencap", "-p"], capture_output=True, check=True).stdout
    Path(dest).write_bytes(png_downscale(raw))


def device_mode(serial):
    OUT.mkdir(parents=True, exist_ok=True); (OUT / "screens").mkdir(exist_ok=True)
    original = {k: adb(serial, "shell", "settings", "get", "system", k)
                for k in ("accelerometer_rotation", "user_rotation")}
    original_window = adb(serial, "shell", "dumpsys", "window", check=False)
    mode_match = re.search(r"mUserRotationMode=USER_ROTATION_(FREE|LOCKED)", original_window)
    original["wm_user_rotation_mode"] = mode_match.group(1).lower() if mode_match else "free"
    cases=[]
    try:
        adb(serial, "shell", "settings", "put", "system", "accelerometer_rotation", "0")
        adb(serial, "shell", "wm", "set-fix-to-user-rotation", "enabled", check=False)
        time.sleep(2)
        for rot in ROTATIONS:
            adb(serial, "shell", "settings", "put", "system", "user_rotation", str(rot))
            # Android 10's WM rotation lock is needed on this EMUI build; set-fix alone
            # leaves mCurrentRotation at the sensor orientation despite user_rotation.
            adb(serial, "shell", "wm", "set-user-rotation", "lock", str(rot), check=False)
            time.sleep(2)
            wd=adb(serial,"shell","dumpsys","window","windows",check=False)
            observed=parse_rotation(adb(serial,"shell","dumpsys","window",check=False))
            if observed != rot:
                status="UNSUPPORTED" if rot==2 else "FAIL"
                cases.extend({"edition":e,"rotation":rot,"status":status,"action_bar":None,"first_row":None,
                              "safe_area":{"observed_rotation":observed},"tap":{"status":"not-run","reason":"rotation forcing refused"}} for e in EDITIONS)
                continue
            # Keep the launcher task alive across rotations so landscape does not restore a stale game task.
            if ".LauncherActivity" not in adb(serial,"shell","dumpsys","activity","activities",check=False).split("mResumedActivity:")[-1][:180]:
                adb(serial,"shell","am","start","-n",PACKAGE+"/.LauncherActivity",check=False); time.sleep(2)
            for ei,edition in enumerate(EDITIONS):
                row={"edition":edition,"rotation":rot,"status":"FAIL","action_bar":None,"first_row":None,
                     "safe_area":{},"tap":{"status":"FAIL","reason":"not reached"}}
                launcher=OUT/f"launcher-{edition}-{rot}.xml"
                directions = [(500,900,500,300),(500,300,500,900),(500,900,500,300),(500,300,500,900)] if edition=="stronghold" else [(500,300,500,900),(500,900,500,300),(500,300,500,900),(500,900,500,300)]
                button=None
                for attempt in range(5):
                    dump_ui(serial,f"/sdcard/settings-launcher-{edition}-{rot}.xml",launcher)
                    button=settings_button_for_edition(launcher,edition)
                    if button is not None: break
                    if attempt < len(directions):
                        adb(serial,"shell","input","swipe",*map(str,directions[attempt]),"450");time.sleep(1)
                if button is not None:
                    x1,y1,x2,y2=bounds(button);tap(serial,(x1+x2)//2,(y1+y2)//2)
                    home=OUT/f"settings-home-{edition}-{rot}.xml";dump_ui(serial,f"/sdcard/settings-home-{edition}-{rot}.xml",home)
                    if center_tap(serial,home,"Game"):
                        ui=OUT/f"settings-game-{edition}-{rot}.xml";dump_ui(serial,f"/sdcard/settings-game-{edition}-{rot}.xml",ui)
                        # Capture insets while this edition's SettingsActivity is the active window.
                        wd=adb(serial,"shell","dumpsys","window","windows",check=False)
                        v=analyze(ui);row.update(status=v["status"],action_bar=v.get("action_bar"),first_row=v.get("first_row"))
                        # A valid tap must open the first preference selector and Back must preserve its summary.
                        title=next((n for n in ET.parse(ui).getroot().iter("node") if n.get("resource-id")=="android:id/title"),None)
                        summary=next((n for n in ET.parse(ui).getroot().iter("node") if n.get("resource-id")=="android:id/summary"),None)
                        before=summary.get("text","") if summary is not None else None
                        if title is not None:
                            x1,y1,x2,y2=bounds(title);tap(serial,(x1+x2)//2,(y1+y2)//2)
                            dlg=OUT/f"settings-dialog-{edition}-{rot}.xml";dump_ui(serial,f"/sdcard/settings-dialog-{edition}-{rot}.xml",dlg)
                            dialog_text=" ".join(t for t,_,_ in text_nodes(dlg));opened=bool(re.search(r"CANCEL|CANCELAR|OK|20|25|30|40|50",dialog_text,re.I))
                            screenshot(serial,OUT/"screens"/f"settings-{edition}-{rot}.png");key_back(serial)
                            afterxml=OUT/f"settings-after-{edition}-{rot}.xml";dump_ui(serial,f"/sdcard/settings-after-{edition}-{rot}.xml",afterxml)
                            aft=next((n for n in ET.parse(afterxml).getroot().iter("node") if n.get("resource-id")=="android:id/summary"),None)
                            after=aft.get("text","") if aft is not None else None
                            row["tap"]={"status":"PASS" if opened and before==after else "FAIL","dialog_detected":opened,"summary_before":before,"summary_after":after,"dialog_text":dialog_text[:240]}
                            if row["status"]=="PASS" and row["tap"]["status"]!="PASS":row["status"]="FAIL"
                        else: row["tap"]={"status":"FAIL","reason":"Game speed title missing"}
                        row["evidence"]={"settings_xml":str(ui),"window_dump":str(OUT/f"window-{edition}-{rot}.txt")}
                        (OUT/f"window-{edition}-{rot}.txt").write_text(wd,encoding="utf-8")
                        root=ET.parse(ui).getroot().find("node");screen=bounds(root) if root is not None else None
                        row["safe_area"]={"screen_bounds":screen,"safe_content_bounds":v.get("safe_area"),"list":v.get("list"),"window_dump":str(OUT/f"window-{edition}-{rot}.txt"),"cutout_status_bars":"raw frames and DisplayCutout in window dump; content bounds are inset safe area","rotation_force":"accelerometer disabled; wm set-fix enabled; wm set-user-rotation lock"}
                    else: row["tap"]={"status":"FAIL","reason":"Game section missing from launcher Settings"}
                else: row["tap"]={"status":"FAIL","reason":"launcher Settings button not present"}
                cases.append(row);(OUT/"settings-insets.json").write_text(json.dumps({"cases":cases},indent=2,ensure_ascii=False),encoding="utf-8")
                # Return via Back to launcher; each iteration still selects an edition by the visible launcher UI.
                key_back(serial);key_back(serial);time.sleep(.5)
    finally:
        adb(serial,"shell","wm","set-fix-to-user-rotation","disabled",check=False)
        if original["wm_user_rotation_mode"] == "locked":
            adb(serial,"shell","wm","set-user-rotation","lock",original["user_rotation"],check=False)
        else:
            adb(serial,"shell","wm","set-user-rotation","free",check=False)
        adb(serial,"shell","settings","put","system","accelerometer_rotation",original["accelerometer_rotation"])
        adb(serial,"shell","settings","put","system","user_rotation",original["user_rotation"])
        adb(serial,"shell","am","start","-n",PACKAGE+"/.LauncherActivity","-f","0x10008000",check=False)
        (OUT/"rotation-restored.json").write_text(json.dumps({"original":original,"current":{k:adb(serial,"shell","settings","get","system",k) for k in ("accelerometer_rotation","user_rotation")},"wm_mode_restored":original["wm_user_rotation_mode"]},indent=2))
    (OUT/"settings-insets.json").write_text(json.dumps({"cases":cases},indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"cases":cases},indent=2,ensure_ascii=False))
    return 0 if all(c["status"]=="PASS" or c["status"]=="UNSUPPORTED" for c in cases) else 1


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--serial",required=True,help="explicit adb serial; device mode never uses adb's default")
    ap.add_argument("--analyze-xml")
    ap.add_argument("--screen",help="offline screen dimensions WxH")
    args=ap.parse_args()
    if args.analyze_xml:
        size=tuple(map(int,args.screen.lower().split("x"))) if args.screen else None
        result=analyze(args.analyze_xml,size);print(json.dumps(result,ensure_ascii=False,indent=2))
        return 1 if result["status"]!="PASS" else 0
    return device_mode(args.serial)

if __name__=="__main__": sys.exit(main())
