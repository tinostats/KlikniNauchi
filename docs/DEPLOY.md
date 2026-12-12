# Јавно демо на RepoRun

Еден контејнер: FastAPI ги служи и API-то и фронтендот (`backend/web/companion.html`). Моделите се од VEZILKA LiteLLM.

| | |
|---|---|
| Ресурси | 1,5 CPU, 1,5 GB RAM (во работа ~200–300 MB), без GPU |
| Диск | слика ~0,5 GB + база ~7 MB + PDF-ови + снимки (~1,2 GB за Веројатност) во `./.stack-data` |
| Податоци | `./.stack-data` → `/app/data` (единствената папка што останува меѓу deploy-и) |

## 1. Seed-база и материјали (на лаптопот, еднаш)

```bash
python3 scripts/make_seed.py          # seed/app.db  +  ~/klikni-seed/materijali.tar  +  ~/klikni-seed/snimki.tar
git add seed/app.db && git commit -m "Демо-база"
```

`seed/app.db` е исчистена копија од `data/app.db`: само демо-курсевите (листата `SUBJECTS` во скриптата), без корисници, лозинки, напредок, аналитика и разговори. Курсевите се објавени во Библиотеката. Книгите со авторски права (`PRIVATE`) не се споделуваат: лекциите ги цитираат, но фајлот не е на серверот. Tar-овите **не** одат во git.

## 2. RepoRun (https://reporun.finki.net.mk, тимот team76)

1. Стек → **Deploy key** → GitHub репото → Settings → Deploy keys → Add (read-only).
2. Repository: `git@github.com:tinostats/KlikniNauchi.git`, branch: гранката што се пушта (`main` по спојувањето) → **Test access**.
3. **Environment** (вредностите не одат во git):
   - `VEZILKA_API_KEY` = LiteLLM клучот од тимскиот Discord канал
   - `VEZILKA_MODEL` = `qwen4-14`
   - `ADMIN_KEY` = долга случајна лозинка (за `/admin`), на пр. од `python3 -c "import secrets;print(secrets.token_urlsafe(24))"`
4. **Validate** → **Deploy**. Адреса: `https://team76--ajhak.reporun.finki.net.mk`.

## 3. Материјалите на серверот

`https://team76--ajhak.reporun.finki.net.mk/admin` → ADMIN_KEY → прво `materijali.tar`, па `snimki.tar`. Се праќа во делови од 32 MB и сам продолжува по прекин на врската. Ова треба **пред** првите гости: гостин направен пред качувањето ги нема фајловите.

## 4. Проверка

- Инкогнито прозорец → `/` → за неколку секунди се отвора пробна сметка со сите демо-курсеви (без регистрација).
- `/javno` → курсевите и лекциите како обичен HTML (за оценувачи без JavaScript).
- `/api/health` → `vezilka_configured: true`.
- Од телефон на мобилен интернет, кога RepoRun ќе се отвори за сите (после 22:00).

## Пробна сметка

Посетител без сметка добива сметка „Гостин“ (`gost-…`) со копија од демо-курсевите, исто како „Земи“ од Библиотеката (фајловите се тврди врски, не зафаќаат нов простор). Напредокот се чува во колаче 30 дена. „Регистрирај се“ ја претвора истата сметка во вистинска, со напредокот. Најмногу 30 нови пробни сметки на час од една IP адреса.

## Нова seed-база подоцна

`make_seed.py` → commit → во Environment `RESEED=1` → Redeploy: базата на серверот се заменува со новата (пробните сметки се губат). Потоа `RESEED` назад на `0`.
