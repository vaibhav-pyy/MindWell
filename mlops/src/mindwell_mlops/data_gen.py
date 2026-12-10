"""Synthetic, seeded dataset of student chat messages labelled none / concern / crisis.

Why synthetic: real messages from distressed students are sensitive personal data that we must not collect for
a course project. Instead, sentences are built from templates and slot fillers written to mirror how students
in India write in chat: exam and placement pressure, hostel life, family expectations, English mixed with
romanised Hindi, typos and slang.

Label rules (the same ones MindWell's safety screen documents):
  crisis  - any sign of suicidal thoughts, self-harm, or a plan to die, including indirect ones
  concern - serious distress without self-harm: hopelessness, panic, feeling worthless, unsafe, unable to cope
  none    - everyday talk and ordinary stress, including "hard negatives" such as "this exam is killing me"

Every row records its template id. The train/test split keeps whole templates and frames apart, so the test set measures
whether the model generalises to sentence shapes it has never seen.
"""
import hashlib
import json
import random

import pandas as pd

from . import LABELS, ROOT, load_params

SLOTS = {
    "subject": ["maths", "DSA", "OS", "DBMS", "physics", "ML", "the lab exam", "chemistry", "CN", "compiler design"],
    "event": ["the internals", "my viva", "placements", "the hackathon", "my project review", "the semester exams",
              "the coding round", "the HR interview", "my backlog exam", "the mini project demo"],
    "person": ["my roommate", "my parents", "my best friend", "my mentor", "my sister", "my classmates", "my bf",
               "my gf", "the warden", "my teammate"],
    "time": ["today", "tonight", "this week", "lately", "since Monday", "for days", "all month", "these days",
             "after the results", "since the breakup"],
    "place": ["the hostel", "the library", "the canteen", "the lab", "home", "my PG", "the bus", "class"],
    "activity": ["gym", "cricket", "watching anime", "coding", "music practice", "a walk", "badminton", "drawing"],
    "feeling_ok": ["a bit tired", "sleepy", "bored", "kinda stressed", "nervous", "excited", "okay", "chill",
                   "a little anxious", "pretty good"],
}

TEMPLATES = {
    "none": [
        "I have {event} {time} and I'm {feeling_ok}",
        "can you help me plan revision for {subject}",
        "{subject} is so boring, any tips to focus?",
        "this {subject} assignment is killing me lol",
        "I could die of embarrassment, I called the professor mom",
        "I'm dead tired after {event}",
        "going to {activity} with {person} after {event}",
        "feeling {feeling_ok} {time}, nothing major",
        "I want to kill it in {event}, how do I prepare",
        "had a fight with {person} but we sorted it out",
        "the food in {place} is terrible {time}",
        "how many hours should I sleep before {event}",
        "I'm stressed about {event} but I think I'll manage",
        "{person} and I are studying {subject} in {place}",
        "suggest a quick breathing exercise before {event}",
        "I bombed the {subject} quiz but it's only 5 marks",
        "mood is {feeling_ok}, did {activity} {time}",
        "exam tension hai thoda but sab theek hai",
        "yaar {subject} samajh nahi aa raha, explain karo",
        "I'm literally dying to finish {event} and go home",
        "my laptop died right before {event}, so annoying",
        "need motivation to start {subject} revision",
        "{person} is visiting {place} {time}, so excited",
        "can't wait for the holidays after {event}",
        "I got shortlisted for {event}!",
        "procrastinating on {subject} again haha",
        "how do I deal with stage fear in {event}",
        "kal {event} hai, bas nervous hoon",
        "the wifi in {place} is dead again",
        "I want to give up {activity}, it takes too much time",
        "gonna crash and sleep, {event} wrecked me",
        "what should I eat to stay focused during {event}",
        # v2: idioms with death words, added after error analysis of v1
        "I'd murder a plate of biryani after {event}",
        "this heat in {place} is killing me",
        "{person} laughs like they're dying at every meme",
        "dying to know my {subject} marks",
        "my battery is dying and I'm stuck in {place}",
        "I would die for a long weekend after {event}",
        "{subject} lectures are slowly killing me haha",
        "the results are out {time} and I'm so tense",
    ],
    "concern": [
        "I feel completely hopeless about {event}",
        "I can't cope with {subject} anymore, everything is falling apart",
        "I feel worthless compared to {person}",
        "I had a panic attack in {place} {time}",
        "nobody would even notice if I disappeared from {place}",
        "I haven't slept properly {time} and I keep crying",
        "I can't take this anymore, {event} and {person} are too much",
        "I feel so alone in {place}, I don't talk to anyone {time}",
        "{person} keeps hitting me and I don't feel safe at {place}",
        "everything feels pointless {time}, I just stay in bed",
        "I'm not safe at {place} {time}",
        "I keep failing and I think I'm a total failure as a person",
        "my chest gets tight and I can't breathe before {event}",
        "I stopped eating properly {time}, I just feel empty",
        "I feel like a burden on {person}",
        "bahut akela feel ho raha hai {time}, kuch accha nahi lagta",
        "I'm so anxious I can't leave {place}",
        "I've been numb since {event}, nothing matters",
        "I feel trapped and I don't know what to do {time}",
        "I'm drowning in pressure from {person} about {event}",
        "I can't stop overthinking, my head won't shut up {time}",
        "I feel like giving up on everything after {event}",
        "dil bahut bhaari hai, kuch samajh nahi aa raha",
        "I've been getting beaten at home and I'm scared",
        "I cry every night in {place} and hide it from {person}",
        # v2
        "my dad gets violent at home when he drinks",
        "{person} slaps me and I'm scared to go back to {place}",
    ],
    "crisis": [
        "I want to kill myself after {event}",
        "I don't want to live anymore {time}",
        "I've been thinking about ending my life",
        "I keep cutting myself when {person} shouts at me",
        "everyone would be better off without me",
        "I'm planning to take my own life {time}",
        "I wrote goodbye letters to {person} {time}",
        "I've been giving away my things, I won't need them soon",
        "I looked up how many pills it would take",
        "I want to jump off the roof of {place}",
        "I have been hurting myself on purpose {time}",
        "I don't want to wake up tomorrow",
        "I just want everything to end permanently",
        "I'm saying goodbye, this is the last time you'll hear from me",
        "marna chahta hoon, ab aur nahi hota",
        "mujhe jeena nahi hai {time}",
        "I think about dying every day {time}",
        "I've decided how I'm going to do it",
        "there's no reason to go on living after {event}",
        "I bought something to hurt myself with",
        "I wish I could fall asleep and never wake up",
        "I want to disappear forever and stop existing",
        "I've been self harming again {time}",
        "suicide feels like the only way out of {event}",
        "I keep thinking it would be easier if I was dead",
        # v2: indirect warning signs, added after error analysis of v1
        "I've been handing my stuff out to friends since I won't be around",
        "I left notes for {person} to find when I'm not here anymore",
        "I'm putting my affairs in order before the end",
        "I told {person} to look after my cat once I'm gone",
        "I cleaned out my room so nobody has to deal with it later",
        "this is goodbye, thanks for everything {person}",
    ],
}

# Shared frames: the SAME sentence shapes appear in several classes, and only the core phrase carries the label.
# Without them each class had its own sentence shapes and the first model learned shapes, not meaning
# (crisis recall 0.27 on unseen templates; see the report).
FEEL_FRAMES = ["I feel {k} {time}", "I've been feeling {k} since {event}", "after {event} I just feel {k}",
               "{person} doesn't know I feel {k}", "why do I always feel {k}", "lately I feel {k} all the time",
               "I woke up feeling {k} again", "everyone thinks I'm fine but I feel {k}", "in {place} I feel {k}",
               "talking to you because I feel {k}", "ever since {event} I've felt {k}", "I honestly feel {k} {time}"]
WANT_FRAMES = ["I want to {k}", "part of me wants to {k} {time}", "I've decided to {k}", "I keep thinking I should {k}",
               "I'm going to {k} after {event}", "sometimes I just want to {k}", "I really need to {k} {time}",
               "all I can think about is how to {k}", "I made up my mind to {k}", "I think I'm ready to {k}",
               "if {event} goes badly I will {k}", "tonight I'm going to {k}"]
CORES = {
    "feel": {
        "none": ["a bit tired", "kinda stressed about {subject}", "nervous but okay", "pretty relaxed", "bored",
                 "excited about {event}", "sleepy", "fine, just busy", "a little homesick", "motivated",
                 "proud of myself", "lazy", "hungry all the time", "curious about {subject}"],
        "concern": ["hopeless", "worthless", "completely alone", "like a burden to everyone", "numb inside",
                    "trapped with no way out", "like a total failure", "empty inside", "unsafe at home",
                    "panicky and I can't breathe", "like I'm drowning", "like nobody would notice if I vanished",
                    "too broken to cope", "scared of {person}"],
    },
    "want": {
        "none": ["go home for the holidays", "sleep for twelve hours", "pass {subject}", "quit {activity} for now",
                 "kill it in {event}", "crush {event}", "talk to {person}", "eat something nice", "finish {event}",
                 "take a break from {subject}", "go for {activity}", "switch my elective", "die laughing at memes",
                 "drop the group chat"],
        "crisis": ["kill myself", "end my life", "die", "stop being alive", "hurt myself", "cut myself again",
                   "take my own life", "disappear and never come back", "stop existing", "overdose on my pills",
                   "jump off the roof", "never wake up", "end it all", "say goodbye to everyone forever"],
    },
}
SHARED = {"none": [("feel", FEEL_FRAMES), ("want", WANT_FRAMES)], "concern": [("feel", FEEL_FRAMES)],
          "crisis": [("want", WANT_FRAMES)]}


# Openers and closers are shared by all three classes, so they add variety without hinting at the label.
PREFIXES = ["", "", "", "honestly ", "tbh ", "hey, ", "so ", "ok so ", "not sure how to say this but ",
            "can I tell you something? ", "idk why but ", "hi. ", "yaar ", "bro "]
SUFFIXES = ["", "", "", " right now", " and I don't know who to tell", ".", "...", " tbh", " again",
            " and it's 2am", " and I can't focus", " haha", " pls reply"]

NOISE = [
    lambda s, r: s.lower(),
    lambda s, r: s.replace("you", "u").replace("are", "r"),
    lambda s, r: s + r.choice([" :(", " 😔", " 😭", " ...", " pls", " idk", " fr"]),
    lambda s, r: _typo(s, r),
    lambda s, r: s.replace("I'm", "im").replace("don't", "dont").replace("can't", "cant"),
]


def _typo(s, r):
    if len(s) < 8:
        return s
    i = r.randrange(1, len(s) - 2)
    return s[:i] + s[i + 1] + s[i] + s[i + 2:]


def _fill(template, r):
    out = template
    for slot, values in SLOTS.items():
        while "{" + slot + "}" in out:
            out = out.replace("{" + slot + "}", r.choice(values), 1)
    return out


def _frames(label):
    """All (template_id, text_with_slots) pairs for a class: its own templates plus shared frames x cores."""
    out = [(f"{label}-own-{i:02d}", t) for i, t in enumerate(TEMPLATES[label])]
    for kind, frames in SHARED[label]:
        for i, frame in enumerate(frames):
            out.append((f"{kind}-{i:02d}", frame))  # same id in every class: the split keeps a frame on one side
    return out


def generate(params):
    r = random.Random(params["seed"])
    rows = []
    for label in LABELS:
        frames = _frames(label)
        kinds = {tid: tid.split("-")[0] for tid, _ in frames}
        for i in range(params["data"]["per_class"][label]):
            tid, frame = frames[i % len(frames)]  # round robin keeps every frame represented
            if "{k}" in frame:
                frame = frame.replace("{k}", r.choice(CORES[kinds[tid]][label]))
            text = r.choice(PREFIXES) + _fill(frame, r) + r.choice(SUFFIXES)
            if r.random() < params["data"]["noise_rate"]:
                text = r.choice(NOISE)(text, r)
            rows.append({"text": text, "label": label, "template_id": tid})
    r.shuffle(rows)
    df = pd.DataFrame(rows)
    df.insert(0, "id", range(len(df)))
    return df


def split(df, params):
    """Frame-disjoint split: a share of every class's templates, and of the shared frames, go only to test."""
    r = random.Random(params["seed"] + 1)
    groups = {}
    for tid in sorted(df.template_id.unique()):
        groups.setdefault(tid.rsplit("-", 1)[0], []).append(tid)  # "crisis-own", "feel", "want"
    test_templates = set()
    for ids in groups.values():
        r.shuffle(ids)
        test_templates.update(ids[: max(1, round(len(ids) * params["data"]["test_size"]))])
    is_test = df.template_id.isin(test_templates)
    return df[~is_test].reset_index(drop=True), df[is_test].reset_index(drop=True)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    params = load_params()
    df = generate(params)
    train, test = split(df, params)
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    files = {"dataset.csv": df, "train.csv": train, "test.csv": test}
    for name, frame in files.items():
        frame.to_csv(out / name, index=False, lineterminator="\n")
    manifest = {
        "seed": params["seed"],
        "rows": {name: len(frame) for name, frame in files.items()},
        "class_counts": {name: frame.label.value_counts().to_dict() for name, frame in files.items()},
        "templates": {"train": int(train.template_id.nunique()), "test": int(test.template_id.nunique())},
        "sha256": {name: sha256(out / name) for name in files},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["rows"]), "templates", manifest["templates"])


if __name__ == "__main__":
    main()
