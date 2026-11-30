import re


LANGUAGES = {"selfhost": ("zh", "yue", "en"), "bailian": ("zh", "yue", "minnan", "shandong")}
NAMES = {
    "zh": r"普通[话話]|國語|国语|mandarin(?: chinese)?",
    "yue": r"廣東話|广东话|粵語|粤语|白話|白话|cantonese",
    "en": r"英[语語文]|english",
    "minnan": r"[闽閩]南[语語话話]|台[语語]|臺語|hokkien",
    "shandong": r"(?:山东|山東)[话話]|shandong(?: dialect)?",
}
COMMAND = (r"(?:^|[，,。！!?？]\s*)(?:(?:我想|咱[们們]|咱|我们|我們|接下[来來]|而家|麻[烦煩]你|可以|請你?|请你?)\s*)*"
           r"(?:改[用说說講讲]|切[换換]|改|用|講|讲|說|说|轉|转|換|换)(?:一下)?(?:回|到|返|成|用)?\s*")
EN_COMMAND = (r"(?:^|[,.!?]\s*)(?:(?:please|let[’']s|can (?:we|you)|could (?:we|you))\s+)*"
              r"(?:switch(?: back)? to|speak|use|reply in|go back to)\s+")


def requested_language(text):
    for language, name in NAMES.items():
        if re.search(r"(?:" + COMMAND + "|" + EN_COMMAND + ")(?:" + name + r")(?![a-z])", text.strip(), re.I):
            return language
    return None


def reply_language(text, detected, previous, preference="auto", supported=("zh", "yue", "en")):
    if preference in supported:
        return preference
    request = requested_language(text)
    if request in supported:
        return request
    brief = re.sub(r"[\s。，、？！,.!?]", "", text).casefold()
    if (len(brief) <= 4 and re.fullmatch(r"[嗯哦噢啊好呀係系是对對唔得啦喔嘛]+", brief)
            or brief in {"yes", "yeah", "ok", "okay", "hmm", "uhhuh", "sure"}):
        return previous
    return detected if detected in supported else previous


def speaking_rate(text, rate):
    if re.search(r"慢[点點啲一]|慢慢[说說講讲]|slow(?:er| down)|more slowly", text, re.I):
        return 0.82
    if re.search(r"正常[语語]速|平[时時][嘅的]速度|normal (?:speed|pace)", text, re.I):
        return 1.0
    return rate
