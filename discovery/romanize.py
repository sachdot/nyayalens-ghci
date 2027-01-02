"""Rule-based Devanagari to Latin transliteration. Latin text passes through.

Deterministic and deliberately simple: it approximates everyday romanized Hindi,
including schwa deletion, and is not a linguistic standard.
"""
import re
import unicodedata

CONSONANTS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split()))
NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "फ": "f", "ड": "r", "ढ": "rh"}
VOWELS = dict(zip("अआइईउऊऋएऐओऔऑ", "a a i i u u ri e ai o au o".split()))
MATRAS = dict(zip("ािीुूृेैोौॉ", "a i i u u ri e ai o au o".split()))
LABIAL = set("पफबभम")


def _word(match):
    text = match.group()
    syllables = []  # [consonants, vowel, vowel is inherent, trailing nasal]
    joined = False
    for i, ch in enumerate(text):
        following = text[i + 1:i + 2]
        if ch in CONSONANTS:
            sound = NUKTA.get(ch, CONSONANTS[ch]) if following == "\u093c" else CONSONANTS[ch]
            if joined:
                syllables[-1][0].append(sound)
                syllables[-1][1:3] = ["a", True]
            else:
                syllables.append([[sound], "a", True, ""])
            joined = False
        elif ch in VOWELS:
            syllables.append([[], VOWELS[ch], False, ""])
        elif ch in MATRAS and syllables:
            syllables[-1][1:3] = [MATRAS[ch], False]
        elif ch == "\u094d" and syllables:
            syllables[-1][1:3] = ["", False]
            joined = True
        elif ch in "\u0902\u0901" and syllables:
            syllables[-1][3] = "m" if following and following in LABIAL else "n"
            syllables[-1][2] = False
        elif ch == "\u0903" and syllables:
            syllables[-1][3] = "h"
    if len(syllables) > 1 and syllables[-1][2]:
        syllables[-1][1] = ""
    for i in range(len(syllables) - 2, 0, -1):
        cluster, _, inherent, _ = syllables[i]
        following, vowel = syllables[i + 1][:2]
        if inherent and len(cluster) == len(following) == 1 and syllables[i - 1][1] and vowel:
            syllables[i][1] = ""
    return "".join("".join(c) + vowel + nasal for c, vowel, _, nasal in syllables)


def romanize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u0964", ".")
    return re.sub(r"[\u0900-\u097F]+", _word, text)
