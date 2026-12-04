# A002_JpAudioInsertChNTTS

Same architecture as A001, for **Japanese audio**: it inserts, after each sentence, the spoken
**kana reading** (Japanese voice) and **Simplified Chinese meaning** (Chinese voice) of difficult words.

Run: `bash insertSpeech.sh` (edit `InsertSpeech/config.ini` first: audio/output paths, CPU/GPU).
Dependencies are shared with A001 via `../DependenceLib`; first run installs the extra Japanese packages.

Pipeline: faster-whisper (`language=ja`) or an `.srt/.vtt/.txt` subtitle -> difficulty check ->
Ollama `qwen2.5:7b` Chinese meaning -> Markdown note -> edge-tts (ja + zh) -> ffmpeg splice -> `*_Vocab.opus|mp3`.

## Difficulty evaluation (`InsertSpeech/jp_difficulty.py`)
1. **SudachiPy** tokenizes (mode B) and gives dictionary form, reading and part of speech.
   Only content words (noun, verb, adjective, adverb...) are considered; proper nouns (固有名詞), numerals and
   `filter.txt` / `SkipWords` entries are skipped.
2. **JLPT lists** (`InsertSpeech/data/n1..n5.csv`, from elzup/jlpt-word-list): a word is difficult when its level is in
   `DifficultLevels` (default `N3,N2,N1`; the easiest list wins when a word is in several).
3. **Unlisted words**: kanji words of length >= `UnknownMinLength` with `wordfreq` (ja) frequency below
   `UnknownFrequencyThreshold`. Hiragana-only unlisted words are ignored; katakana only if `IncludeKatakanaUnknown=1`.

Note format: `**Translation:** Vocabulary: 懸念【けねん】: 担忧; ...`
Speech toggles (`[TtsConfig]`): `SpeakReading`, `SpeakMeaning`, voices, rates, gaps.
