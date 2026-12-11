# Кликни Научи

Веб-апликација за учење: лекции со извор „книга, стр. N“, интерактивни модули, писмено и **усно** тестирање, повторување и анализа според грешките. Проект за АЈ ХАК – VEZILKA Hackathon 2026.

Изгледот и часовникот се од PdfCraft Study (`backend/web/companion.html`), а новото (Теми, Пребарај, Профил, Анализа, усно испрашување, нов предмет) е додадено во истиот стил.

## Брз почеток

```bash
bash backend/run.sh          # → http://localhost:8000
```

Првиот пат:

```bash
python3 -m venv ~/.local/share/klikni-nauchi/venv          # на лаптопот, не на SSD-то (exFAT)
~/.local/share/klikni-nauchi/venv/bin/pip install -r backend/requirements.txt
python3 scripts/import_study.py                            # data/app.db од .study папките (само читање)
claude auth login                                          # за Claude (лекции, колоквиуми, ривју, разговор)
```

> ⚠ `import_study.py` ја прави базата **одново**: сè што е направено во апликацијата (нови лекции, колоквиуми, ривјуа, нови предмети, време) се губи. Новите колони и табели серверот сам ги додава при стартување, па за надградба увозот **не** треба.

## Што прави

| Дел | Каде | Модел |
|---|---|---|
| Лекции од литературата (со модули, видео исечоци од предавањата, „што паѓа на испит“) | Продолжи со учење, Лекции, Содржина | Claude |
| Колоквиуми како минатите (парцијални, завршен; кај училиште тромесечија, полугодија, годишен) | Колоквиум | Claude или VEZILKA |
| Клуч со решенија и ривју на рачно решени задачи (слики) | Колоквиум | Claude |
| **Усно испрашување**: прашањата се читаат на глас, одговорите се снимаат и препознаваат, па ривју | Колоквиум → „🎙 Усно испрашување“ | VEZILKA Whisper + Claude/VEZILKA |
| Повторување (SRS) на слабите места од ривјуата | Повторување | — |
| **Анализа**: што да се повтори прво и зошто, грешки, каде се губи време, план до недела, резултати | Анализа | без модел (+ „Совет од моделот“) |
| Термини за учење и потсетник 5 мин пред почеток | Профил, Распоред | — |
| Нов предмет: повлечи PDF-ови, Claude прави содржина | Теми → „+ Додај предмет“ | Claude |
| Кориснички сметки: секој со свои предмети и напредок. Првата регистрација ги добива увезените предмети | „Најави се“ горе десно | — |

Изборот на модел (Claude или VEZILKA) е во Профил. Claude работи преку `claude -p` на овој компјутер (претплата), во работна папка `~/.local/share/klikni-nauchi/work/<предмет>`; оригиналните папки со материјали се само за читање.

## Поставки (`.env` во коренот, не оди во git)

```bash
# VEZILKA (OpenAI-компатибилно API), за поевтината варијанта
VEZILKA_BASE_URL=https://…/v1
VEZILKA_API_KEY=…
VEZILKA_MODEL=…
VEZILKA_ASR_URL=https://…/v1/audio/transcriptions   # говор → текст преку API (по избор)
VEZILKA_TTS_URL=https://…/v1/audio/speech           # текст → говор преку API (по избор)

LOGIN_FIRST=1                   # апликацијата почнува со најава (празно = најава се бара кога ќе се користи нешто)

# Локален говор (по избор)
ASR_PYTHON=/патека/до/python    # python со torch+transformers+peft; празно = сам бара (venv, ~/anaconda3)
ASR_DEVICE=auto                 # auto | gpu16 | gpu32 | cpu   (auto: GPU fp16; ако даде NaN, сам оди на fp32/CPU)
ASR_MODEL=                      # празно = VEZILKA Whisper (LoRA), whisper = без LoRA, faster-whisper
TTS_MODEL=                      # HF VITS модел за македонски, ако се најде; инаку espeak-ng → гласот на прелистувачот
```

## Усно испрашување — говор на овој компјутер

```bash
~/.local/share/klikni-nauchi/venv/bin/pip install -r backend/requirements-speech.txt
~/.local/share/klikni-nauchi/venv/bin/python -c "from huggingface_hub import snapshot_download as d; d('openai/whisper-large-v3-turbo'); d('vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora')"
sudo apt install espeak-ng      # глас за читање на прашањата без интернет
~/.local/share/klikni-nauchi/venv/bin/python backend/workers/test_speech.py           # проба: глас → препознавање
~/.local/share/klikni-nauchi/venv/bin/python backend/workers/test_speech.py снимка.wav
```

Моделите работат во посебен процес (`backend/workers/speech_worker.py`), се вчитуваат кога почнува усно испрашување и се гасат по 45 мин без користење. Логови: `data/speech-asr.log`, `data/speech-tts.log`. Дијагноза: `backend/workers/diag_asr*.py`.

VEZILKA Whisper: [vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora](https://huggingface.co/vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora) (CC BY-NC 4.0), врз `openai/whisper-large-v3-turbo`.

## Структура

```
db/schema.sql               шема на базата
scripts/import_study.py     увоз од PdfCraft Study (.study → data/app.db)
backend/app/main.py         FastAPI: патеките на апликацијата + REST (docs/API.md)
backend/app/auth.py         сметки, лозинки и сесии (проба: python3 backend/test_auth.py)
backend/app/study.py        состојба и команди (порт на study_ui.rs), колоквиуми, нов предмет, термини
backend/app/generate.py     задачи за моделите: лекција, содржина, колоквиум, клуч, ривју, разговор
backend/app/providers.py    Claude Code (claude -p) и VEZILKA API, задачи во позадина
backend/app/coding.py       задачи со код: компајлирање и тестови преку godbolt.org, резерва wandbox.org (проба: python3 backend/test_coding.py)
backend/app/store.py        „Пребарај“: објавување своја лекција или цел предмет и земање туѓи (проба: python3 backend/test_store.py)
backend/app/speech.py       глас и препознавање (VEZILKA API, локален worker, espeak-ng)
backend/app/analysis.py     анализа на слабостите и мерење време по чекор (со согласност)
backend/workers/            процес за говорните модели + проби
backend/web/                companion.html (апликацијата) и print.html
data/                       базата, прикачените решенија и снимки, нови предмети (не оди во git)
```

Забелешка: SSD-то е exFAT, па `venv` стои на лаптопот (`~/.local/share/klikni-nauchi/`), а скриптите се пуштаат со `bash …`/`python …`.
