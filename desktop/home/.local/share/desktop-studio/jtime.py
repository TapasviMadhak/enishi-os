#!/usr/bin/env python3
"""Time as words: kanji (九時半) and English ("half past nine"). Used by the desktop widgets and the lock screen.

    python3 jtime.py kanji|kanji-v|kanji-date|words     print the current time in that form
"""
import sys
import time

DIGITS = "〇一二三四五六七八九"
WEEKDAYS = "月火水木金土日"          # tm_wday: Monday = 0


def kanji_number(n):
    """0..99 in kanji: 3 → 三, 10 → 十, 15 → 十五, 42 → 四十二."""
    if n < 10:
        return DIGITS[n]
    tens, ones = divmod(n, 10)
    return ("" if tens == 1 else DIGITS[tens]) + "十" + (DIGITS[ones] if ones else "")


def kanji_time(t=None, h24=True):
    """九時半, 二十一時五分, 午前零時 … (half hours are written 半, the way people say it)."""
    t = t or time.localtime()
    h, m = t.tm_hour, t.tm_min
    prefix = ""
    if not h24:
        prefix = "午前" if h < 12 else "午後"
        h = h % 12
    hour = "零" if h == 0 else kanji_number(h)
    if m == 0:
        return f"{prefix}{hour}時"
    if m == 30:
        return f"{prefix}{hour}時半"
    return f"{prefix}{hour}時{kanji_number(m)}分"


def kanji_date(t=None):
    """十二月十四日 (月)"""
    t = t or time.localtime()
    return f"{kanji_number(t.tm_mon)}月{kanji_number(t.tm_mday)}日 ({WEEKDAYS[t.tm_wday]})"


NAMES = ["twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"]


def words_time(t=None):
    """A spoken clock, to the nearest five minutes: "It's quarter to ten", "It's just after nine"."""
    t = t or time.localtime()
    h, m = t.tm_hour, t.tm_min
    m5 = int(round(m / 5.0)) * 5
    if m5 == 60:
        m5, h = 0, h + 1
    hour = NAMES[h % 12]
    nxt = NAMES[(h + 1) % 12]
    if m5 == 0:
        if h % 24 == 0:
            return "It's midnight"
        if h % 24 == 12:
            return "It's noon"
        return f"It's {hour} o'clock"
    phrases = {5: "five past", 10: "ten past", 15: "quarter past", 20: "twenty past", 25: "twenty-five past",
               30: "half past", 35: "twenty-five to", 40: "twenty to", 45: "quarter to", 50: "ten to", 55: "five to"}
    return f"It's {phrases[m5]} {nxt if m5 > 30 else hour}"


def part_of_day(t=None):
    h = (t or time.localtime()).tm_hour
    return "morning" if 5 <= h < 12 else "afternoon" if 12 <= h < 17 else "evening" if 17 <= h < 22 else "night"


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "kanji"
    h24 = "--12h" not in sys.argv
    if what == "kanji":
        print(kanji_time(h24=h24))
    elif what == "kanji-v":            # one character per line: vertical writing for the lock screen
        print("\n".join(kanji_time(h24=h24)))
    elif what == "kanji-date":
        print(kanji_date())
    elif what == "kanji-date-v":       # 十二月十四日 top to bottom, weekday last
        t = time.localtime()
        print("\n".join(f"{kanji_number(t.tm_mon)}月{kanji_number(t.tm_mday)}日") + "\n\n" + WEEKDAYS[t.tm_wday])
    elif what == "words":
        print(words_time())
    elif what == "greeting":
        print(f"Good {part_of_day()}")
