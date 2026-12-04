"""Japanese vocabulary difficulty evaluation.

Replaces A001's CEFR + English word-frequency logic with:
  1. Sudachi morphological analysis (dictionary form, reading, part of speech)
  2. JLPT N5-N1 vocabulary lists (data/n*.csv) as the level source
  3. wordfreq (ja) as a fallback for words that are not in any JLPT list
"""
import csv
import logging
import re
import threading
from pathlib import Path

from wordfreq import word_frequency

logger = logging.getLogger(__name__)

DATA_DIR_DEFAULT = Path(__file__).resolve().parent / "data"

# Higher number == easier. When a word appears in several lists, the easiest wins.
JLPT_LEVELS = ("N1", "N2", "N3", "N4", "N5")

KANJI_RE = re.compile(r"[一-鿿㐀-䶿々〆ヶ]")
HIRAGANA_RE = re.compile(r"^[ぁ-ゟーー]+$")
KATAKANA_RE = re.compile(r"^[゠-ヿー]+$")
JP_WORD_RE = re.compile(r"[ぁ-ゟ゠-ヿ一-鿿㐀-䶿ー々〆ヶ]+")

# Part-of-speech (Sudachi level 1) that can be vocabulary candidates.
CONTENT_POS = {"名詞", "動詞", "形容詞", "形状詞", "副詞", "連体詞", "感動詞"}
# Level-2 POS values that never make useful vocabulary entries.
EXCLUDED_POS2 = {"数詞", "非自立可能", "助数詞", "固有名詞"}

DEFAULT_DIFFICULTY_CONFIG = {
    "difficult_levels": {"N3", "N2", "N1"},
    "split_mode": "B",
    "min_unknown_length": 2,
    "unknown_frequency_threshold": 0.00002,
    "include_katakana_unknown": False,
    "jlpt_data_dir": DATA_DIR_DEFAULT,
}

_lock = threading.Lock()
_tokenizer_cache = {}
_jlpt_cache = {"dir": None, "words": None}


def katakana_to_hiragana(text):
    return "".join(
        chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch
        for ch in text
    )


def has_kanji(text):
    return bool(KANJI_RE.search(text))


def get_tokenizer(split_mode="B"):
    key = split_mode.upper()
    with _lock:
        if key in _tokenizer_cache:
            return _tokenizer_cache[key]
        from sudachipy import dictionary, tokenizer

        mode = {
            "A": tokenizer.Tokenizer.SplitMode.A,
            "B": tokenizer.Tokenizer.SplitMode.B,
            "C": tokenizer.Tokenizer.SplitMode.C,
        }.get(key, tokenizer.Tokenizer.SplitMode.B)
        try:
            tok = dictionary.Dictionary().create()
        except Exception as exc:  # pragma: no cover - dictionary package missing
            raise RuntimeError(
                "SudachiPy dictionary unavailable; install sudachidict_core"
            ) from exc
        _tokenizer_cache[key] = (tok, mode)
        return _tokenizer_cache[key]


def tokenize(text, split_mode="B"):
    tok, mode = get_tokenizer(split_mode)
    return tok.tokenize(text, mode)


def reading_of_dictionary_form(dictionary_form, split_mode="B"):
    """Hiragana reading of a dictionary-form word (not of the inflected surface)."""
    if not has_kanji(dictionary_form):
        return katakana_to_hiragana(dictionary_form) if KATAKANA_RE.match(dictionary_form) else dictionary_form
    reading = "".join(m.reading_form() for m in tokenize(dictionary_form, split_mode))
    return katakana_to_hiragana(reading)


def load_jlpt_words(data_dir):
    """Return {word: (level, reading)} and {kana_only_word: level}."""
    data_dir = Path(data_dir)
    with _lock:
        if _jlpt_cache["dir"] == str(data_dir) and _jlpt_cache["words"] is not None:
            return _jlpt_cache["words"]

    words = {}
    for level in JLPT_LEVELS:
        path = data_dir / f"{level.lower()}.csv"
        if not path.exists():
            logger.warning("JLPT list missing: %s", path)
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                expression = (row.get("expression") or "").strip()
                reading = katakana_to_hiragana((row.get("reading") or "").strip())
                if not expression:
                    continue
                # Keep the easiest level when a word is listed in several files.
                current = words.get(expression)
                if current is None or JLPT_LEVELS.index(level) > JLPT_LEVELS.index(current[0]):
                    words[expression] = (level, reading)

    logger.info("Loaded %d JLPT words from %s", len(words), data_dir)
    with _lock:
        _jlpt_cache["dir"] = str(data_dir)
        _jlpt_cache["words"] = words
    return words


def parse_levels(value, default):
    levels = {item.strip().upper() for item in str(value).split(",") if item.strip()}
    levels &= set(JLPT_LEVELS)
    return levels or set(default)


def normalize_word(raw_word):
    return str(raw_word).strip().strip(".,!?;:\"()[]{}<>。、！？「」『』（）・…").strip()


def classify_word(dictionary_form, config, jlpt_words):
    """Return (is_difficult, level_text)."""
    entry = jlpt_words.get(dictionary_form)
    if entry:
        level = entry[0]
        return level in config["difficult_levels"], level

    # Hiragana-only words outside the lists are almost always basic grammar words.
    if HIRAGANA_RE.match(dictionary_form):
        return False, ""

    if not has_kanji(dictionary_form):
        if not config["include_katakana_unknown"]:
            return False, ""
    if len(dictionary_form) < config["min_unknown_length"]:
        return False, ""

    freq = word_frequency(dictionary_form, "ja")
    return freq < config["unknown_frequency_threshold"], ""


def find_difficult_words(text, config, filter_words=None, skip_words=None, skip_proper_nouns=True):
    """Analyse text and return an ordered list of (dictionary_form, hiragana_reading).

    Proper nouns (固有名詞) and any word in filter_words/skip_words are ignored.
    """
    filter_words = set(filter_words or ()) | set(skip_words or ())
    if not text.strip():
        return []

    jlpt_words = load_jlpt_words(config["jlpt_data_dir"])
    seen = set()
    result = []
    for morpheme in tokenize(text, config["split_mode"]):
        pos = morpheme.part_of_speech()
        if pos[0] not in CONTENT_POS:
            continue
        if pos[1] == "固有名詞" and skip_proper_nouns:
            continue
        if pos[1] in EXCLUDED_POS2 and pos[1] != "固有名詞":
            continue

        word = normalize_word(morpheme.dictionary_form())
        if not word or not JP_WORD_RE.fullmatch(word):
            continue
        if word in seen or word in filter_words:
            continue
        seen.add(word)

        difficult, level = classify_word(word, config, jlpt_words)
        if not difficult:
            continue

        entry = jlpt_words.get(word)
        if entry and entry[1] and has_kanji(word):
            reading = entry[1]
        else:
            reading = reading_of_dictionary_form(word, config["split_mode"])
        logger.info("Difficult word=%s reading=%s jlpt=%s", word, reading, level or "unlisted")
        result.append((word, reading))
    return result
