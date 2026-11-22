import re


def reply_language(text, detected, previous):
    request = re.sub(r"[\s。，、？！,.!?]", "", text)
    if re.search(r"(?:用|講|讲|說|说|轉|转|換|换)(?:返|成|用)?(?:廣東話|广东话|粵語|粤语|白話|白话)", request):
        return "yue"
    if re.search(r"(?:用|講|讲|說|说|轉|转|換|换)(?:返|成|用)?(?:普通[话話]|國語|国语)", request):
        return "zh"
    if re.fullmatch(r"[嗯哦噢啊好呀係系是对對唔得啦喔嘛]+", request) and len(request) <= 4:
        return previous
    return detected if detected in {"zh", "yue"} else previous


def speaking_rate(text, rate):
    if re.search(r"慢[点點啲一]|慢慢[说說講讲]", text):
        return 0.82
    if re.search(r"正常[语語]速|平[时時][嘅的]速度", text):
        return 1.0
    return rate
