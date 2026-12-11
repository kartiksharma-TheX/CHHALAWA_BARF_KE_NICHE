#!/usr/bin/env python3
"""Authors chapter one's content: the trilingual text table and the dialogue graph.

Everything here is hand-written fiction, not generated prose. The generator exists so that:

  * the three shipping languages are always authored together (Hinglish and Hindi are first-class,
    never machine fallbacks) — a missing language is a hard failure, not a silent `[key]`;
  * every localisation key referenced by C# code, a layout or a dialogue node is present, which is
    what the G1-content gate verifies;
  * the dialogue graph is a graph: nodes link forward and by choice, and the validator walks it.

Outputs (idempotent, sorted, UTF-8, no BOM):
  Assets/_Project/Content/Localization/Ch01_TextTable.json   TextTable consumer format
  Assets/_Project/Content/Narrative/Ch01_DialogueGraph.json  dialogue + choices + flags

Run:  python3 Tools/content/author_ch01.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "Assets/_Project/Content"
TEXT_PATH = CONTENT / "Localization/Ch01_TextTable.json"
GRAPH_PATH = CONTENT / "Narrative/Ch01_DialogueGraph.json"

# ── Interaction prompts (referenced from Interaction/*.cs) ────────────────────────────────────────
# key: (English, Hinglish, Hindi)
PROMPTS = {
    "prompt.interact": ("Interact", "Chalao", "इस्तेमाल करें"),
    "prompt.focus_lost": ("Let go", "Chhod do", "छोड़ दें"),
    "prompt.locked": ("Locked", "Band hai", "बंद है"),
    "prompt.needs_key": ("Needs a key", "Chaabi chahiye", "चाबी चाहिए"),
    "prompt.nothing_to_use": ("Nothing to use here", "Yahan kuch nahi", "यहाँ कुछ नहीं है"),

    "prompt.door.open": ("Open the door", "Darwaza kholo", "दरवाज़ा खोलें"),
    "prompt.door.close": ("Close the door", "Darwaza band karo", "दरवाज़ा बंद करें"),
    "prompt.door.locked": ("Bolted from the other side", "Doosri taraf se kunda laga hai", "दूसरी तरफ़ से कुंडी लगी है"),
    "prompt.door.latch": ("Lift the latch", "Kunda uthao", "कुंडी उठाएँ"),
    "prompt.door.frozen": ("Frozen shut", "Jam gaya hai", "जम गया है"),
    "prompt.door.peek": ("Peek through", "Jhaanko", "झाँकें"),

    "prompt.drawer.open": ("Open it", "Kholo", "खोलें"),
    "prompt.drawer.close": ("Shut it", "Band karo", "बंद करें"),
    "prompt.drawer.locked": ("Padlocked", "Taala laga hai", "ताला लगा है"),

    "prompt.checkpoint.use": ("Light the diya", "Diya jalao", "दीया जलाएँ"),
    "prompt.checkpoint.warm": ("Warm your hands", "Haath sek lo", "हाथ सेक लें"),
    "prompt.checkpoint.save_failed": ("The fire will not catch", "Aag nahi pakad rahi", "आग नहीं पकड़ रही"),

    "prompt.radio.pickup": ("Take the radio", "Radio uthao", "रेडियो उठाएँ"),
    "prompt.radio.tune": ("Turn the dial", "Dial ghumaao", "डायल घुमाएँ"),
    "prompt.radio.carried": ("Radio in pocket", "Radio jeb mein hai", "रेडियो जेब में है"),
    "prompt.radio.no_signal": ("Only static", "Sirf sannata", "सिर्फ़ सन्नाटा"),

    "prompt.chai.pour": ("Pour a cup of chai", "Ek cup chai daalo", "एक कप चाय डालें"),
    "prompt.chai.poured": ("Here — drink it while it's hot", "Ye lo — garam hai", "ये लो — गरम है"),
    "prompt.chai.spilled": ("You spilled it", "Chai gir gayi", "चाय गिर गई"),
    "prompt.chai.kettle_empty": ("The kettle is dry", "Kettle khaali hai", "केतली खाली है"),

    "prompt.hide.enter": ("Hide", "Chhup jao", "छिप जाएँ"),
    "prompt.hide.exit": ("Come out", "Bahir aao", "बाहर आएँ"),
    "prompt.hide.occupied": ("Something is already in there", "Andar kuch hai", "अंदर कुछ है"),
    "prompt.hide.no_actor": ("You cannot fit", "Tum anadar nahi aaoge", "तुम अंदर नहीं आओगे"),
}

# ── Places, checkpoints and items ─────────────────────────────────────────────────────────────────
PLACES = {
    "chapter.ch01.title": ("Chapter One — Pehli Barf",
                           "Adhyaay Ek — Pehli Barf",
                           "अध्याय एक — पहली बर्फ़"),
    "zone.highway": ("Devpani Road, NH-5", "Devpani Road, NH-5", "देवपानी रोड, एन-एच-5"),
    "zone.dhaba": ("Bhim Chacha's Dhaba", "Bhim Chacha ka Dhaba", "भीम चाचा का ढाबा"),
    "zone.forest": ("Devpani Deodar Forest", "Devpani ka Deodar Jungle", "देवपानी का देवदार जंगल"),
    "zone.mansion": ("The Mansion Approach", "Haveli ka Raasta", "हवेली का रास्ता"),

    "checkpoint.highway.roadblock": ("Roadblock Diya", "Naaka Diya", "नाका दीया"),
    "checkpoint.dhaba.bukhari": ("The Bukhari", "Bukhari", "बुख़ारी"),
    "checkpoint.forest.shrine": ("Shrine Diya", "Mandir ka Diya", "मंदिर का दीया"),
    "checkpoint.mansion.shrine": ("Haveli Diya", "Haveli ka Diya", "हवेली का दीया"),

    "item.flashlight": ("Flashlight", "Torch", "टॉर्च"),
    "item.matchbox": ("Matchbox", "Maachis", "माचिस"),
    "item.tara_photograph": ("Tara's Photograph", "Tara ki Photo", "तारा की तस्वीर"),

    "clue.luggage_tag_2021": ("A luggage tag dated 2021", "2021 ki tareekh wala tag",
                              "2021 तारीख़ वाला टैग"),
    "clue.tara_photo_forest": ("Tara, standing where you are standing now",
                               "Tara, wahin khadi hai jahan tum ab ho",
                               "तारा, वहीं खड़ी है जहाँ तुम अब हो"),

    "speaker.bhim_chacha": ("Bhim Chacha", "Bhim Chacha", "भीम चाचा"),
    # Interior narration has no nameplate; the em dash is the authored "no speaker label" marker and
    # is present in all three languages so the UI never has to special-case a blank string.
    "speaker.narrator": ("\u2014", "\u2014", "\u2014"),
}

# ── Settings and menus (referenced from SettingsMenuModel) ────────────────────────────────────────
SETTINGS = {
    "settings.title": ("Settings", "Settings", "सेटिंग्स"),
    "settings.apply": ("Apply", "Lagao", "लागू करें"),
    "settings.revert": ("Revert", "Wapas", "वापस"),
    "settings.back": ("Back", "Peeche", "पीछे"),
    "settings.on": ("On", "Chalu", "चालू"),
    "settings.off": ("Off", "Band", "बंद"),

    "settings.tab.graphics": ("Graphics", "Graphics", "ग्राफ़िक्स"),
    "settings.tab.audio": ("Audio", "Awaaz", "आवाज़"),
    "settings.tab.a11y": ("Accessibility", "Suvidha", "सुगमता"),
    "settings.tab.controls": ("Controls", "Control", "नियंत्रण"),
    "settings.tab.system": ("System", "System", "सिस्टम"),

    "settings.graphics.preset": ("Quality preset", "Quality preset", "क्वालिटी प्रीसेट"),
    "settings.graphics.fps_cap": ("Frame rate cap", "Frame rate cap", "फ़्रेम रेट सीमा"),
    "settings.graphics.fps_cap.help": ("Lower it to save battery on the phone.",
                                       "Battery bachane ke liye kam karo.",
                                       "फ़ोन की बैटरी बचाने के लिए कम करें।"),
    "settings.graphics.fov": ("Field of view", "Nazar ka daayra", "दृष्टि क्षेत्र"),
    "settings.graphics.fov.help": ("Wider shows more of the road, and more of what is on it.",
                                   "Zyaada chaudai se raasta dikhta hai — aur us par jo hai woh bhi.",
                                   "चौड़ा रखने से रास्ता दिखता है — और उस पर जो है वह भी।"),
    "settings.graphics.render_scale": ("Render scale", "Render scale", "रेंडर स्केल"),
    "settings.graphics.vhs_filter": ("VHS grain", "VHS grain", "वीएचएस ग्रेन"),
    "settings.graphics.vhs_intensity": ("Grain strength", "Grain ki taaqat", "ग्रेन की तीव्रता"),
    "settings.graphics.motion_blur": ("Motion blur", "Motion blur", "मोशन ब्लर"),
    "settings.graphics.shadows": ("Shadow quality", "Parchhai ki quality", "छाया गुणवत्ता"),
    "settings.graphics.shadow_distance": ("Shadow distance", "Parchhai ki doori", "छाया दूरी"),
    "settings.graphics.fog_quality": ("Fog quality", "Kohre ki quality", "कोहरा गुणवत्ता"),
    "settings.graphics.reflections": ("Snow reflections", "Barf par chamak", "बर्फ़ पर चमक"),
    "settings.graphics.snow_density": ("Snow density", "Barf ki matra", "बर्फ़ की मात्रा"),

    "settings.audio.master": ("Master", "Master", "मुख्य"),
    "settings.audio.voice": ("Voice", "Awaaz", "आवाज़"),
    "settings.audio.sfx": ("Effects", "Effects", "प्रभाव"),
    "settings.audio.music": ("Music", "Sangeet", "संगीत"),
    "settings.audio.radio": ("Radio", "Radio", "रेडियो"),
    "settings.audio.quiet_mode": ("Quiet mode", "Shaant mode", "शांत मोड"),
    "settings.audio.quiet_mode.help": ("Flattens loud stingers. Nothing story-critical gets quieter.",
                                       "Tez awaazein dheemi. Kahani ki awaaz kam nahi hoti.",
                                       "तेज़ आवाज़ें धीमी। कहानी की आवाज़ कम नहीं होती।"),
    "settings.audio.spatial": ("3D audio", "3D awaaz", "3डी ऑडियो"),

    "settings.a11y.subtitles": ("Subtitles", "Subtitles", "उपशीर्षक"),
    "settings.a11y.subtitle_language": ("Subtitle language", "Subtitle ki bhasha", "उपशीर्षक भाषा"),
    "settings.a11y.subtitle_language.help": ("The story is written in all three; nothing is a translation of last resort.",
                                            "Kahani teeno mein likhi gayi hai; koi anuvaad peeche se nahi hai.",
                                            "कहानी तीनों में लिखी गई है; कोई अनुवाद पीछे से नहीं है।"),
    "settings.a11y.subtitle_size": ("Subtitle size", "Subtitle ka size", "उपशीर्षक आकार"),
    "settings.a11y.speaker_labels": ("Speaker names", "Kirdaar ke naam", "वक्ता के नाम"),
    "settings.a11y.camera_shake": ("Camera shake", "Camera ka kampan", "कैमरा कंपन"),

    "settings.input.sensitivity": ("Mouse sensitivity", "Mouse sensitivity", "माउस संवेदनशीलता"),
    "settings.input.gamepad_sensitivity": ("Gamepad sensitivity", "Gamepad sensitivity", "गेमपैड संवेदनशीलता"),
    "settings.input.invert_y": ("Invert look Y", "Look ulta karo", "दृष्टि उलटें"),
    "settings.input.vibration": ("Vibration", "Kampan", "कंपन"),
    "settings.input.touch_controls": ("Touch controls", "Touch controls", "टच नियंत्रण"),
    "settings.input.left_handed": ("Left-handed layout", "Baayein haath ka layout", "बाएँ हाथ का लेआउट"),
    "settings.input.left_handed.help": ("Mirrors the on-screen sticks and buttons.",
                                       "Screen ke stick aur button ulti taraf.",
                                       "स्क्रीन के स्टिक और बटन उलटी तरफ़।"),
    "settings.input.touch_scale": ("Touch control size", "Touch button ka size", "टच बटन आकार"),
    "settings.input.touch_opacity": ("Touch control opacity", "Touch button ki dhundhlahat", "टच बटन पारदर्शिता"),

    "settings.system.mic_opt_in": ("Microphone scare detection", "Mic se darr pehchano", "माइक से डर पहचानें"),
    "settings.system.mic_opt_in.help": ("Off by default. When on, the game listens only for a loud",
                                        "Default band hai. Chalu karne par sirf tez awaaz sunti hai",
                                        "डिफ़ॉल्ट बंद है। चालू करने पर सिर्फ़ तेज़ आवाज़ सुनती है"),
    "settings.system.mic_sensitivity": ("Microphone sensitivity", "Mic ki sensitivity", "माइक संवेदनशीलता"),

    "quality.low": ("Low", "Kam", "कम"),
    "quality.medium": ("Medium", "Madhyam", "मध्यम"),
    "quality.high": ("High", "Zyada", "उच्च"),
    "quality.ultra": ("Ultra", "Sabse zyada", "अति उच्च"),

    "language.english": ("English", "English", "अंग्रेज़ी"),
    "language.hinglish": ("Hinglish", "Hinglish", "हिंग्लिश"),
    "language.hindi": ("Hindi", "Hindi", "हिंदी"),
}

# Localisation keys whose value is an explanation, not a label. These deliberately run long.
HELP_SUFFIXES = (".help",)
HELP_IDS = {"settings.system.mic_opt_in"}

# ── Dialogue keys ────────────────────────────────────────────────────────────────────────────────
# The hook line is fixed by the GDD (Appendix A) and pinned by ch01_vertical_slice.json; it is
# reproduced verbatim here because it is the one line the whole chapter is built to earn.
DIALOGUE = {
    "dialogue.dhaba.radio_warning": (
        "Don't look back in the Devpani jungle after five in the evening…",
        "Devpani ke jungle mein shaam 5 ke baad peeche mat mudna…",
        "देवपानी के जंगल में शाम पाँच बजे के बाद पीछे मत मुड़ना…",
    ),
    "dialogue.dhaba.greet.01": (
        "Arre, the bus left you here? In this weather? Sit, sit — your hands are like ice.",
        "Arre, bus tumhe yahin chhod gayi? Is mausam mein? Baitho, baitho — haath barf jaise hain.",
        "अरे, बस तुम्हें यहीं छोड़ गई? इस मौसम में? बैठो, बैठो — हाथ बर्फ़ जैसे हैं।",
    ),
    "dialogue.dhaba.greet.02": (
        "Twelve years I have run this dhaba. Nobody stops here after dark any more.",
        "Baarah saal se ye dhaba chal raha hoon. Andhere ke baad koi rukta hi nahi.",
        "बारह साल से यह ढाबा चला रहा हूँ। अंधेरे के बाद कोई रुकता ही नहीं।",
    ),
    "dialogue.dhaba.greet.03": (
        "You are going up to the haveli, aren't you. I can see it on your face.",
        "Tum haveli hi jaa rahe ho, hai na. Chehre se dikh raha hai.",
        "तुम हवेली ही जा रहे हो, है ना। चेहरे से दिख रहा है।",
    ),
    "dialogue.dhaba.warning_01": (
        "There is a thing in that forest. It walks when the snow is loud.",
        "Us jungle mein ek cheez hai. Jab barf zor se girti hai, tab woh chalti hai.",
        "उस जंगल में एक चीज़ है। जब बर्फ़ ज़ोर से गिरती है, तब वह चलती है।",
    ),
    "dialogue.dhaba.warning_02": (
        "If you hear someone calling your name from behind you — that is not me.",
        "Agar peeche se koi tumhara naam le — woh main nahi hoon.",
        "अगर पीछे से कोई तुम्हारा नाम ले — वह मैं नहीं हूँ।",
    ),
    "dialogue.dhaba.radio_handoff": (
        "Take the radio. It still catches one voice, and that voice is not from here.",
        "Radio le lo. Abhi bhi ek awaaz pakadta hai, aur woh awaaz yahan ki nahi hai.",
        "रेडियो ले लो। अभी भी एक आवाज़ पकड़ता है, और वह आवाज़ यहाँ की नहीं है।",
    ),
    "dialogue.dhaba.chai_offer": (
        "Drink. The cold up there gets into the bones, and it does not come out.",
        "Pee lo. Upar ki thand haddi mein utar jaati hai, phir nikalati nahi.",
        "पी लो। ऊपर की ठंड हड्डी में उतर जाती है, फिर निकलती नहीं।",
    ),
    "dialogue.dhaba.ask_tara": (
        "Tara? My Tara? Who told you that name?",
        "Tara? Meri Tara? Ye naam tumhe kisne bataya?",
        "तारा? मेरी तारा? ये नाम तुम्हें किसने बताया?",
    ),
    "dialogue.choice.ask_about_tara": (
        "Ask about the photograph", "Photo ke baare mein poochho", "तस्वीर के बारे में पूछें",
    ),
    "dialogue.choice.ask_about_bus": (
        "Ask why the bus left", "Poochho bus kyun chali gayi", "पूछें बस क्यों चली गई",
    ),
    "dialogue.dhaba.bus_answer": (
        "The driver saw the light in the trees. He has not driven this road in twelve years either.",
        "Driver ne pedon mein roshni dekhi. Woh bhi baarah saal se is raaste par nahi aaya.",
        "ड्राइवर ने पेड़ों में रोशनी देखी। वह भी बारह साल से इस रास्ते पर नहीं आया।",
    ),
    "dialogue.forest.anomaly_01": (
        "The trees are holding their breath.", "Ped saans rok ke khade hain.",
        "पेड़ साँस रोक कर खड़े हैं।",
    ),
    "dialogue.forest.anomaly_02": (
        "Something is walking behind you, at exactly your speed.",
        "Koi tumhare peeche chal raha hai, bilkul tumhari raftaar se.",
        "कोई तुम्हारे पीछे चल रहा है, बिल्कुल तुम्हारी रफ़्तार से।",
    ),
    "dialogue.forest.anomaly_03": (
        "Do not turn around. Keep walking.", "Palatna mat. Chalte raho.",
        "पलटना मत। चलते रहो।",
    ),
    "dialogue.forest.hollow_tree": (
        "The tree is hollow, and it is warm. Wood should not be warm.",
        "Ped khaali hai, aur garam hai. Lakdi garam nahi hoti.",
        "पेड़ खाली है, और गरम है। लकड़ी गरम नहीं होती।",
    ),
    "dialogue.mansion.gate_01": (
        "The gate is already open. Someone expected the snow to bring you.",
        "Gate khula hai. Kisi ko pata tha ki barf tumhe layegi.",
        "गेट खुला है। किसी को पता था कि बर्फ़ तुम्हें लाएगी।",
    ),
    "dialogue.mansion.gate_02": (
        "Inside, a lamp is burning. It has been burning since the last snow, they say.",
        "Andar ek diya jal raha hai. Kehte hain pichhli barf se jal raha hai.",
        "अंदर एक दीया जल रहा है। कहते हैं पिछली बर्फ़ से जल रहा है।",
    ),
    "dialogue.item.pickup_generic": (
        "Picked up.", "Utha liya.", "उठा लिया।",
    ),
    "dialogue.hiding.breath": (
        "Hold still. Your breathing is louder than the snow.",
        "Hilna mat. Tumhari saans barf se zyada tez hai.",
        "हिलना मत। तुम्हारी साँस बर्फ़ से ज़्यादा तेज़ है।",
    ),
}

# ── Dialogue graph ───────────────────────────────────────────────────────────────────────────────
# Node ids mirror localisation keys. `next` links are explicit; `choices` branch.
SPEAKERS = {
    "bhim": "speaker.bhim_chacha",
    "narr": "speaker.narrator",
}

GRAPH = {
    "chapterId": "ch01",
    "startNodes": ["dlg.dhaba.arrival", "dlg.forest.stalker", "dlg.mansion.gate"],
    "dialogues": [
        {
            "dialogueId": "dlg.dhaba.arrival",
            "zoneId": "z2_dhaba",
            "speakerRootKey": "speaker.bhim_chacha",
            "requiredFlag": "",
            "absentIfFlagSet": "flag.ch01.dhaba_met_bhim",
            "setsCompletionFlag": "flag.ch01.dhaba_met_bhim",
            "interruptible": True,
            "root": {
                "textKey": "dialogue.dhaba.greet.01",
                "speaker": "bhim",
                "kind": "Speech",
                "fallbackDuration": 4.6,
                "next": {
                    "textKey": "dialogue.dhaba.greet.02",
                    "speaker": "bhim",
                    "kind": "Speech",
                    "fallbackDuration": 4.2,
                    "next": {
                        "textKey": "dialogue.dhaba.greet.03",
                        "speaker": "bhim",
                        "kind": "Speech",
                        "fallbackDuration": 3.8,
                        "choices": [
                            {"textKey": "dialogue.choice.ask_about_tara", "next": {
                                "textKey": "dialogue.dhaba.ask_tara",
                                "speaker": "bhim",
                                "kind": "Speech",
                                "fallbackDuration": 3.2,
                                "setsFlag": "flag.ch01.asked_about_tara",
                                "next": {
                                    "textKey": "dialogue.dhaba.radio_handoff",
                                    "speaker": "bhim",
                                    "kind": "Speech",
                                    "fallbackDuration": 4.4,
                                    "setsFlag": "flag.ch01.radio_offered",
                                    "next": {
                                        "textKey": "dialogue.dhaba.warning_01",
                                        "speaker": "bhim",
                                        "kind": "Speech",
                                        "fallbackDuration": 4.0,
                                        "next": {
                                            "textKey": "dialogue.dhaba.warning_02",
                                            "speaker": "bhim",
                                            "kind": "Speech",
                                            "fallbackDuration": 4.2,
                                        },
                                    },
                                },
                            }},
                            {"textKey": "dialogue.choice.ask_about_bus", "next": {
                                "textKey": "dialogue.dhaba.bus_answer",
                                "speaker": "bhim",
                                "kind": "Speech",
                                "fallbackDuration": 4.8,
                                "next": {
                                    "textKey": "dialogue.dhaba.radio_handoff",
                                    "speaker": "bhim",
                                    "kind": "Speech",
                                    "fallbackDuration": 4.4,
                                    "setsFlag": "flag.ch01.radio_offered",
                                    "next": {
                                        "textKey": "dialogue.dhaba.warning_01",
                                        "speaker": "bhim",
                                        "kind": "Speech",
                                        "fallbackDuration": 4.0,
                                        "next": {
                                            "textKey": "dialogue.dhaba.warning_02",
                                            "speaker": "bhim",
                                            "kind": "Speech",
                                            "fallbackDuration": 4.2,
                                        },
                                    },
                                },
                            }},
                        ],
                    },
                },
            },
        },
        {
            "dialogueId": "dlg.dhaba.chai",
            "zoneId": "z2_dhaba",
            "speakerRootKey": "speaker.bhim_chacha",
            "requiredFlag": "flag.ch01.dhaba_met_bhim",
            "absentIfFlagSet": "",
            "setsCompletionFlag": "flag.ch01.chai_shared",
            "interruptible": True,
            "root": {
                "textKey": "dialogue.dhaba.chai_offer",
                "speaker": "bhim",
                "kind": "Speech",
                "fallbackDuration": 4.0,
                "setsFlag": "flag.ch01.chai_shared",
            },
        },
        {
            "dialogueId": "dlg.radio.warning",
            "zoneId": "z2_dhaba",
            "speakerRootKey": "speaker.narrator",
            "requiredFlag": "flag.ch01.radio_carried",
            "absentIfFlagSet": "",
            "setsCompletionFlag": "flag.ch01.heard_warning",
            "interruptible": False,
            "root": {
                "textKey": "dialogue.dhaba.radio_warning",
                "speaker": "narr",
                "kind": "RadioBroadcast",
                "fallbackDuration": 5.4,
                "radioBroadcastId": "rd_dhaba_warning",
                "setsFlag": "flag.ch01.heard_warning",
            },
        },
        {
            "dialogueId": "dlg.forest.stalker",
            "zoneId": "z3_forest",
            "speakerRootKey": "speaker.narrator",
            "requiredFlag": "",
            "absentIfFlagSet": "flag.ch01.forest_passed",
            "setsCompletionFlag": "flag.ch01.forest_passed",
            "interruptible": False,
            "root": {
                "textKey": "dialogue.forest.anomaly_01",
                "speaker": "narr",
                "kind": "ThoughtNarration",
                "fallbackDuration": 3.0,
                "next": {
                    "textKey": "dialogue.forest.anomaly_02",
                    "speaker": "narr",
                    "kind": "ThoughtNarration",
                    "fallbackDuration": 3.6,
                    "setsFlag": "flag.ch01.stalker_seen",
                    "next": {
                        "textKey": "dialogue.forest.anomaly_03",
                        "speaker": "narr",
                        "kind": "RadioBroadcast",
                        "fallbackDuration": 2.8,
                        "radioBroadcastId": "rd_forest_caller",
                    },
                },
            },
        },
        {
            "dialogueId": "dlg.forest.hide",
            "zoneId": "z3_forest",
            "speakerRootKey": "speaker.narrator",
            "requiredFlag": "flag.ch01.stalker_seen",
            "absentIfFlagSet": "",
            "setsCompletionFlag": "flag.ch01.hid_in_hollow_tree",
            "interruptible": False,
            "root": {
                "textKey": "dialogue.forest.hollow_tree",
                "speaker": "narr",
                "kind": "MemoryEcho",
                "fallbackDuration": 4.2,
                "next": {
                    "textKey": "dialogue.hiding.breath",
                    "speaker": "narr",
                    "kind": "ThoughtNarration",
                    "fallbackDuration": 3.4,
                },
            },
        },
        {
            "dialogueId": "dlg.mansion.gate",
            "zoneId": "z4_mansion",
            "speakerRootKey": "speaker.narrator",
            "requiredFlag": "flag.ch01.forest_passed",
            "absentIfFlagSet": "",
            "setsCompletionFlag": "flag.ch01.reached_mansion",
            "interruptible": True,
            "root": {
                "textKey": "dialogue.mansion.gate_01",
                "speaker": "narr",
                "kind": "ThoughtNarration",
                "fallbackDuration": 3.6,
                "next": {
                    "textKey": "dialogue.mansion.gate_02",
                    "speaker": "narr",
                    "kind": "MemoryEcho",
                    "fallbackDuration": 4.4,
                },
            },
        },
    ],
}

# Voice-over clip keys: every spoken (non-narrator-thought) line ships a clip id. Subtitles and audio
# must ship as a pair, so the id is derived from the key rather than hand-typed.
NO_VOICE_PREFIXES = ("dialogue.choice.",)


def voice_key(key: str) -> str:
    if key.startswith(NO_VOICE_PREFIXES):
        return ""
    return "vo." + key.replace("dialogue.", "").replace(".", "_")


def build_text_table() -> dict:
    keys: dict[str, dict[str, str]] = {}

    def add(key: str, triple: tuple[str, str, str], voiced: bool = False) -> None:
        english, hinglish, hindi = triple
        if english is None or hinglish is None or hindi is None:
            raise SystemExit(f"Key '{key}' is missing a shipping language.")
        keys[key] = {
            "en": english,
            "hgh": hinglish,
            "hi": hindi,
            "voice": voice_key(key) if voiced else "",
        }

    for table in (PROMPTS, PLACES, SETTINGS):
        for key, triple in table.items():
            add(key, triple)
    for key, triple in DIALOGUE.items():
        add(key, triple, voiced=not key.startswith(NO_VOICE_PREFIXES))

    return {"version": 1, "chapterId": "ch01", "keys": keys}


def iter_lines(node: dict):
    """Depth-first walk of a dialogue node, yielding every line exactly once."""
    if not node:
        return
    yield node
    for choice in node.get("choices", []) or []:
        yield from iter_lines(choice.get("next"))
    yield from iter_lines(node.get("next"))


def validate(graph: dict, table: dict) -> list[str]:
    problems: list[str] = []
    known = set(table["keys"])
    node_keys: set[str] = set()

    for dialogue in graph["dialogues"]:
        for line in iter_lines(dialogue.get("root")):
            key = line.get("textKey")
            node_keys.add(key)
            if key not in known:
                problems.append(f"{dialogue['dialogueId']}: text key '{key}' has no entry")
            if line.get("speaker") not in SPEAKERS:
                problems.append(f"{dialogue['dialogueId']}: unknown speaker '{line.get('speaker')}'")
            if line.get("kind") not in {"Speech", "RadioBroadcast", "MemoryEcho", "ThoughtNarration"}:
                problems.append(f"{dialogue['dialogueId']}: unknown kind '{line.get('kind')}'")
            if line.get("kind") == "RadioBroadcast" and not line.get("radioBroadcastId"):
                problems.append(f"{dialogue['dialogueId']}: radio line '{key}' has no broadcast id")
            for choice in line.get("choices", []) or []:
                choice_key = choice.get("textKey")
                node_keys.add(choice_key)
                if choice_key not in known:
                    problems.append(f"{dialogue['dialogueId']}: choice key '{choice_key}' has no entry")

    for key in sorted(node_keys):
        entry = table["keys"].get(key)
        if entry and len(entry["en"]) > 118 and key.startswith("dialogue."):
            # Subtitle lines must fit two lines on a phone at 0.85 render scale.
            problems.append(f"'{key}' is {len(entry['en'])} characters; subtitles cap at 118")

    start = {d["dialogueId"] for d in graph["dialogues"]}
    for node in graph.get("startNodes", []):
        if node not in start:
            problems.append(f"startNodes references unknown dialogue '{node}'")

    return problems


def check_code_coverage(table: dict) -> list[str]:
    """Every localisation key hard-coded in C# must exist in the table."""
    known = set(table["keys"])
    pattern = re.compile(r'"((?:prompt|checkpoint|dialogue|zone|item|clue|speaker|chapter|hud|journal)'
                         r'\.[a-zA-Z0-9_.]+)"')
    referenced: dict[str, list[str]] = {}
    for path in (REPO / "Assets/_Project/Scripts").rglob("*.cs"):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            referenced.setdefault(match.group(1), []).append(str(path.relative_to(REPO)))

    # `flag.*` keys are progression flags, not localisable strings.
    missing = sorted(key for key in referenced if key not in known and not key.startswith("flag."))
    return [f"'{key}' is used in {referenced[key][0]} but has no text entry" for key in missing]


def write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")


def main() -> int:
    table = build_text_table()
    problems = validate(GRAPH, table)
    problems += check_code_coverage(table)

    if problems:
        print(f"{len(problems)} content problem(s):")
        for problem in problems:
            print("  -", problem)
        return 1

    write(TEXT_PATH, table)
    write(GRAPH_PATH, GRAPH)

    lines = sum(1 for d in GRAPH["dialogues"] for _ in iter_lines(d.get("root")))
    flags = sorted({line.get("setsFlag") for d in GRAPH["dialogues"] for line in iter_lines(d.get("root"))
                    if line.get("setsFlag")})
    print(f"Wrote {TEXT_PATH.relative_to(REPO)}: {table['keys'].__len__()} keys x 3 languages")
    print(f"Wrote {GRAPH_PATH.relative_to(REPO)}: {len(GRAPH['dialogues'])} dialogues, {lines} lines, "
          f"{len(flags)} progression flags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
