"""Проба на говорот на овој компјутер: глас (VEZILKA API / espeak-ng) → снимка → препознавање (VEZILKA Whisper).

    ~/.local/share/klikni-nauchi/venv/bin/python backend/workers/test_speech.py [снимка.webm]

Без аргумент: прво го чита на глас тест-реченица (го прави wav-от), па истиот wav го препознава.
Со аргумент: ја препознава дадената снимка. Логовите се во data/speech-asr.log и data/speech-tts.log.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, speech  # noqa: E402

SENTENCE = "Условната веројатност $P(A|B)$ е еднаква на $\\frac{P(AB)}{P(B)}$, ако $P(B) > 0$."


def main():
    py, torch_ok = speech.find_python()
    print("python за моделите:", py, "| torch+transformers:", torch_ok)
    if not py:
        sys.exit("Нема python со torch/transformers. Постави ASR_PYTHON во .env.")
    if len(sys.argv) > 1:
        wav = Path(sys.argv[1])
    else:
        print("\n1) ГЛАС — текстот што се чита:\n  ", speech.speech_text(SENTENCE))
        t0 = time.time()
        audio, ctype, engine = speech.synth(SENTENCE)
        if audio is None:
            sys.exit("   Нема глас на серверот (апликацијата ќе го користи гласот на прелистувачот).\n"
                     "   За глас без интернет: sudo apt install espeak-ng\n"
                     "   За да се тестира препознавањето, сними се: ffmpeg -f pulse -i default -t 6 -y /tmp/glas.wav\n"
                     "   па: ... test_speech.py /tmp/glas.wav")
        wav = config.DATA_DIR / "tmp" / "test-glas.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        wav.write_bytes(audio)
        print(f"   {engine}: {len(audio) // 1024} KB за {time.time() - t0:.1f} с → {wav}  (пушти ја да чуеш)")
    print("\n2) ПРЕПОЗНАВАЊЕ (првиот пат се вчитува моделот, ~20–60 с)…")
    for i in (1, 2):
        t0 = time.time()
        raw, engine, err = speech._transcribe(wav)
        if err:
            sys.exit(f"   ГРЕШКА: {err}\n   (види {config.DATA_DIR}/speech-asr.log)")
        text = speech.clean_transcript(raw)
        print(f"   [{i}] {engine} за {time.time() - t0:.1f} с:\n       „{raw}“" + ("" if text == raw else "   ← филтрирано како шум/халуцинација"))
    import re
    if not text:
        print("\nПразно: снимката е тишина или моделот не слушнал ништо.")
    elif len(re.findall(r"[а-шѓѕјљњќџ0-9]", text.lower())) < max(2, len(text.replace(" ", "")) // 2):
        print("\n⚠ Текстот не е на македонски — нешто не е во ред (види data/speech-asr.log или пушти diag_asr.py).")
    else:
        print("\nСЕ РАБОТИ ✓")
    speech.ASR.stop()
    speech.TTS.stop()


if __name__ == "__main__":
    main()
