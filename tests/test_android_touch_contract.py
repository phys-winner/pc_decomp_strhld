"""Cross-language touch ABI and Android process isolation, without building an APK."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android/app/src/org/stronghold/port"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def main():
    native = dict((name, int(value)) for name, value in re.findall(
        r"SH_TOUCH_(\w+)\s*=\s*(\d+)", (ROOT / "android/host/touch_api.h").read_text()))
    source = (JAVA / "SemanticTouchControls.java").read_text(encoding="utf-8")
    declarations = re.findall(r"static final int ([^;]+);", source)
    java = dict((name, int(value)) for block in declarations for name, value in
                re.findall(r"(\w+)\s*=\s*(\d+)", block))
    assert {name: value for name, value in java.items() if name in native} == native, (java, native)
    assert "nativeMouse" not in source, "Semantic gestures must not emit a mouse stream"
    # Every native method of the common base class is exported by the JNI glue (no runtime UnsatisfiedLinkError).
    activity = (JAVA / "GameActivity.java").read_text(encoding="utf-8")
    settings_events = dict((name, int(value)) for name, value in re.findall(
        r"SH_(UI_SETTINGS_\w+)\s*=\s*(\d+)", (ROOT / "android/host/game_ui.h").read_text()))
    for name, value in settings_events.items():
        assert re.search(rf"\b{name}\s*=\s*{value}\b", activity), name
    declared = set(re.findall(r"\bnative\s+[\w\[\]]+\s+(\w+)\s*\(", activity))
    glue = (ROOT / "android/host/android_main.c").read_text(encoding="utf-8")
    exported = set(re.findall(r"Java_org_stronghold_port_GameActivity_(\w+)\s*\(", glue))
    assert declared and declared <= exported, sorted(declared - exported)

    app = ET.parse(ROOT / "android/app/AndroidManifest.xml").getroot().find("application")
    activities = {item.attrib[ANDROID + "name"]: item for item in app.findall("activity")}
    aliases = app.findall("activity-alias")
    assert not aliases, "Only the main launcher may expose an app icon"
    games = [activities[name] for name in (".ClassicGameActivity", ".ExtremeGameActivity", ".StrongholdGameActivity")]
    assert all(item.attrib[ANDROID + "exported"] == "false" for item in games)
    assert activities[".LauncherActivity"].find("intent-filter") is not None
    assert activities[".LauncherActivity"].attrib[ANDROID + "screenOrientation"] == "fullSensor"
    launcher_entries = [item for item in activities.values() if any(
        c.attrib[ANDROID + "name"] == "android.intent.category.LAUNCHER"
        for intent in item.findall("intent-filter") for c in intent.findall("category"))]
    assert launcher_entries == [activities[".LauncherActivity"]]
    # Each edition loads its own library in a separate process, in the app's common task.
    assert len({item.attrib[ANDROID + "process"] for item in games}) == 3
    assert all(item.get(ANDROID + "taskAffinity") is None for item in activities.values())
    assert all(item.attrib[ANDROID + "launchMode"] == "singleTop" for item in games)
    assert activities[".LauncherActivity"].get(ANDROID + "launchMode") == "singleTop"
    assert len({item.attrib[ANDROID + "configChanges"] for item in games}) == 1
    assert ".GameActivity" not in activities, "Base JNI class must not be launchable without an edition"
    for edition in ("Classic", "Extreme", "Stronghold"):
        settings = activities[f".{edition}SettingsActivity"]
        game_activity = activities[f".{edition}GameActivity"]
        assert settings.attrib[ANDROID + "exported"] == "false"
        assert settings.attrib[ANDROID + "screenOrientation"] == "fullSensor"
        assert settings.attrib[ANDROID + "process"] == game_activity.attrib[ANDROID + "process"]
        subclass = (JAVA / f"{edition}GameActivity.java").read_text()
        assert "extends GameActivity" in subclass and f'return "{edition.lower()}"' in subclass
        assert "native " not in subclass, "JNI remains declared on the common base class"
    settings_insets(activities)
    print("Touch C/Java ABI, JNI exports, launcher/settings in all orientations and three separate edition processes, "
          "settings keep the framework action-bar/system-bar/cutout fitting: PASS")


def java_body(source, signature):
    """Text of the method whose declaration contains signature, up to its matching brace."""
    start = source.index(signature)
    depth, i = 0, source.index("{", start)
    for j in range(i, len(source)):
        depth += {"{": 1, "}": -1}.get(source[j], 0)
        if depth == 0:
            return source[i:j + 1]
    raise AssertionError(signature)


def settings_insets(activities):
    """Launcher Settings (PreferenceActivity + framework action bar) keep the framework's inset fitting.

    1.2.1 drew the window edge to edge and put its own consuming inset listener on the decor child, the
    framework ActionBarOverlayLayout. That bypassed its inset handling: with LAYOUT_STABLE (Android 8-10)
    the list began under the action bar and the first item ("Game speed") was hidden and not tappable.
    """
    sdk = ET.parse(ROOT / "android/app/AndroidManifest.xml").getroot().find("uses-sdk")
    # targetSdk >= 35 makes Android 15+ draw every window edge to edge; the framework fitting below
    # would then no longer keep the list clear of the bars and the cutout.
    assert int(sdk.attrib[ANDROID + "targetSdkVersion"]) < 35, "targetSdk 35+: Settings must pad insets itself"
    themes = ET.parse(ROOT / "android/app/res/values/themes.xml").getroot()
    style = next(item for item in themes.findall("style") if item.attrib["name"] == "Stronghold.Settings")
    assert style.attrib["parent"] == "@android:style/Theme.Material", style.attrib
    items = {item.attrib["name"]: (item.text or "").strip() for item in style.findall("item")}
    for name in ("android:windowActionBarOverlay", "android:windowLayoutInDisplayCutoutMode",
                 "android:windowTranslucentStatus", "android:windowTranslucentNavigation",
                 "android:windowFullscreen", "android:fitsSystemWindows", "android:windowNoTitle"):
        assert name not in items, f"Stronghold.Settings must not set {name}"
    theme = (JAVA / "Theme.java").read_text(encoding="utf-8")
    bars = java_body(theme, "static void transparentBars(")
    for forbidden in ("setSystemUiVisibility", "setDecorFitsSystemWindows", "layoutInDisplayCutoutMode",
                      "shortEdges", "Cutout.", "FLAG_LAYOUT_NO_LIMITS", "FLAG_TRANSLUCENT"):
        assert forbidden not in bars, f"Theme.transparentBars must not change the window layout: {forbidden}"
    forbidden = ("edgeToEdge", "edgeCutout", "padInsets", "setOnApplyWindowInsetsListener", "onApplyWindowInsets",
                 "setSystemUiVisibility", "setDecorFitsSystemWindows", "layoutInDisplayCutoutMode",
                 "setFitsSystemWindows", "FLAG_LAYOUT_NO_LIMITS", "FLAG_TRANSLUCENT", "windowActionBarOverlay",
                 "FEATURE_ACTION_BAR_OVERLAY")
    for name in ("SettingsActivity", "ClassicSettingsActivity", "ExtremeSettingsActivity", "StrongholdSettingsActivity"):
        source = (JAVA / f"{name}.java").read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in source, f"{name}.java: {token} bypasses the action bar inset fitting"
        if name != "SettingsActivity":
            assert "extends SettingsActivity" in source and "onCreate" not in source, name
            assert activities[f".{name}"].attrib[ANDROID + "theme"] == "@style/Stronghold.Settings"
    on_create = java_body((JAVA / "SettingsActivity.java").read_text(encoding="utf-8"), "public void onCreate(")
    assert "Theme.transparentBars(this);" in on_create


if __name__ == "__main__":
    main()
