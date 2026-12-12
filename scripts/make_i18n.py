"""Ги прави web/i18n.json — преводите на натписите на апликацијата (Профил → 🌐 јазик).
Клучот е македонскиот натпис точно како што се гледа; редови: mk | en | sq | sr | bs | tr. Празно = останува македонски.
Влашки (rup) и ромски (rom) се нацрт, само главните натписи. Пушти: python3 scripts/make_i18n.py"""
import json
from pathlib import Path

ROWS = r"""
Продолжи со учење|Continue studying|Vazhdo mësimin|Настави учење|Nastavi učenje|Çalışmaya devam et
Лекции|Lessons|Mësimet|Лекције|Lekcije|Dersler
Содржина|Contents|Përmbajtja|Садржај|Sadržaj|İçindekiler
Литература|Materials|Literatura|Литература|Literatura|Kaynaklar
Претходни Прашања|Past questions|Pyetje të mëparshme|Претходна питања|Prethodna pitanja|Geçmiş sorular
Предавања|Lectures|Ligjëratat|Предавања|Predavanja|Video dersler
Повторување|Review|Përsëritje|Понављање|Ponavljanje|Tekrar
Колоквиум|Midterm|Kolokium|Колоквијум|Kolokvij|Ara sınav
Колоквиуми|Midterms|Kolokiume|Колоквијуми|Kolokviji|Ara sınavlar
Тест|Test|Test|Тест|Test|Test
Тестови|Tests|Teste|Тестови|Testovi|Testler
Анализа|Analysis|Analiza|Анализа|Analiza|Analiz
Распоред|Schedule|Orari|Распоред|Raspored|Takvim
Прашај ВИ|Ask AI|Pyet IA-në|Питај ВИ|Pitaj AI|Yapay zekâya sor
Игри|Games|Lojëra|Игре|Igre|Oyunlar
Мои курсеви|My courses|Kurset e mia|Моји курсеви|Moji kursevi|Kurslarım
Библиотека|Library|Biblioteka|Библиотека|Biblioteka|Kütüphane
← Библиотека|← Library|← Biblioteka|← Библиотека|← Biblioteka|← Kütüphane
Кон „Мои курсеви“ →|To “My courses” →|Te “Kurset e mia” →|Ка „Моји курсеви“ →|Ka „Moji kursevi“ →|“Kurslarım”a git →
Профил|Profile|Profili|Профил|Profil|Profil
Поставки|Settings|Cilësimet|Подешавања|Postavke|Ayarlar
Учам|Study|Mësoj|Учим|Učim|Çalışma
Задачи|Practice|Ushtrime|Задаци|Zadaci|Alıştırma
Пауза|Pause|Pauzë|Пауза|Pauza|Mola
Изглед|Appearance|Pamja|Изглед|Izgled|Görünüm
◐ Систем|◐ System|◐ Sistemi|◐ Систем|◐ Sistem|◐ Sistem
☾ Темна|☾ Dark|☾ E errët|☾ Тамна|☾ Tamna|☾ Koyu
☀ Светла|☀ Light|☀ E çelët|☀ Светла|☀ Svijetla|☀ Açık
Нема активна лекција|No active lesson|Nuk ka mësim aktiv|Нема активне лекције|Nema aktivne lekcije|Aktif ders yok
Нема активна лекција.|No active lesson.|Nuk ka mësim aktiv.|Нема активне лекције.|Nema aktivne lekcije.|Aktif ders yok.
✨ Направи лекција|✨ Make a lesson|✨ Krijo një mësim|✨ Направи лекцију|✨ Napravi lekciju|✨ Ders oluştur
Избери дел од содржината|Pick a part of the contents|Zgjidh një pjesë të përmbajtjes|Изабери део садржаја|Izaberi dio sadržaja|İçindekilerden bir bölüm seç
Следно →|Next →|Tjetri →|Следеће →|Sljedeće →|İleri →
← Назад|← Back|← Prapa|← Назад|← Nazad|← Geri
Заврши ✔|Finish ✔|Përfundo ✔|Заврши ✔|Završi ✔|Bitir ✔
Совладано|Mastered|E zotëruar|Савладано|Savladano|Öğrendim
совладано|mastered|e zotëruar|савладано|savladano|öğrenildi
✓ совладано|✓ mastered|✓ e zotëruar|✓ савладано|✓ savladano|✓ öğrenildi
Колку го знаеш?|How well do you know it?|Sa mirë e di?|Колико добро знаш?|Koliko dobro znaš?|Ne kadar biliyorsun?
Не знаев — повторно утре|Didn't know — again tomorrow|Nuk e dija — përsëri nesër|Нисам знао — поново сутра|Nisam znao — ponovo sutra|Bilmiyordum — yarın tekrar
Делумно|Partly|Pjesërisht|Делимично|Djelimično|Kısmen
Знаев|Knew it|E dija|Знао сам|Znao sam|Biliyordum
Не е јасно или е прелесно?|Unclear, or too easy?|E paqartë apo shumë e lehtë?|Није јасно или је прелако?|Nije jasno ili je prelahko?|Anlaşılmadı mı, çok mu kolay?
🙂 Објасни поедноставно|🙂 Explain more simply|🙂 Shpjego më thjesht|🙂 Објасни једноставније|🙂 Objasni jednostavnije|🙂 Daha basit anlat
🎓 Кажи постручно|🎓 Say it more technically|🎓 Thuaje më profesionalisht|🎓 Реци стручније|🎓 Reci stručnije|🎓 Daha teknik anlat
Секогаш вака:|Always like this:|Gjithmonë kështu:|Увек овако:|Uvijek ovako:|Hep böyle:
🙂 Поедноставно|🙂 Simpler|🙂 Më thjesht|🙂 Једноставније|🙂 Jednostavnije|🙂 Daha basit
Нормално|Normal|Normale|Нормално|Normalno|Normal
За возраста|For the age|Për moshën|За узраст|Za uzrast|Yaşa uygun
🎓 Постручно|🎓 More technical|🎓 Më profesionale|🎓 Стручније|🎓 Stručnije|🎓 Daha teknik
Накратко|In short|Shkurt|Укратко|Ukratko|Kısaca
Поврзано|Related|Të lidhura|Повезано|Povezano|İlgili
🎬 Од предавањата|🎬 From the lectures|🎬 Nga ligjëratat|🎬 Са предавања|🎬 Sa predavanja|🎬 Derslerden
Цело предавање ↗|Whole lecture ↗|Ligjërata e plotë ↗|Цело предавање ↗|Cijelo predavanje ↗|Tüm ders ↗
Прочитај го чекорот на глас|Read the step aloud|Lexoje hapin me zë|Прочитај корак наглас|Pročitaj korak naglas|Adımı sesli oku
Запри го читањето|Stop reading|Ndalo leximin|Заустави читање|Zaustavi čitanje|Okumayı durdur
Час од овој чекор|Class from this step|Ora nga ky hap|Час од овог корака|Čas od ovog koraka|Bu adımdan ders
▶ Час: лекцијата како видео, од овој чекор|▶ Class: the lesson as a video, from this step|▶ Ora: mësimi si video, nga ky hap|▶ Час: лекција као видео, од овог корака|▶ Čas: lekcija kao video, od ovog koraka|▶ Ders: bu adımdan itibaren video gibi
Режимот за учење е исклучен — вклучи го за да тече тајмерот за учење.|Study mode is off — turn it on so the study timer runs.|Mënyra e mësimit është e fikur — ndize që të ecë kohëmatësi.|Режим за учење је искључен — укључи га да тајмер ради.|Režim za učenje je isključen — uključi ga da tajmer radi.|Çalışma modu kapalı — çalışma sayacı için aç.
▶ Вклучи|▶ Turn on|▶ Ndize|▶ Укључи|▶ Uključi|▶ Aç
■ Исклучи режим за учење|■ Turn off study mode|■ Fik mënyrën e mësimit|■ Искључи режим за учење|■ Isključi režim za učenje|■ Çalışma modunu kapat
▶ Режим за учење|▶ Study mode|▶ Mënyra e mësimit|▶ Режим за учење|▶ Režim za učenje|▶ Çalışma modu
Нов разговор|New chat|Bisedë e re|Нови разговор|Novi razgovor|Yeni sohbet
Прати ↵|Send ↵|Dërgo ↵|Пошаљи ↵|Pošalji ↵|Gönder ↵
Прашај нешто за материјалот… (Enter праќа, Shift+Enter нов ред)|Ask something about the material… (Enter sends, Shift+Enter new line)|Pyet diçka për materialin… (Enter dërgon, Shift+Enter rresht i ri)|Питај нешто о материјалу… (Enter шаље, Shift+Enter нови ред)|Pitaj nešto o materijalu… (Enter šalje, Shift+Enter novi red)|Materyal hakkında bir şey sor… (Enter gönderir, Shift+Enter yeni satır)
Резиме на страницата|Summary of the page|Përmbledhje e faqes|Резиме странице|Sažetak stranice|Sayfanın özeti
Објасни го чекорот подетално|Explain the step in more detail|Shpjegoje hapin më hollësisht|Објасни корак детаљније|Objasni korak detaljnije|Adımı daha ayrıntılı açıkla
Испрашај ме|Quiz me|Më pyet|Испитај ме|Ispitaj me|Beni sına
Дефиниција|Definition|Përkufizim|Дефиниција|Definicija|Tanım
Теорема|Theorem|Teoremë|Теорема|Teorema|Teorem
Доказ|Proof|Vërtetim|Доказ|Dokaz|İspat
Пример|Example|Shembull|Пример|Primjer|Örnek
Задача|Exercise|Detyrë|Задатак|Zadatak|Alıştırma
Белешка|Note|Shënim|Белешка|Bilješka|Not
Важно|Important|E rëndësishme|Важно|Važno|Önemli
Поим|Concept|Koncept|Појам|Pojam|Kavram
Правило|Rule|Rregull|Правило|Pravilo|Kural
Вежба|Exercise|Ushtrim|Вежба|Vježba|Alıştırma
🎯 Паѓа на испити и колоквиуми|🎯 Comes up on exams and midterms|🎯 Bie në provime dhe kolokiume|🎯 Пада на испитима и колоквијумима|🎯 Pada na ispitima i kolokvijima|🎯 Sınavlarda çıkıyor
🎯 Паѓа на тестови и контролни|🎯 Comes up on tests and quizzes|🎯 Bie në teste dhe kontrolle|🎯 Пада на тестовима и контролним|🎯 Pada na testovima i kontrolnim|🎯 Testlerde çıkıyor
🎯 Што паѓа на испити и колоквиуми|🎯 What comes up on exams and midterms|🎯 Çfarë bie në provime dhe kolokiume|🎯 Шта пада на испитима и колоквијумима|🎯 Šta pada na ispitima i kolokvijima|🎯 Sınavlarda ne çıkıyor
🎯 Што паѓа на тестови и контролни|🎯 What comes up on tests and quizzes|🎯 Çfarë bie në teste dhe kontrolle|🎯 Шта пада на тестовима и контролним|🎯 Šta pada na testovima i kontrolnim|🎯 Testlerde ne çıkıyor
Остави настрана|Set aside|Lëre mënjanë|Остави по страни|Ostavi po strani|Kenara koy
Во архива, за подоцна|To the archive, for later|Në arkiv, për më vonë|У архиву, за касније|U arhivu, za kasnije|Arşive, sonrası için
Следна скрипта|Next script|Pjesa tjetër|Следећа скрипта|Sljedeća skripta|Sonraki bölüm
Лекциите се за|Lessons are for|Mësimet janë për|Лекције су за|Lekcije su za|Dersler kimin için
Јазик|Style|Stili|Стил|Stil|Üslup
Ниво и одделение на овој предмет|Level and grade of this subject|Niveli dhe klasa e kësaj lënde|Ниво и разред овог предмета|Nivo i razred ovog predmeta|Bu dersin seviyesi ve sınıfı
Важи за новите лекции, тестови и одговори во разговорот, само за овој предмет|Applies to new lessons, tests and chat answers, only for this subject|Vlen për mësimet, testet dhe përgjigjet e reja, vetëm për këtë lëndë|Важи за нове лекције, тестове и одговоре у разговору, само за овај предмет|Važi za nove lekcije, testove i odgovore u razgovoru, samo za ovaj predmet|Yeni dersler, testler ve sohbet yanıtları için, sadece bu derste
Факултет|University|Fakultet|Факултет|Fakultet|Üniversite
Основно|Primary school|Fillore|Основна школа|Osnovna škola|İlkokul
Средно|Secondary school|E mesme|Средња школа|Srednja škola|Lise
Основно · одделение?|Primary · grade?|Fillore · klasa?|Основна · разред?|Osnovna · razred?|İlkokul · sınıf?
Средно · година?|Secondary · year?|E mesme · viti?|Средња · година?|Srednja · godina?|Lise · yıl?
ФАКУЛТЕТ|UNIVERSITY|FAKULTET|ФАКУЛТЕТ|FAKULTET|ÜNİVERSİTE
ФАКУЛТЕТ ·|UNIVERSITY ·|FAKULTET ·|ФАКУЛТЕТ ·|FAKULTET ·|ÜNİVERSİTE ·
ОСНОВНО|PRIMARY|FILLORE|ОСНОВНА|OSNOVNA|İLKOKUL
ОСНОВНО ·|PRIMARY ·|FILLORE ·|ОСНОВНА ·|OSNOVNA ·|İLKOKUL ·
СРЕДНО|SECONDARY|E MESME|СРЕДЊА|SREDNJA|LİSE
СРЕДНО ·|SECONDARY ·|E MESME ·|СРЕДЊА ·|SREDNJA ·|LİSE ·
Архива|Archive|Arkivi|Архива|Arhiva|Arşiv
Отвори|Open|Hap|Отвори|Otvori|Aç
Избриши од дискот|Delete from disk|Fshije nga disku|Обриши са диска|Obriši sa diska|Diskten sil
оставена настрана|set aside|lënë mënjanë|остављена по страни|ostavljena po strani|kenara konuldu
✦ модул|✦ module|✦ modul|✦ модул|✦ modul|✦ modül
✦ Интерактивен модул|✦ Interactive module|✦ Modul interaktiv|✦ Интерактивни модул|✦ Interaktivni modul|✦ Etkileşimli modül
Цел екран ↗|Full screen ↗|Ekran i plotë ↗|Цео екран ↗|Cijeli ekran ↗|Tam ekran ↗
▶ Час|▶ Class|▶ Ora|▶ Час|▶ Čas|▶ Ders
Целата лекција како видео: гласот ги чита чекорите, меѓу нив исечоците од предавањата|The whole lesson as a video: the voice reads the steps, with lecture clips in between|I gjithë mësimi si video: zëri lexon hapat, me klipe nga ligjëratat ndërmjet|Цела лекција као видео: глас чита кораке, између њих исечци са предавања|Cijela lekcija kao video: glas čita korake, između njih isječci sa predavanja|Tüm ders video gibi: ses adımları okur, aralarında ders kesitleri
Затвори го часот|Close the class|Mbyll orën|Затвори час|Zatvori čas|Dersi kapat
Излез (Esc)|Exit (Esc)|Dalje (Esc)|Излаз (Esc)|Izlaz (Esc)|Çıkış (Esc)
Пауза (Space)|Pause (Space)|Pauzë (Space)|Пауза (Space)|Pauza (Space)|Duraklat (Space)
Пушти (Space)|Play (Space)|Luaj (Space)|Пусти (Space)|Pusti (Space)|Oynat (Space)
Паузирај|Pause|Pauzë|Паузирај|Pauziraj|Duraklat
Пушти|Play|Luaj|Пусти|Pusti|Oynat
Претходен чекор (PgUp)|Previous step (PgUp)|Hapi i mëparshëm (PgUp)|Претходни корак (PgUp)|Prethodni korak (PgUp)|Önceki adım (PgUp)
Претходен чекор|Previous step|Hapi i mëparshëm|Претходни корак|Prethodni korak|Önceki adım
Следен чекор (PgDn)|Next step (PgDn)|Hapi tjetër (PgDn)|Следећи корак (PgDn)|Sljedeći korak (PgDn)|Sonraki adım (PgDn)
Следен чекор|Next step|Hapi tjetër|Следећи корак|Sljedeći korak|Sonraki adım
Премотување на часот|Seek through the class|Lëviz nëpër orë|Премотавање часа|Premotavanje časa|Derste ileri/geri sar
пауза ·|pause ·|pauzë ·|пауза ·|pauza ·|duraklat ·
10 секунди ·|10 seconds ·|10 sekonda ·|10 секунди ·|10 sekundi ·|10 saniye ·
чекори ·|steps ·|hapat ·|кораци ·|koraci ·|adımlar ·
излез · 🟧 исечок од предавање|exit · 🟧 lecture clip|dalje · 🟧 klip nga ligjërata|излаз · 🟧 исечак са предавања|izlaz · 🟧 isječak sa predavanja|çıkış · 🟧 ders kesiti
Крај на часот|End of class|Fundi i orës|Крај часа|Kraj časa|Ders bitti
🗣 Усно испрашување од лекцијата|🗣 Oral quiz on the lesson|🗣 Pyetje me gojë nga mësimi|🗣 Усмено испитивање из лекције|🗣 Usmeno ispitivanje iz lekcije|🗣 Dersten sözlü sınav
↻ Од почеток|↻ From the start|↻ Nga fillimi|↻ Од почетка|↻ Od početka|↻ Baştan
Затвори|Close|Mbyll|Затвори|Zatvori|Kapat
Снимката не може да се пушти — часот продолжува.|The recording can't play — the class goes on.|Regjistrimi nuk luhet — ora vazhdon.|Снимак не може да се пусти — час се наставља.|Snimak se ne može pustiti — čas se nastavlja.|Kayıt oynatılamıyor — ders devam ediyor.
Оваа лекција уште нема чекори.|This lesson has no steps yet.|Ky mësim ende nuk ka hapa.|Ова лекција још нема корака.|Ova lekcija još nema koraka.|Bu dersin henüz adımı yok.
Повторување на наученото преку игра — од поимите на овој предмет.|Review what you learned through play — with the terms of this subject.|Përsërit atë që mësove duke luajtur — me termat e kësaj lënde.|Понављање наученог кроз игру — од појмова овог предмета.|Ponavljanje naučenog kroz igru — od pojmova ovog predmeta.|Öğrendiklerini oyunla tekrar et — bu dersin kavramlarıyla.
🟩 Wordle|🟩 Wordle|🟩 Wordle|🟩 Wordle|🟩 Wordle|🟩 Wordle
Погоди поим од курсот во 6 обиди. Зелено — точно место, жолто — ја има буквата.|Guess a term from the course in 6 tries. Green — right place, yellow — the letter is in the word.|Gjej një term nga kursi me 6 përpjekje. Jeshile — vendi i saktë, e verdhë — shkronja është në fjalë.|Погоди појам из курса у 6 покушаја. Зелено — тачно место, жуто — слово постоји.|Pogodi pojam iz kursa u 6 pokušaja. Zeleno — tačno mjesto, žuto — slovo postoji.|Dersten bir kavramı 6 denemede bil. Yeşil — doğru yer, sarı — harf kelimede var.
Играј|Play|Luaj|Играј|Igraj|Oyna
🎯 Без поени|🎯 Pointless|🎯 Pa pikë|🎯 Без поена|🎯 Bez bodova|🎯 Puansız
Кажи поим поврзан со темата што|Name a term related to the topic that|Thuaj një term të lidhur me temën që|Реци појам повезан са темом који је|Reci pojam povezan s temom koji je|Konuyla ilgili öyle bir kavram söyle ki
најретко|least often|më rrallë|најређе|najrjeđe|en az
паѓал на испитите и се спомнува во материјалите. Хардкор — за тие што учат за да знаат, не само за да положат.|came up on exams and appears in the materials. Hardcore — for those who learn to know, not just to pass.|ka rënë në provime dhe përmendet në materiale. Hardcore — për ata që mësojnë për të ditur, jo vetëm për të kaluar.|падао на испитима и спомиње се у материјалима. Хардкор — за оне који уче да знају, не само да положе.|padao na ispitima i spominje se u materijalima. Hardcore — za one koji uče da znaju, ne samo da polože.|sınavlarda çıkmış ve materyallerde geçmiş olsun. Zor mod — geçmek için değil, bilmek için öğrenenlere.
← Игри|← Games|← Lojëra|← Игре|← Igre|← Oyunlar
🟩 Wordle — поим од курсот|🟩 Wordle — a term from the course|🟩 Wordle — një term nga kursi|🟩 Wordle — појам из курса|🟩 Wordle — pojam iz kursa|🟩 Wordle — dersten bir kavram
Нов збор|New word|Fjalë e re|Нова реч|Nova riječ|Yeni kelime
Провери|Check|Kontrollo|Провери|Provjeri|Kontrol et
Избриши|Delete|Fshij|Обриши|Obriši|Sil
празно|empty|bosh|празно|prazno|boş
Навестување по третиот обид. Пиши со тастатура (и латиница: q=љ, w=њ, y=ѕ, x=џ…) или со копчињата долу.|Hint after the third try. Type on the keyboard (Latin works too: q=љ, w=њ, y=ѕ, x=џ…) or use the buttons below.|Ndihmë pas përpjekjes së tretë. Shkruaj me tastierë (edhe latinisht: q=љ, w=њ, y=ѕ, x=џ…) ose me butonat poshtë.|Наговештај после трећег покушаја. Куцај на тастатури (и латиница: q=љ, w=њ, y=ѕ, x=џ…) или дугмадима доле.|Nagovještaj nakon trećeg pokušaja. Kucaj na tastaturi (i latinica: q=љ, w=њ, y=ѕ, x=џ…) ili dugmadima dolje.|Üçüncü denemeden sonra ipucu. Klavyeyle yaz (Latin de olur: q=љ, w=њ, y=ѕ, x=џ…) veya aşağıdaki düğmeleri kullan.
Уште еден|One more|Edhe një|Још један|Još jedan|Bir tane daha
Браво! 🎉|Well done! 🎉|Bravo! 🎉|Браво! 🎉|Bravo! 🎉|Bravo! 🎉
Учи →|Learn →|Mëso →|Учи →|Uči →|Öğren →
Кажи точен поим поврзан со темата. Колку|Name a correct term related to the topic. The|Thuaj një term të saktë të lidhur me temën. Sa më|Реци тачан појам повезан са темом. Што је|Reci tačan pojam povezan s temom. Što je|Konuyla ilgili doğru bir kavram söyle. Sınavlarda ne kadar
поретко|less often|rrallë|ређе|rjeđe|az
паѓал на испитите и се спомнува во материјалите, толку помалку поени. Целта е|it came up on exams and appears in the materials, the fewer points. The goal is|ka rënë në provime dhe përmendet në materiale, aq më pak pikë. Qëllimi është|падао на испитима и спомиње се у материјалима, то мање поена. Циљ је|padao na ispitima i spominje se u materijalima, to manje bodova. Cilj je|çıkmış ve materyallerde geçmişse o kadar az puan. Hedef
. Погрешен одговор = 100.|. Wrong answer = 100.|. Përgjigje e gabuar = 100.|. Погрешан одговор = 100.|. Pogrešan odgovor = 100.|. Yanlış cevap = 100.
Тема:|Topic:|Tema:|Тема:|Tema:|Konu:
Твојот одговор…|Your answer…|Përgjigjja jote…|Твој одговор…|Tvoj odgovor…|Cevabın…
Одговори|Answer|Përgjigju|Одговори|Odgovori|Cevapla
Следна тема →|Next topic →|Tema tjetër →|Следећа тема →|Sljedeća tema →|Sonraki konu →
Крај|End|Fund|Крај|Kraj|Son
Нова игра|New game|Lojë e re|Нова игра|Nova igra|Yeni oyun
Помалку е подобро. 0 = одговор што речиси никогаш не паѓал на испит, а е точен — тоа значи дека го знаеш материјалот, не само тоа што паѓа.|Lower is better. 0 = a correct answer that almost never came up on an exam — it means you know the material, not just what gets asked.|Më pak është më mirë. 0 = përgjigje e saktë që pothuajse kurrë s'ka rënë në provim — do të thotë që e njeh materialin, jo vetëm atë që pyetet.|Мање је боље. 0 = тачан одговор који скоро никад није падао на испиту — значи да знаш градиво, не само оно што се пита.|Manje je bolje. 0 = tačan odgovor koji skoro nikad nije padao na ispitu — znači da znaš gradivo, ne samo ono što se pita.|Düşük puan daha iyi. 0 = sınavda neredeyse hiç çıkmamış doğru cevap — sadece sorulanı değil, konuyu bildiğin anlamına gelir.
Ги броам појавувањата во тестовите и литературата (првиот пат трае подолго)…|Counting appearances in the tests and materials (the first time takes longer)…|Po numëroj shfaqjet në teste dhe literaturë (herën e parë zgjat më shumë)…|Бројим појављивања у тестовима и литератури (први пут траје дуже)…|Brojim pojavljivanja u testovima i literaturi (prvi put traje duže)…|Testlerde ve kaynaklarda geçişleri sayıyorum (ilk sefer daha uzun sürer)…
Ги собирам поимите…|Collecting the terms…|Po mbledh termat…|Скупљам појмове…|Skupljam pojmove…|Kavramları topluyorum…
Ниво на образование|Education level|Niveli arsimor|Ниво образовања|Nivo obrazovanja|Eğitim seviyesi
Модел|Model|Modeli|Модел|Model|Model
Македонски модели на VEZILKA: текст, говор, препознавање текст од слики. Бесплатно.|Macedonian VEZILKA models: text, speech, text recognition from images. Free.|Modelet maqedonase VEZILKA: tekst, zë, njohje teksti nga fotot. Falas.|Македонски модели VEZILKA: текст, говор, препознавање текста са слика. Бесплатно.|Makedonski modeli VEZILKA: tekst, govor, prepoznavanje teksta sa slika. Besplatno.|Makedonca VEZILKA modelleri: metin, konuşma, görsellerden metin tanıma. Ücretsiz.
Најдобри лекции, тестови и прегледи. Во демото: Claude Code на овој компјутер.|Best lessons, tests and reviews. In the demo: Claude Code on this computer.|Mësimet, testet dhe vlerësimet më të mira. Në demo: Claude Code në këtë kompjuter.|Најбоље лекције, тестови и прегледи. У демоу: Claude Code на овом рачунару.|Najbolje lekcije, testovi i pregledi. U demu: Claude Code na ovom računaru.|En iyi dersler, testler ve değerlendirmeler. Demoda: bu bilgisayarda Claude Code.
Моделите на Claude за секоја задача се во|Claude models for each task are in|Modelet e Claude për çdo detyrë janë te|Моделе Claude за сваки задатак су у|Modeli Claude za svaki zadatak su u|Her görev için Claude modelleri:
⚙ Поставки|⚙ Settings|⚙ Cilësimet|⚙ Подешавања|⚙ Postavke|⚙ Ayarlar
Неделна цел|Weekly goal|Qëllimi javor|Недељни циљ|Sedmični cilj|Haftalık hedef
без цел|no goal|pa qëllim|без циља|bez cilja|hedef yok
Постави цел за да го следиш напредокот низ сите предмети.|Set a goal to track progress across all subjects.|Vendos një qëllim për të ndjekur përparimin në të gjitha lëndët.|Постави циљ да пратиш напредак кроз све предмете.|Postavi cilj da pratiš napredak kroz sve predmete.|Tüm derslerde ilerlemeyi izlemek için hedef koy.
План по денови и што да повториш прво:|Plan by day and what to review first:|Plani sipas ditëve dhe çfarë të përsërisësh së pari:|План по данима и шта прво да поновиш:|Plan po danima i šta prvo da ponoviš:|Günlük plan ve önce neyi tekrar etmeli:
Термини за учење|Study times|Oraret e mësimit|Термини за учење|Termini za učenje|Çalışma saatleri
Секоја недела во исто време. Потсетник 5 минути пред почеток, а кога ќе почне, тајмерот „Учам“ е на едно кликнување.|Every week at the same time. A reminder 5 minutes before, and when it starts the “Study” timer is one click away.|Çdo javë në të njëjtën kohë. Kujtesë 5 minuta para fillimit, dhe kur të fillojë, kohëmatësi “Mësoj” është me një klikim.|Сваке недеље у исто време. Подсетник 5 минута пре почетка, а кад почне, тајмер „Учим“ је на један клик.|Svake sedmice u isto vrijeme. Podsjetnik 5 minuta prije početka, a kad počne, tajmer „Učim“ je na jedan klik.|Her hafta aynı saatte. Başlamadan 5 dakika önce hatırlatma; başlayınca “Çalışma” sayacı tek tıkla.
+ Додај|+ Add|+ Shto|+ Додај|+ Dodaj|+ Ekle
Нема термини.|No study times.|Nuk ka orare.|Нема термина.|Nema termina.|Çalışma saati yok.
🔔 Вклучи потсетници|🔔 Turn on reminders|🔔 Ndiz kujtesat|🔔 Укључи подсетнике|🔔 Uključi podsjetnike|🔔 Hatırlatıcıları aç
било кој предмет|any subject|çdo lëndë|било који предмет|bilo koji predmet|herhangi bir ders
додека апликацијата е отворена|while the app is open|derisa aplikacioni është i hapur|док је апликација отворена|dok je aplikacija otvorena|uygulama açıkken
Понеделник|Monday|E hënë|Понедељак|Ponedjeljak|Pazartesi
Вторник|Tuesday|E martë|Уторак|Utorak|Salı
Среда|Wednesday|E mërkurë|Среда|Srijeda|Çarşamba
Четврток|Thursday|E enjte|Четвртак|Četvrtak|Perşembe
Петок|Friday|E premte|Петак|Petak|Cuma
Сабота|Saturday|E shtunë|Субота|Subota|Cumartesi
Недела|Sunday|E diel|Недеља|Nedjelja|Pazar
Пон|Mon|Hën|Пон|Pon|Pzt
Вто|Tue|Mar|Уто|Uto|Sal
Сре|Wed|Mër|Сре|Sri|Çar
Чет|Thu|Enj|Чет|Čet|Per
Пет|Fri|Pre|Пет|Pet|Cum
Саб|Sat|Sht|Суб|Sub|Cmt
Нед|Sun|Die|Нед|Ned|Paz
♿ Пристапност|♿ Accessibility|♿ Qasshmëria|♿ Приступачност|♿ Pristupačnost|♿ Erişilebilirlik
Сè е исклучено по стандард. Вклучи го само тоа што ти помага.|Everything is off by default. Turn on only what helps you.|Gjithçka është e fikur si parazgjedhje. Ndiz vetëm atë që të ndihmon.|Све је искључено подразумевано. Укључи само оно што ти помаже.|Sve je isključeno po defaultu. Uključi samo ono što ti pomaže.|Hepsi varsayılan olarak kapalı. Sadece işine yarayanı aç.
Глас|Voice|Zëri|Глас|Glas|Ses
Марија|Marija|Marija|Марија|Marija|Marija
Александар|Aleksandar|Aleksandar|Александар|Aleksandar|Aleksandar
▶ Пробај|▶ Try|▶ Provo|▶ Пробај|▶ Probaj|▶ Dene
Пробај го гласот|Try the voice|Provo zërin|Пробај глас|Probaj glas|Sesi dene
Брзина|Speed|Shpejtësia|Брзина|Brzina|Hız
Брзина на гласот|Voice speed|Shpejtësia e zërit|Брзина гласа|Brzina glasa|Ses hızı
Лесно читање|Easy reading|Lexim i lehtë|Лако читање|Lako čitanje|Kolay okuma
Поголеми букви и растојание меѓу буквите и редовите; тоа што е под глувчето (ред, копче, наслов) се зголемува и обојува, а другото се раздвојува — за дислексија.|Bigger letters and more space between letters and lines; whatever is under the mouse (a line, button or heading) grows and changes colour, and the rest moves apart — for dyslexia.|Shkronja më të mëdha dhe më shumë hapësirë; ajo që është nën miun (rresht, buton, titull) zmadhohet dhe ngjyroset, ndërsa pjesa tjetër largohet — për disleksinë.|Већа слова и размак између слова и редова; оно што је испод миша (ред, дугме, наслов) се увећава и боји, а остало се размиче — за дислексију.|Veća slova i razmak između slova i redova; ono što je ispod miša (red, dugme, naslov) se uvećava i boji, a ostalo se razmiče — za disleksiju.|Daha büyük harfler ve boşluklar; farenin altındaki şey (satır, düğme, başlık) büyür ve renklenir, gerisi aralanır — disleksi için.
Бои за далтонисти|Colour-blind colours|Ngjyra për daltonistët|Боје за далтонисте|Boje za daltoniste|Renk körlüğü renkleri
Сина и портокалова наместо зелена и црвена; ✓ и ✗ остануваат.|Blue and orange instead of green and red; ✓ and ✗ stay.|Blu dhe portokalli në vend të jeshiles dhe të kuqes; ✓ dhe ✗ mbeten.|Плава и наранџаста уместо зелене и црвене; ✓ и ✗ остају.|Plava i narandžasta umjesto zelene i crvene; ✓ i ✗ ostaju.|Yeşil ve kırmızı yerine mavi ve turuncu; ✓ ve ✗ kalır.
Поголеми копчиња|Bigger buttons|Butona më të mëdhenj|Већа дугмад|Veća dugmad|Daha büyük düğmeler
Полесно со глувче, допир или контрола со очи (Windows Eye Control).|Easier with a mouse, touch or eye control (Windows Eye Control).|Më lehtë me mi, prekje ose kontroll me sy (Windows Eye Control).|Лакше мишем, додиром или контролом очима (Windows Eye Control).|Lakše mišem, dodirom ili kontrolom očima (Windows Eye Control).|Fare, dokunma veya göz kontrolüyle daha kolay (Windows Eye Control).
Продолжено време на тестовите|Extended test time|Kohë e zgjatur për testet|Продужено време на тестовима|Produženo vrijeme na testovima|Testlerde ek süre
Тајмерот на тестовите и симулациите е 1,5 пати подолг.|The timer for tests and simulations is 1.5 times longer.|Kohëmatësi i testeve dhe simulimeve është 1,5 herë më i gjatë.|Тајмер тестова и симулација је 1,5 пута дужи.|Tajmer testova i simulacija je 1,5 puta duži.|Test ve simülasyon süresi 1,5 kat daha uzun.
Титлови на видеата|Video subtitles|Titra në video|Титлови на видео снимцима|Titlovi na videima|Video altyazıları
Текстот од транскриптот се прикажува под исечоците и во „Час“.|The transcript text is shown under the clips and in “Class”.|Teksti i transkriptit shfaqet nën klipet dhe te “Ora”.|Текст транскрипта се приказује испод исечака и у „Час“.|Tekst transkripta se prikazuje ispod isječaka i u „Čas“.|Transkript metni kesitlerin altında ve “Ders”te görünür.
🔊 на секој чекор ја чита лекцијата на глас — само кога ќе кликнеш.|🔊 on each step reads the lesson aloud — only when you click it.|🔊 në çdo hap e lexon mësimin me zë — vetëm kur klikon.|🔊 на сваком кораку чита лекцију наглас — само кад кликнеш.|🔊 na svakom koraku čita lekciju naglas — samo kad klikneš.|Her adımdaki 🔊 dersi sesli okur — sadece tıklayınca.
🌐 Јазик|🌐 Language|🌐 Gjuha|🌐 Језик|🌐 Jezik|🌐 Dil
Менијата, копчињата и пораките на апликацијата. Постојните лекции остануваат на јазикот на кој се направени; новите лекции, тестовите и одговорите во разговорот се прават на избраниот јазик.|The app's menus, buttons and messages. Existing lessons stay in the language they were made in; new lessons, tests and chat answers are made in the chosen language.|Menytë, butonat dhe mesazhet e aplikacionit. Mësimet ekzistuese mbeten në gjuhën në të cilën janë bërë; mësimet, testet dhe përgjigjet e reja bëhen në gjuhën e zgjedhur.|Менији, дугмад и поруке апликације. Постојеће лекције остају на језику на коме су направљене; нове лекције, тестови и одговори у разговору праве се на изабраном језику.|Meniji, dugmad i poruke aplikacije. Postojeće lekcije ostaju na jeziku na kojem su napravljene; nove lekcije, testovi i odgovori u razgovoru prave se na izabranom jeziku.|Uygulamanın menüleri, düğmeleri ve mesajları. Mevcut dersler yapıldıkları dilde kalır; yeni dersler, testler ve sohbet yanıtları seçilen dilde hazırlanır.
* Влашки и ромски се нацрт: преводот е делумен, а гласот е најблискиот што постои.|* Aromanian (Vlach) and Romani are drafts: the translation is partial and the voice is the closest available.|* Vllahishtja dhe romishtja janë draft: përkthimi është i pjesshëm dhe zëri është më i afërti që ekziston.|* Влашки и ромски су нацрт: превод је делимичан, а глас је најближи који постоји.|* Vlaški i romski su nacrt: prijevod je djelimičan, a glas je najbliži koji postoji.|* Ulahça ve Romanca taslaktır: çeviri kısmi, ses mevcut en yakın sestir.
Здраво! Ова е гласот и брзината со која ќе ти ги читам лекциите и прашањата.|Hello! This is the voice and speed I'll use to read you the lessons and questions.|Përshëndetje! Ky është zëri dhe shpejtësia me të cilën do të t'i lexoj mësimet dhe pyetjet.|Здраво! Ово је глас и брзина којом ћу ти читати лекције и питања.|Zdravo! Ovo je glas i brzina kojom ću ti čitati lekcije i pitanja.|Merhaba! Dersleri ve soruları sana bu ses ve hızla okuyacağım.
Услови и приватност|Terms and privacy|Kushtet dhe privatësia|Услови и приватност|Uslovi i privatnost|Koşullar ve gizlilik
Ги прифаќам условите за користење|I accept the terms of use|I pranoj kushtet e përdorimit|Прихватам услове коришћења|Prihvatam uslove korištenja|Kullanım koşullarını kabul ediyorum
Материјалите се користат само за учење; изворите што не се јавни не се споделуваат.|Materials are used only for learning; non-public sources are not shared.|Materialet përdoren vetëm për mësim; burimet jo publike nuk ndahen.|Материјали се користе само за учење; извори који нису јавни се не деле.|Materijali se koriste samo za učenje; izvori koji nisu javni se ne dijele.|Materyaller sadece öğrenme için kullanılır; herkese açık olmayan kaynaklar paylaşılmaz.
Аналитика|Analytics|Analitika|Аналитика|Analitika|Analitik
Се следи времето по лекција и чекор и грешките на писмените и усните испрашувања, за план и совети. Без ова се чува само напредокот.|Time per lesson and step and mistakes in written and oral quizzes are tracked, for a plan and advice. Without this only progress is kept.|Ndiqet koha për mësim dhe hap dhe gabimet në pyetjet me shkrim dhe me gojë, për plan dhe këshilla. Pa këtë ruhet vetëm përparimi.|Прати се време по лекцији и кораку и грешке на писменим и усменим испитивањима, за план и савете. Без овога се чува само напредак.|Prati se vrijeme po lekciji i koraku i greške na pismenim i usmenim ispitivanjima, za plan i savjete. Bez ovoga se čuva samo napredak.|Ders ve adım başına süre ile yazılı ve sözlü sınav hataları plan ve öneri için izlenir. Bu olmadan sadece ilerleme saklanır.
Важи за сите предмети.|Applies to all subjects.|Vlen për të gjitha lëndët.|Важи за све предмете.|Važi za sve predmete.|Tüm dersler için geçerli.
Важат за сите предмети.|Apply to all subjects.|Vlejnë për të gjitha lëndët.|Важе за све предмете.|Važe za sve predmete.|Tüm dersler için geçerli.
Ова е нивото за нови предмети; секој предмет има свое ниво и одделение (Лекции).|This is the level for new subjects; each subject has its own level and grade (Lessons).|Ky është niveli për lëndët e reja; çdo lëndë ka nivelin dhe klasën e vet (Mësimet).|Ово је ниво за нове предмете; сваки предмет има свој ниво и разред (Лекције).|Ovo je nivo za nove predmete; svaki predmet ima svoj nivo i razred (Lekcije).|Bu, yeni dersler için seviyedir; her dersin kendi seviyesi ve sınıfı var (Dersler).
4 тромесечија, 2 полугодија и годишен тест|4 terms, 2 semesters and a year test|4 tremujorë, 2 gjysmëvjetorë dhe test vjetor|4 тромесечја, 2 полугодишта и годишњи тест|4 tromjesečja, 2 polugodišta i godišnji test|4 dönem, 2 yarıyıl ve yıl sonu testi
Колоквиум 1, Колоквиум 2 и завршен испит|Midterm 1, Midterm 2 and the final exam|Kolokiumi 1, Kolokiumi 2 dhe provimi përfundimtar|Колоквијум 1, Колоквијум 2 и завршни испит|Kolokvij 1, Kolokvij 2 i završni ispit|1. ara sınav, 2. ara sınav ve final
клучот не е поставен|key not set|çelësi nuk është vendosur|кључ није постављен|ključ nije postavljen|anahtar ayarlanmadı
Модели на Claude|Claude models|Modelet e Claude|Модели Claude|Modeli Claude|Claude modelleri
Лекции и колоквиуми|Lessons and midterms|Mësime dhe kolokiume|Лекције и колоквијуми|Lekcije i kolokviji|Dersler ve ara sınavlar
Лекции и тестови|Lessons and tests|Mësime dhe teste|Лекције и тестови|Lekcije i testovi|Dersler ve testler
Најтешката работа: читање на сè, анализа на старите тестови. Најдобро: opus.|The hardest work: reading everything, analysing old tests. Best: opus.|Puna më e vështirë: leximi i gjithçkaje, analiza e testeve të vjetra. Më mirë: opus.|Најтежи посао: читање свега, анализа старих тестова. Најбоље: opus.|Najteži posao: čitanje svega, analiza starih testova. Najbolje: opus.|En zor iş: her şeyi okumak, eski testleri analiz etmek. En iyisi: opus.
Преглед на колоквиум|Midterm review|Vlerësimi i kolokiumit|Преглед колоквијума|Pregled kolokvija|Ara sınav değerlendirmesi
Преглед на тест|Test review|Vlerësimi i testit|Преглед теста|Pregled testa|Test değerlendirmesi
Читање рачно пишување и бодување. Најдобро: opus.|Reading handwriting and grading. Best: opus.|Leximi i shkrimit me dorë dhe vlerësimi. Më mirë: opus.|Читање рукописа и бодовање. Најбоље: opus.|Čitanje rukopisa i bodovanje. Najbolje: opus.|El yazısını okuma ve puanlama. En iyisi: opus.
Прашај ВИ, резимеа, содржина|Ask AI, summaries, contents|Pyet IA-në, përmbledhje, përmbajtje|Питај ВИ, резимеи, садржај|Pitaj AI, sažeci, sadržaj|Yapay zekâya sor, özetler, içindekiler
Брзо и поштедливо со лимитите: sonnet.|Fast and easy on limits: sonnet.|Shpejt dhe me kursim të limiteve: sonnet.|Брзо и штедљиво са лимитима: sonnet.|Brzo i štedljivo s limitima: sonnet.|Hızlı ve limitlere dost: sonnet.
Календар|Calendar|Kalendari|Календар|Kalendar|Takvim
Покажувај ги сите предмети (не само овој)|Show all subjects (not only this one)|Shfaq të gjitha lëndët (jo vetëm këtë)|Приказуј све предмете (не само овај)|Prikazuj sve predmete (ne samo ovaj)|Tüm dersleri göster (sadece bunu değil)
Податоци|Data|Të dhënat|Подаци|Podaci|Veriler
Лекциите, напредокот, картичките, тестовите и разговорите се во базата. Оригиналните папки|Lessons, progress, cards, tests and chats are in the database. The original folders|Mësimet, përparimi, kartat, testet dhe bisedat janë në bazë. Dosjet origjinale|Лекције, напредак, картице, тестови и разговори су у бази. Оригиналне фасцикле|Lekcije, napredak, kartice, testovi i razgovori su u bazi. Originalni folderi|Dersler, ilerleme, kartlar, testler ve sohbetler veritabanında. Orijinal klasörler
не се менуваат.|are not changed.|nuk ndryshohen.|се не мењају.|se ne mijenjaju.|değiştirilmez.
Додај предмет|Add subject|Shto lëndë|Додај предмет|Dodaj predmet|Ders ekle
Твоите предмети. Секој има свои лекции, тестови, предавања и повторување.|Your subjects. Each has its own lessons, tests, lectures and review.|Lëndët e tua. Secila ka mësimet, testet, ligjëratat dhe përsëritjen e vet.|Твоји предмети. Сваки има своје лекције, тестове, предавања и понављање.|Tvoji predmeti. Svaki ima svoje lekcije, testove, predavanja i ponavljanje.|Derslerin. Her birinin kendi dersleri, testleri, videoları ve tekrarı var.
Литература, тестови и снимки од предавањата — Claude прави содржина и лекции од нив.|Materials, tests and lecture recordings — Claude makes contents and lessons from them.|Literaturë, teste dhe regjistrime ligjëratash — Claude bën përmbajtje dhe mësime prej tyre.|Литература, тестови и снимци предавања — Claude од њих прави садржај и лекције.|Literatura, testovi i snimci predavanja — Claude od njih pravi sadržaj i lekcije.|Kaynaklar, testler ve ders kayıtları — Claude bunlardan içerik ve ders hazırlar.
ОТВОРЕН|OPEN|I HAPUR|ОТВОРЕН|OTVOREN|AÇIK
Продолжи →|Continue →|Vazhdo →|Настави →|Nastavi →|Devam →
Сега:|Now:|Tani:|Сада:|Sada:|Şimdi:
+ Литература|+ Materials|+ Literaturë|+ Литература|+ Literatura|+ Kaynak
+ Колоквиуми и испити|+ Midterms and exams|+ Kolokiume dhe provime|+ Колоквијуми и испити|+ Kolokviji i ispiti|+ Ara sınavlar ve sınavlar
+ Тестови|+ Tests|+ Teste|+ Тестови|+ Testovi|+ Testler
+ Програма на предметот|+ Subject curriculum|+ Programi i lëndës|+ Програм предмета|+ Program predmeta|+ Ders programı
+ Наставна програма|+ Curriculum|+ Programi mësimor|+ Наставни програм|+ Nastavni program|+ Öğretim programı
+ Снимки од предавања|+ Lecture recordings|+ Regjistrime ligjëratash|+ Снимци предавања|+ Snimci predavanja|+ Ders kayıtları
+ Снимки од часови|+ Class recordings|+ Regjistrime orësh|+ Снимци часова|+ Snimci časova|+ Ders kayıtları
учебник, скрипта, збирка, презентации|textbook, script, workbook, slides|tekst, skriptë, përmbledhje, prezantime|уџбеник, скрипта, збирка, презентације|udžbenik, skripta, zbirka, prezentacije|ders kitabı, not, soru kitabı, sunumlar
силабус со исходи од учење|syllabus with learning outcomes|silabus me rezultatet e të nxënit|силабус са исходима учења|silabus s ishodima učenja|öğrenme çıktılı müfredat
стари колоквиуми, испитни рокови (PDF или слики)|old midterms, exam sessions (PDF or images)|kolokiume të vjetra, afate provimesh (PDF ose foto)|стари колоквијуми, испитни рокови (PDF или слике)|stari kolokviji, ispitni rokovi (PDF ili slike)|eski ara sınavlar, sınav dönemleri (PDF veya resim)
видео или аудио|video or audio|video ose audio|видео или аудио|video ili audio|video veya ses
§ Содржина|§ Contents|§ Përmbajtja|§ Садржај|§ Sadržaj|§ İçindekiler
★ содржина|★ contents|★ përmbajtja|★ садржај|★ sadržaj|★ içindekiler
🌐 јавна|🌐 public|🌐 publike|🌐 јавна|🌐 javna|🌐 herkese açık
🔒 Скриј|🔒 Hide|🔒 Fshih|🔒 Сакриј|🔒 Sakrij|🔒 Gizle
Избриши од предметот|Delete from subject|Fshije nga lënda|Обриши из предмета|Obriši iz predmeta|Dersten sil
Преименувај го фајлот (лекциите и содржината остануваат поврзани)|Rename the file (lessons and contents stay linked)|Riemërto skedarin (mësimet dhe përmbajtja mbeten të lidhura)|Преименуј фајл (лекције и садржај остају повезани)|Preimenuj fajl (lekcije i sadržaj ostaju povezani)|Dosyayı yeniden adlandır (dersler ve içerik bağlı kalır)
Скриј ја (нема да се споделува)|Hide it (won't be shared)|Fshihe (nuk do të ndahet)|Сакриј је (неће се делити)|Sakrij je (neće se dijeliti)|Gizle (paylaşılmaz)
Ќе се споделува кога предметот ќе се објави|Will be shared when the subject is published|Do të ndahet kur lënda të publikohet|Делиће се кад предмет буде објављен|Dijelit će se kad predmet bude objavljen|Ders yayımlanınca paylaşılır
✨ Направи ја одново|✨ Make it again|✨ Bëje sërish|✨ Направи поново|✨ Napravi ponovo|✨ Yeniden oluştur
Содржината е од|The contents are from|Përmbajtja është nga|Садржај је из|Sadržaj je iz|İçindekilerin kaynağı
Пушти ги во едно од четирите полиња горе — или тука, па видот се погодува од името|Drop them into one of the four boxes above — or here, and the type is guessed from the name|Lëshoji në një nga katër kutitë sipër — ose këtu, dhe lloji merret me mend nga emri|Пусти их у једно од четири поља горе — или овде, па се врста погађа из имена|Pusti ih u jedno od četiri polja gore — ili ovdje, pa se vrsta pogađa iz imena|Yukarıdaki dört kutudan birine bırak — ya da buraya, tür adından tahmin edilir
Штиклирај ги деловите што ти се битни|Tick the parts that matter to you|Shëno pjesët që janë të rëndësishme për ty|Штиклирај делове који су ти битни|Označi dijelove koji su ti bitni|Senin için önemli bölümleri işaretle
✨ Една лекција за избраните|✨ One lesson for the selected|✨ Një mësim për të zgjedhurat|✨ Једна лекција за изабране|✨ Jedna lekcija za izabrane|✨ Seçilenler için tek ders
✨ Само ова|✨ Just this|✨ Vetëm këtë|✨ Само ово|✨ Samo ovo|✨ Sadece bu
избери|select|zgjidh|изабери|izaberi|seç
смени во Литература|change in Materials|ndrysho te Literatura|промени у Литератури|promijeni u Literaturi|Kaynaklar'da değiştir
— поглавје ги опфаќа сите свои потделови|— a chapter covers all its subsections|— një kapitull përfshin të gjitha nënpjesët e veta|— поглавље обухвата све своје пододељке|— poglavlje obuhvata sve svoje pododjeljke|— bir bölüm tüm alt bölümlerini kapsar
Од|From|Nga|Из|Iz|Kaynak
📜 По програмата|📜 By the curriculum|📜 Sipas programit|📜 По програму|📜 Po programu|📜 Programa göre
★ По литературата|★ By the materials|★ Sipas literaturës|★ По литератури|★ Po literaturi|★ Kaynağa göre
Што паѓало досега на испити и колоквиуми, според старите во папката на предметот — подредено по зачестеност.|What has come up on exams and midterms so far, from the old ones in the subject folder — sorted by frequency.|Çfarë ka rënë deri tani në provime dhe kolokiume, sipas të vjetrave në dosjen e lëndës — renditur sipas shpeshtësisë.|Шта је досад падало на испитима и колоквијумима, према старим у фасцикли предмета — поређано по учесталости.|Šta je dosad padalo na ispitima i kolokvijima, prema starim u folderu predmeta — poredano po učestalosti.|Konu klasöründeki eski sınavlara göre şimdiye kadar çıkanlar — sıklığa göre sıralı.
паѓа|comes up|bie|пада|pada|çıkıyor
✨ Состави|✨ Compose|✨ Harto|✨ Састави|✨ Sastavi|✨ Oluştur
🎙 Усно испрашување|🎙 Oral exam|🎙 Pyetje me gojë|🎙 Усмено испитивање|🎙 Usmeno ispitivanje|🎙 Sözlü sınav
Тематски|By topic|Tematik|Тематски|Tematski|Konuya göre
Тематски тест|Topic test|Test tematik|Тематски тест|Tematski test|Konu testi
Колоквиум 1|Midterm 1|Kolokiumi 1|Колоквијум 1|Kolokvij 1|1. ara sınav
Колоквиум 2|Midterm 2|Kolokiumi 2|Колоквијум 2|Kolokvij 2|2. ara sınav
Завршен испит|Final exam|Provimi përfundimtar|Завршни испит|Završni ispit|Final sınavı
1. тромесечие|Term 1|Tremujori 1|1. тромесечје|1. tromjesečje|1. dönem
2. тромесечие|Term 2|Tremujori 2|2. тромесечје|2. tromjesečje|2. dönem
3. тромесечие|Term 3|Tremujori 3|3. тромесечје|3. tromjesečje|3. dönem
4. тромесечие|Term 4|Tremujori 4|4. тромесечје|4. tromjesečje|4. dönem
1. полугодие|Semester 1|Gjysmëvjetori 1|1. полугодиште|1. polugodište|1. yarıyıl
2. полугодие|Semester 2|Gjysmëvjetori 2|2. полугодиште|2. polugodište|2. yarıyıl
Годишен тест|Year test|Test vjetor|Годишњи тест|Godišnji test|Yıl sonu testi
Нова симулација · 100 поени|New simulation · 100 points|Simulim i ri · 100 pikë|Нова симулација · 100 поена|Nova simulacija · 100 bodova|Yeni simülasyon · 100 puan
Ограничи на избрани теми|Limit to selected topics|Kufizo në temat e zgjedhura|Ограничи на изабране теме|Ograniči na izabrane teme|Seçili konularla sınırla
Дополнително (по избор)|Extra (optional)|Shtesë (sipas dëshirës)|Додатно (по избору)|Dodatno (po izboru)|Ek (isteğe bağlı)
Избери колоквиум од листата.|Pick a midterm from the list.|Zgjidh një kolokium nga lista.|Изабери колоквијум са листе.|Izaberi kolokvij s liste.|Listeden bir ara sınav seç.
Избери тест од листата.|Pick a test from the list.|Zgjidh një test nga lista.|Изабери тест са листе.|Izaberi test s liste.|Listeden bir test seç.
Ист формат и исти или многу слични задачи како на минатите.|Same format and the same or very similar tasks as in past ones.|I njëjti format dhe detyra të njëjta ose shumë të ngjashme si më parë.|Исти формат и исти или веома слични задаци као на прошлим.|Isti format i isti ili vrlo slični zadaci kao na prošlim.|Geçmiştekilerle aynı biçim ve aynı ya da çok benzer sorular.
Реши, прикачи слики од решенијата, и добиј преглед задача по задача со оценка.|Solve, upload photos of your solutions, and get a task-by-task review with a grade.|Zgjidh, ngarko foto të zgjidhjeve dhe merr vlerësim detyrë për detyrë me notë.|Реши, окачи слике решења и добиј преглед задатак по задатак са оценом.|Riješi, prikači slike rješenja i dobij pregled zadatak po zadatak s ocjenom.|Çöz, çözümlerinin fotoğraflarını yükle ve not ile soru soru değerlendirme al.
Прашањата се читаат на глас, а ти одговараш со микрофон|The questions are read aloud and you answer with the microphone|Pyetjet lexohen me zë dhe ti përgjigjesh me mikrofon|Питања се читају наглас, а ти одговараш микрофоном|Pitanja se čitaju naglas, a ti odgovaraš mikrofonom|Sorular sesli okunur, sen mikrofonla cevaplarsın
не е почнат|not started|nuk ka filluar|није почет|nije počet|başlamadı
Не најдов минати од овој тип по име — Claude ќе ги бара и по содржина.|I didn't find past ones of this type by name — Claude will also search by content.|Nuk gjeta të kaluara të këtij lloji sipas emrit — Claude do t'i kërkojë edhe sipas përmbajtjes.|Нисам нашао прошле овог типа по имену — Claude ће их тражити и по садржају.|Nisam našao prošle ovog tipa po imenu — Claude će ih tražiti i po sadržaju.|Bu türde geçmiş sınav adıyla bulunamadı — Claude içeriğe göre de arayacak.
Покажи одговор|Show answer|Shfaq përgjigjen|Прикажи одговор|Prikaži odgovor|Cevabı göster
Прескокни|Skip|Kapërce|Прескочи|Preskoči|Atla
Сите картички|All cards|Të gjitha kartat|Све картице|Sve kartice|Tüm kartlar
Обиди се да се сетиш: што вели, зошто важи, кога се користи. Потоа провери.|Try to recall: what it says, why it holds, when it's used. Then check.|Përpiqu të kujtosh: çfarë thotë, pse vlen, kur përdoret. Pastaj kontrollo.|Покушај да се сетиш: шта каже, зашто важи, када се користи. Онда провери.|Pokušaj da se sjetiš: šta kaže, zašto važi, kada se koristi. Onda provjeri.|Hatırlamaya çalış: ne diyor, neden geçerli, ne zaman kullanılır. Sonra kontrol et.
Избриши ја картичката|Delete the card|Fshije kartën|Обриши картицу|Obriši karticu|Kartı sil
нов|new|e re|нова|nova|yeni
ниво|level|niveli|ниво|nivo|seviye
денес|today|sot|данас|danas|bugün
Денес|Today|Sot|Данас|Danas|Bugün
Оваа недела|This week|Këtë javë|Ове недеље|Ove sedmice|Bu hafta
Овој месец|This month|Këtë muaj|Овог месеца|Ovog mjeseca|Bu ay
Овој предмет|This subject|Kjo lëndë|Овај предмет|Ovaj predmet|Bu ders
Сите предмети|All subjects|Të gjitha lëndët|Сви предмети|Svi predmeti|Tüm dersler
Денови по ред|Days in a row|Ditë radhazi|Дана заредом|Dana zaredom|Art arda gün
Учење / задачи|Study / practice|Mësim / ushtrime|Учење / задаци|Učenje / zadaci|Çalışma / alıştırma
Нема запишано време.|No time recorded.|Nuk ka kohë të regjistruar.|Нема забележеног времена.|Nema zabilježenog vremena.|Kayıtlı süre yok.
учење|study|mësim|учење|učenje|çalışma
задачи|practice|ushtrime|задаци|zadaci|alıştırma
Што да повториш прво — од грешките на колоквиумите, слабите картички, колку паѓа на испит и колку време поминуваш.|What to review first — from midterm mistakes, weak cards, how often it comes up on the exam and how much time you spend.|Çfarë të përsërisësh së pari — nga gabimet në kolokiume, kartat e dobëta, sa shpesh bie në provim dhe sa kohë kalon.|Шта прво да поновиш — из грешака на колоквијумима, слабих картица, колико пада на испиту и колико времена проводиш.|Šta prvo da ponoviš — iz grešaka na kolokvijima, slabih kartica, koliko pada na ispitu i koliko vremena provodiš.|Önce neyi tekrar etmeli — ara sınav hataları, zayıf kartlar, sınavda ne sıklıkla çıktığı ve harcadığın süreye göre.
Каде губиш време|Where you lose time|Ku humbet kohë|Где губиш време|Gdje gubiš vrijeme|Nerede zaman kaybediyorsun
Последни 14 дена|Last 14 days|14 ditët e fundit|Последњих 14 дана|Posljednjih 14 dana|Son 14 gün
Слаби картички|Weak cards|Karta të dobëta|Слабе картице|Slabe kartice|Zayıf kartlar
Колку од сите одговори на прашањата биле погрешни, кај сите што ја учат лекцијата|How many of all answers to the questions were wrong, among everyone studying the lesson|Sa nga të gjitha përgjigjet ishin të gabuara, te të gjithë që mësojnë mësimin|Колико је од свих одговора на питања било погрешно, код свих који уче лекцију|Koliko je od svih odgovora na pitanja bilo pogrešno, kod svih koji uče lekciju|Dersi çalışan herkesin verdiği tüm cevapların ne kadarı yanlıştı
Процент на грешки: —|Mistakes: —|Përqindja e gabimeve: —|Проценат грешака: —|Procenat grešaka: —|Hata oranı: —
Уште нема одговори на прашањата, или лекцијата не е објавена|No answers to the questions yet, or the lesson is not published|Ende nuk ka përgjigje, ose mësimi nuk është publikuar|Још нема одговора на питања, или лекција није објављена|Još nema odgovora na pitanja, ili lekcija nije objavljena|Henüz sorulara cevap yok ya da ders yayımlanmadı
Грешки од колоквиумите|Mistakes from midterms|Gabime nga kolokiumet|Грешке са колоквијума|Greške s kolokvija|Ara sınav hataları
Резултати на колоквиуми|Midterm results|Rezultatet e kolokiumeve|Резултати колоквијума|Rezultati kolokvija|Ara sınav sonuçları
Колоквиуми (последни 3)|Midterms (last 3)|Kolokiume (3 të fundit)|Колоквијуми (последња 3)|Kolokviji (posljednja 3)|Ara sınavlar (son 3)
План до недела|Plan until Sunday|Plani deri të dielën|План до недеље|Plan do nedjelje|Pazara kadar plan
Повтори прво|Review first|Përsërit së pari|Прво понови|Prvo ponovi|Önce tekrar et
✦ Совет и план од моделот|✦ Advice and plan from the model|✦ Këshillë dhe plan nga modeli|✦ Савет и план од модела|✦ Savjet i plan od modela|✦ Modelden öneri ve plan
Нова лекција само за оваа тема|New lesson just for this topic|Mësim i ri vetëm për këtë temë|Нова лекција само за ову тему|Nova lekcija samo za ovu temu|Sadece bu konu için yeni ders
Отвори во материјалот|Open in the material|Hape te materiali|Отвори у материјалу|Otvori u materijalu|Materyalde aç
Усно испрашување за темата|Oral quiz on the topic|Pyetje me gojë për temën|Усмено испитивање за тему|Usmeno ispitivanje za temu|Konu için sözlü sınav
✨ Лекција|✨ Lesson|✨ Mësim|✨ Лекција|✨ Lekcija|✨ Ders
🎯 Тест|🎯 Test|🎯 Test|🎯 Тест|🎯 Test|🎯 Test
Споредба со колегите|Comparison with peers|Krahasim me kolegët|Поређење са колегама|Poređenje s kolegama|Arkadaşlarla karşılaştırma
Анонимна споредба со другите што го учат истиот предмет (кои теми им се тешки, колку време им требаат) — наскоро, само со согласност.|Anonymous comparison with others learning the same subject (which topics are hard, how long they take) — coming soon, only with consent.|Krahasim anonim me të tjerët që mësojnë të njëjtën lëndë (cilat tema janë të vështira, sa kohë u duhet) — së shpejti, vetëm me pëlqim.|Анонимно поређење са другима који уче исти предмет (које теме су им тешке, колико им треба) — ускоро, само уз сагласност.|Anonimno poređenje s drugima koji uče isti predmet (koje teme su im teške, koliko im treba) — uskoro, samo uz saglasnost.|Aynı dersi çalışanlarla anonim karşılaştırma (hangi konular zor, ne kadar sürüyor) — yakında, sadece izinle.
уште не е учено|not studied yet|ende e pamësuar|још није учено|još nije učeno|henüz çalışılmadı
Уште нема измерено време. Се мери додека тече тајмерот „Учам“ и минуваш низ чекорите.|No time measured yet. It's measured while the “Study” timer runs and you go through the steps.|Ende nuk ka kohë të matur. Matet ndërsa ecën kohëmatësi “Mësoj” dhe kalon nëpër hapa.|Још нема измереног времена. Мери се док ради тајмер „Учим“ и пролазиш кроз кораке.|Još nema izmjerenog vremena. Mjeri se dok radi tajmer „Učim“ i prolaziš kroz korake.|Henüz ölçülen süre yok. “Çalışma” sayacı çalışırken ve adımlardan geçerken ölçülür.
Целта се менува во|The goal is changed in|Qëllimi ndryshohet te|Циљ се мења у|Cilj se mijenja u|Hedef şurada değiştirilir:
Ова е нивото за нови предмети; секој предмет има свое ниво и одделение (Лекции → За кого). Според нивото, делот за тестови нуди парцијални и завршен испит, или тромесечија, полугодија и годишен тест.|This is the level for new subjects; each subject has its own level and grade (Lessons → For whom). Depending on the level, the tests section offers midterms and a final exam, or terms, semesters and a year test.|Ky është niveli për lëndët e reja; çdo lëndë ka nivelin dhe klasën e vet (Mësimet → Për kë). Sipas nivelit, pjesa e testeve ofron kolokiume dhe provim përfundimtar, ose tremujorë, gjysmëvjetorë dhe test vjetor.|Ово је ниво за нове предмете; сваки предмет има свој ниво и разред (Лекције → За кога). Према нивоу, део за тестове нуди колоквијуме и завршни испит, или тромесечја, полугодишта и годишњи тест.|Ovo je nivo za nove predmete; svaki predmet ima svoj nivo i razred (Lekcije → Za koga). Prema nivou, dio za testove nudi kolokvije i završni ispit, ili tromjesečja, polugodišta i godišnji test.|Bu, yeni dersler için seviyedir; her dersin kendi seviyesi ve sınıfı var (Dersler → Kimin için). Seviyeye göre test bölümü ara sınav ve final ya da dönem, yarıyıl ve yıl sonu testi sunar.
Серверот не одговара (|The server is not responding (|Serveri nuk përgjigjet (|Сервер не одговара (|Server ne odgovara (|Sunucu yanıt vermiyor (
). Се обидувам повторно…|). Retrying…|). Po provoj përsëri…|). Покушавам поново…|). Pokušavam ponovo…|). Tekrar deniyorum…
🔒 / 🌐 — кога предметот ќе се објави во „Библиотека“, се споделува само јавната литература; за скриената лекциите покажуваат само „книга, стр. N“.|🔒 / 🌐 — when the subject is published in “Browse”, only public materials are shared; for hidden ones the lessons show only “book, p. N”.|🔒 / 🌐 — kur lënda publikohet te “Kërko”, ndahet vetëm literatura publike; për të fshehurën mësimet tregojnë vetëm “libri, f. N”.|🔒 / 🌐 — кад се предмет објави у „Претражи“, дели се само јавна литература; за скривену лекције показују само „књига, стр. N“.|🔒 / 🌐 — kad se predmet objavi u „Pretraži“, dijeli se samo javna literatura; za skrivenu lekcije pokazuju samo „knjiga, str. N“.|🔒 / 🌐 — ders “Keşfet”te yayımlanınca sadece herkese açık kaynaklar paylaşılır; gizli olanlar için derslerde sadece “kitap, s. N” görünür.
Презентации|Slides|Prezantime|Презентације|Prezentacije|Sunumlar
од предавањата|from the lectures|nga ligjëratat|са предавања|sa predavanja|derslerden
Друго|Other|Tjetër|Друго|Drugo|Diğer
слики и останато|images and the rest|foto dhe të tjera|слике и остало|slike i ostalo|resimler ve diğerleri
Грешки од тестовите|Mistakes from tests|Gabime nga testet|Грешке са тестова|Greške s testova|Test hataları
"""

# Шаблони (регуларни изрази врз целиот натпис). $1, $2… се деловите од оригиналот (броеви, наслови).
PATS = {
    "en": [["^(\\d+) од (\\d+) совладани$", "$1 of $2 mastered"], ["^ЛЕКЦИЈА (\\d+)$", "LESSON $1"], ["^стр\\. (\\d+)$", "p. $1"],
           ["^· стр\\. (\\d+)$", "· p. $1"], ["^Лекција (\\d+) · (.+) · чекор (\\d+)/(\\d+)$", "Lesson $1 · $2 · step $3/$4"],
           ["^🎯 паѓа (\\d+)×$", "🎯 came up $1×"], ["^Предавање (\\S+)$", "Lecture $1"], ["^🧠 Позадински белешки \\((\\d+)\\)$", "🧠 Background notes ($1)"],
           ["^денес · учење (.+) · задачи (.+)$", "today · study $1 · practice $2"], ["^Основно · (\\d)\\. одделение$", "Primary · grade $1"],
           ["^Средно · (I|II|III|IV) година$", "Secondary · year $1"], ["^испити (\\d+) · материјали (\\d+)$", "exams $1 · materials $2"], ["^тестови (\\d+) · материјали (\\d+)$", "tests $1 · materials $2"],
           ["^Рунда (\\d+)/(\\d+)$", "Round $1/$2"], ["^(\\d+) поени$", "$1 points"], ["^Процент на грешки: (\\d+)%$", "Mistakes: $1%"],
           ["^(\\d+) букви$", "$1 letters"], ["^Зборот беше: (.+)$", "The word was: $1"], ["^Погоди за (\\d)/6\\.$", "Got it in $1/6."],
           ["^Чекор (\\d+)/(\\d+) · стр\\. (\\d+)$", "Step $1/$2 · p. $3"], ["^Чекор (\\d+)/(\\d+)$", "Step $1/$2"],
           ["^▶ Час · Лекција (\\d+): (.+)$", "▶ Class · Lesson $1: $2"], ["^Час: (.+)$", "Class: $1"],
           ["^Сите одговори од материјалите \\((\\d+)\\)$", "All answers from the materials ($1)"], ["^Крај: (\\d+) поени · 🏆 нов рекорд$", "End: $1 points · 🏆 new record"],
           ["^Крај: (\\d+) поени · рекорд (\\d+)$", "End: $1 points · record $2"], ["^(\\d+)ч (\\d+)м$", "$1h $2m"], ["^(\\d+)м$", "$1m"],
           ["^(\\d+) за денес$", "$1 for today"], ["^паѓа ×(\\d+)$", "came up ×$1"], ["^(\\d+)% совладано$", "$1% mastered"],
           ["^(\\d+) од (\\d+) чекори$", "$1 of $2 steps"], ["^(\\d+) слаби картички$", "$1 weak cards"], ["^1 слаба картичка$", "1 weak card"],
           ["^учено пред (\\d+) дена$", "studied $1 days ago"], ["^цел (.+) неделно$", "goal $1 a week"], ["^(\\d+) мин$", "$1 min"],
           ["^Повторување: (\\d+) картички$", "Review: $1 cards"], ["^☰ (\\d+) лекции$", "☰ $1 lessons"], ["^✎ (\\d+) колоквиуми$", "✎ $1 midterms"],
           ["^✎ (\\d+) тестови$", "✎ $1 tests"], ["^✦ (\\d+) модули$", "✦ $1 modules"], ["^▶ (\\d+) предавања$", "▶ $1 lectures"],
           ["^↻ (\\d+) за повторување$", "↻ $1 to review"], ["^последно учење: (.+)$", "last studied: $1"], ["^(\\d+) / 100 · оценка (\\d+)$", "$1 / 100 · grade $2"],
           ["^симулација · (.+)$", "simulation · $1"], ["^(\\d+) за денес · утре (\\d+) · оваа недела (\\d+) · вкупно (\\d+)$", "$1 for today · tomorrow $2 · this week $3 · total $4"],
           ["^(\\d+) ден$", "$1 day"], ["^(\\d+) дена$", "$1 days"], ["^Кога си учел, решавал задачи и колоквиуми — (.+)\\.$", "When you studied, practised and took midterms — $1."],
           ["^(\\d+) чекори во лекциите$", "$1 steps in the lessons"], ["^(\\d+) наслови во содржината$", "$1 headings in the contents"],
           ["^📄 (.+) стр\\. (\\d+)$", "📄 $1 p. $2"], ["^(.+\\.pdf) стр\\. (\\d+)$", "$1 p. $2"],
           ["^(\\d{4}-\\d\\d-\\d\\d) учење (\\S+) задачи (\\S+)$", "$1 study $2 practice $3"], ["^−([\\d.]+) п\\.$", "−$1 pts"],
           ["^· (\\d+) · книги, скрипти, збирки$", "· $1 · books, scripts, workbooks"], ["^🎙 усно · симулација · (.+)$", "🎙 oral · simulation · $1"],
           ["^Сите материјали за (.+)\\. Содржината и новите лекции се прават од литературата со ★\\.$", "All materials for $1. The contents and new lessons are made from the materials marked ★."],
           ["^Рунда (\\d+)/(\\d+)$", "Round $1/$2"], ["^💡 Навестување: од „(.+)“$", "💡 Hint: from “$1”"]],
}
MONTHS = {"mk": "Јануари Февруари Март Април Мај Јуни Јули Август Септември Октомври Ноември Декември",
          "en": "January February March April May June July August September October November December",
          "sq": "Janar Shkurt Mars Prill Maj Qershor Korrik Gusht Shtator Tetor Nëntor Dhjetor",
          "sr": "Јануар Фебруар Март Април Мај Јун Јул Август Септембар Октобар Новембар Децембар",
          "bs": "Januar Februar Mart April Maj Juni Juli August Septembar Oktobar Novembar Decembar",
          "tr": "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık"}

# Истите шаблони на другите јазици: (en шаблон) → превод
PAT_TR = {
    "sq": {"$1 of $2 mastered": "$1 nga $2 të zotëruara", "LESSON $1": "MËSIMI $1", "p. $1": "f. $1", "· p. $1": "· f. $1",
           "Mistakes: $1%": "Përqindja e gabimeve: $1%",
           "Lesson $1 · $2 · step $3/$4": "Mësimi $1 · $2 · hapi $3/$4", "🎯 came up $1×": "🎯 ka rënë $1×", "Lecture $1": "Ligjërata $1",
           "🧠 Background notes ($1)": "🧠 Shënime në sfond ($1)", "today · study $1 · practice $2": "sot · mësim $1 · ushtrime $2",
           "Primary · grade $1": "Fillore · klasa $1", "Secondary · year $1": "E mesme · viti $1", "Round $1/$2": "Raundi $1/$2", "$1 points": "$1 pikë",
           "$1 letters": "$1 shkronja", "The word was: $1": "Fjala ishte: $1", "Got it in $1/6.": "E gjete me $1/6.", "Step $1/$2 · p. $3": "Hapi $1/$2 · f. $3",
           "Step $1/$2": "Hapi $1/$2", "▶ Class · Lesson $1: $2": "▶ Ora · Mësimi $1: $2", "Class: $1": "Ora: $1",
           "All answers from the materials ($1)": "Të gjitha përgjigjet nga materialet ($1)", "End: $1 points · 🏆 new record": "Fund: $1 pikë · 🏆 rekord i ri",
           "End: $1 points · record $2": "Fund: $1 pikë · rekordi $2", "$1h $2m": "$1h $2m", "$1m": "$1m", "$1 for today": "$1 për sot",
           "came up ×$1": "ka rënë ×$1", "$1% mastered": "$1% e zotëruar", "$1 of $2 steps": "$1 nga $2 hapa", "$1 weak cards": "$1 karta të dobëta",
           "1 weak card": "1 kartë e dobët", "studied $1 days ago": "mësuar para $1 ditësh", "goal $1 a week": "qëllimi $1 në javë", "$1 min": "$1 min",
           "Review: $1 cards": "Përsëritje: $1 karta", "☰ $1 lessons": "☰ $1 mësime", "✎ $1 midterms": "✎ $1 kolokiume", "✎ $1 tests": "✎ $1 teste",
           "✦ $1 modules": "✦ $1 module", "▶ $1 lectures": "▶ $1 ligjërata", "↻ $1 to review": "↻ $1 për përsëritje", "last studied: $1": "mësuar së fundi: $1",
           "$1 / 100 · grade $2": "$1 / 100 · nota $2", "simulation · $1": "simulim · $1",
           "$1 for today · tomorrow $2 · this week $3 · total $4": "$1 për sot · nesër $2 · këtë javë $3 · gjithsej $4", "$1 day": "$1 ditë", "$1 days": "$1 ditë",
           "When you studied, practised and took midterms — $1.": "Kur ke mësuar, ushtruar dhe dhënë kolokiume — $1.",
           "$1 steps in the lessons": "$1 hapa në mësime", "$1 headings in the contents": "$1 tituj në përmbajtje", "💡 Hint: from “$1”": "💡 Ndihmë: nga “$1”"},
    "sr": {"$1 of $2 mastered": "$1 од $2 савладано", "LESSON $1": "ЛЕКЦИЈА $1", "p. $1": "стр. $1", "· p. $1": "· стр. $1",
           "Mistakes: $1%": "Проценат грешака: $1%",
           "Lesson $1 · $2 · step $3/$4": "Лекција $1 · $2 · корак $3/$4", "🎯 came up $1×": "🎯 падало $1×", "Lecture $1": "Предавање $1",
           "🧠 Background notes ($1)": "🧠 Позадинске белешке ($1)", "today · study $1 · practice $2": "данас · учење $1 · задаци $2",
           "Primary · grade $1": "Основна · $1. разред", "Secondary · year $1": "Средња · $1 година", "Round $1/$2": "Рунда $1/$2", "$1 points": "$1 поена",
           "$1 letters": "$1 слова", "The word was: $1": "Реч је била: $1", "Got it in $1/6.": "Погођено из $1/6.", "Step $1/$2 · p. $3": "Корак $1/$2 · стр. $3",
           "Step $1/$2": "Корак $1/$2", "▶ Class · Lesson $1: $2": "▶ Час · Лекција $1: $2", "Class: $1": "Час: $1",
           "All answers from the materials ($1)": "Сви одговори из материјала ($1)", "End: $1 points · 🏆 new record": "Крај: $1 поена · 🏆 нови рекорд",
           "End: $1 points · record $2": "Крај: $1 поена · рекорд $2", "$1h $2m": "$1ч $2м", "$1m": "$1м", "$1 for today": "$1 за данас",
           "came up ×$1": "падало ×$1", "$1% mastered": "$1% савладано", "$1 of $2 steps": "$1 од $2 корака", "$1 weak cards": "$1 слабих картица",
           "1 weak card": "1 слаба картица", "studied $1 days ago": "учено пре $1 дана", "goal $1 a week": "циљ $1 недељно", "$1 min": "$1 мин",
           "Review: $1 cards": "Понављање: $1 картица", "☰ $1 lessons": "☰ $1 лекција", "✎ $1 midterms": "✎ $1 колоквијума", "✎ $1 tests": "✎ $1 тестова",
           "✦ $1 modules": "✦ $1 модула", "▶ $1 lectures": "▶ $1 предавања", "↻ $1 to review": "↻ $1 за понављање", "last studied: $1": "последње учење: $1",
           "$1 / 100 · grade $2": "$1 / 100 · оцена $2", "simulation · $1": "симулација · $1",
           "$1 for today · tomorrow $2 · this week $3 · total $4": "$1 за данас · сутра $2 · ове недеље $3 · укупно $4", "$1 day": "$1 дан", "$1 days": "$1 дана",
           "When you studied, practised and took midterms — $1.": "Када си учио, решавао задатке и колоквијуме — $1.",
           "$1 steps in the lessons": "$1 корака у лекцијама", "$1 headings in the contents": "$1 наслова у садржају", "💡 Hint: from “$1”": "💡 Наговештај: из „$1“"},
    "bs": {"$1 of $2 mastered": "$1 od $2 savladano", "LESSON $1": "LEKCIJA $1", "p. $1": "str. $1", "· p. $1": "· str. $1",
           "Mistakes: $1%": "Procenat grešaka: $1%",
           "Lesson $1 · $2 · step $3/$4": "Lekcija $1 · $2 · korak $3/$4", "🎯 came up $1×": "🎯 padalo $1×", "Lecture $1": "Predavanje $1",
           "🧠 Background notes ($1)": "🧠 Pozadinske bilješke ($1)", "today · study $1 · practice $2": "danas · učenje $1 · zadaci $2",
           "Primary · grade $1": "Osnovna · $1. razred", "Secondary · year $1": "Srednja · $1 godina", "Round $1/$2": "Runda $1/$2", "$1 points": "$1 bodova",
           "$1 letters": "$1 slova", "The word was: $1": "Riječ je bila: $1", "Got it in $1/6.": "Pogođeno iz $1/6.", "Step $1/$2 · p. $3": "Korak $1/$2 · str. $3",
           "Step $1/$2": "Korak $1/$2", "▶ Class · Lesson $1: $2": "▶ Čas · Lekcija $1: $2", "Class: $1": "Čas: $1",
           "All answers from the materials ($1)": "Svi odgovori iz materijala ($1)", "End: $1 points · 🏆 new record": "Kraj: $1 bodova · 🏆 novi rekord",
           "End: $1 points · record $2": "Kraj: $1 bodova · rekord $2", "$1h $2m": "$1h $2m", "$1m": "$1m", "$1 for today": "$1 za danas",
           "came up ×$1": "padalo ×$1", "$1% mastered": "$1% savladano", "$1 of $2 steps": "$1 od $2 koraka", "$1 weak cards": "$1 slabih kartica",
           "1 weak card": "1 slaba kartica", "studied $1 days ago": "učeno prije $1 dana", "goal $1 a week": "cilj $1 sedmično", "$1 min": "$1 min",
           "Review: $1 cards": "Ponavljanje: $1 kartica", "☰ $1 lessons": "☰ $1 lekcija", "✎ $1 midterms": "✎ $1 kolokvija", "✎ $1 tests": "✎ $1 testova",
           "✦ $1 modules": "✦ $1 modula", "▶ $1 lectures": "▶ $1 predavanja", "↻ $1 to review": "↻ $1 za ponavljanje", "last studied: $1": "posljednje učenje: $1",
           "$1 / 100 · grade $2": "$1 / 100 · ocjena $2", "simulation · $1": "simulacija · $1",
           "$1 for today · tomorrow $2 · this week $3 · total $4": "$1 za danas · sutra $2 · ove sedmice $3 · ukupno $4", "$1 day": "$1 dan", "$1 days": "$1 dana",
           "When you studied, practised and took midterms — $1.": "Kada si učio, rješavao zadatke i kolokvije — $1.",
           "$1 steps in the lessons": "$1 koraka u lekcijama", "$1 headings in the contents": "$1 naslova u sadržaju", "💡 Hint: from “$1”": "💡 Nagovještaj: iz „$1“"},
    "tr": {"$1 of $2 mastered": "$2 adımdan $1 öğrenildi", "LESSON $1": "DERS $1", "p. $1": "s. $1", "· p. $1": "· s. $1",
           "Mistakes: $1%": "Hata oranı: %$1",
           "Lesson $1 · $2 · step $3/$4": "Ders $1 · $2 · adım $3/$4", "🎯 came up $1×": "🎯 $1× çıktı", "Lecture $1": "Ders videosu $1",
           "🧠 Background notes ($1)": "🧠 Arka plan notları ($1)", "today · study $1 · practice $2": "bugün · çalışma $1 · alıştırma $2",
           "Primary · grade $1": "İlkokul · $1. sınıf", "Secondary · year $1": "Lise · $1. yıl", "Round $1/$2": "Tur $1/$2", "$1 points": "$1 puan",
           "$1 letters": "$1 harf", "The word was: $1": "Kelime: $1", "Got it in $1/6.": "$1/6 denemede bildin.", "Step $1/$2 · p. $3": "Adım $1/$2 · s. $3",
           "Step $1/$2": "Adım $1/$2", "▶ Class · Lesson $1: $2": "▶ Ders · $1: $2", "Class: $1": "Ders: $1",
           "All answers from the materials ($1)": "Materyallerdeki tüm cevaplar ($1)", "End: $1 points · 🏆 new record": "Son: $1 puan · 🏆 yeni rekor",
           "End: $1 points · record $2": "Son: $1 puan · rekor $2", "$1h $2m": "$1sa $2dk", "$1m": "$1dk", "$1 for today": "bugün için $1",
           "came up ×$1": "×$1 çıktı", "$1% mastered": "%$1 öğrenildi", "$1 of $2 steps": "$2 adımdan $1", "$1 weak cards": "$1 zayıf kart",
           "1 weak card": "1 zayıf kart", "studied $1 days ago": "$1 gün önce çalışıldı", "goal $1 a week": "haftalık hedef $1", "$1 min": "$1 dk",
           "Review: $1 cards": "Tekrar: $1 kart", "☰ $1 lessons": "☰ $1 ders", "✎ $1 midterms": "✎ $1 ara sınav", "✎ $1 tests": "✎ $1 test",
           "✦ $1 modules": "✦ $1 modül", "▶ $1 lectures": "▶ $1 video", "↻ $1 to review": "↻ $1 tekrar", "last studied: $1": "son çalışma: $1",
           "$1 / 100 · grade $2": "$1 / 100 · not $2", "simulation · $1": "simülasyon · $1",
           "$1 for today · tomorrow $2 · this week $3 · total $4": "bugün $1 · yarın $2 · bu hafta $3 · toplam $4", "$1 day": "$1 gün", "$1 days": "$1 gün",
           "When you studied, practised and took midterms — $1.": "Çalıştığın, alıştırma ve sınav yaptığın zamanlar — $1.",
           "$1 steps in the lessons": "derslerde $1 adım", "$1 headings in the contents": "içindekilerde $1 başlık", "💡 Hint: from “$1”": "💡 İpucu: “$1”"},
}

_ADD2 = {"sq": {"exams $1 · materials $2": "provime $1 · materiale $2", "tests $1 · materials $2": "teste $1 · materiale $2"},
         "sr": {"exams $1 · materials $2": "испити $1 · материјали $2", "tests $1 · materials $2": "тестови $1 · материјали $2"},
         "bs": {"exams $1 · materials $2": "ispiti $1 · materijali $2", "tests $1 · materials $2": "testovi $1 · materijali $2"},
         "tr": {"exams $1 · materials $2": "sınavlar $1 · materyaller $2", "tests $1 · materials $2": "testler $1 · materyaller $2"}}
for _l, _d in _ADD2.items():
    PAT_TR[_l].update(_d)
for _l, _d in {'sq': {'📄 $1 p. $2': '📄 $1 f. $2', '$1 p. $2': '$1 f. $2', '$1 study $2 practice $3': '$1 mësim $2 ushtrime $3', '−$1 pts': '−$1 pikë', '· $1 · books, scripts, workbooks': '· $1 · libra, skripta, përmbledhje', '🎙 oral · simulation · $1': '🎙 me gojë · simulim · $1', 'All materials for $1. The contents and new lessons are made from the materials marked ★.': 'Të gjitha materialet për $1. Përmbajtja dhe mësimet e reja bëhen nga literatura me ★.'}, 'sr': {'📄 $1 p. $2': '📄 $1 стр. $2', '$1 p. $2': '$1 стр. $2', '$1 study $2 practice $3': '$1 учење $2 задаци $3', '−$1 pts': '−$1 п.', '· $1 · books, scripts, workbooks': '· $1 · књиге, скрипте, збирке', '🎙 oral · simulation · $1': '🎙 усмено · симулација · $1', 'All materials for $1. The contents and new lessons are made from the materials marked ★.': 'Сви материјали за $1. Садржај и нове лекције праве се од литературе са ★.'}, 'bs': {'📄 $1 p. $2': '📄 $1 str. $2', '$1 p. $2': '$1 str. $2', '$1 study $2 practice $3': '$1 učenje $2 zadaci $3', '−$1 pts': '−$1 b.', '· $1 · books, scripts, workbooks': '· $1 · knjige, skripte, zbirke', '🎙 oral · simulation · $1': '🎙 usmeno · simulacija · $1', 'All materials for $1. The contents and new lessons are made from the materials marked ★.': 'Svi materijali za $1. Sadržaj i nove lekcije prave se od literature sa ★.'}, 'tr': {'📄 $1 p. $2': '📄 $1 s. $2', '$1 p. $2': '$1 s. $2', '$1 study $2 practice $3': '$1 çalışma $2 alıştırma $3', '−$1 pts': '−$1 puan', '· $1 · books, scripts, workbooks': '· $1 · kitaplar, notlar, soru kitapları', '🎙 oral · simulation · $1': '🎙 sözlü · simülasyon · $1', 'All materials for $1. The contents and new lessons are made from the materials marked ★.': '$1 için tüm materyaller. İçindekiler ve yeni dersler ★ işaretli kaynaklardan hazırlanır.'}}.items():
    PAT_TR[_l].update(_d)

# Нацрт: влашки (армански) и ромски — само главните натписи.
DRAFT = {
    "rup": {"Продолжи со учење": "Tora nvets", "Лекции": "Lecții", "Содржина": "Cuprinsu", "Литература": "Literaturã", "Претходни Прашања": "Cadi la exam",
            "Предавања": "Prelegeri", "Повторување": "Repetari", "Колоквиум": "Colocviu", "Тест": "Test", "Анализа": "Analizã", "Распоред": "Program",
            "Прашај ВИ": "Zburari", "Игри": "Gioaci", "Поставки": "Setãri", "Учам": "Nvets", "Задачи": "Exerțiți", "Пауза": "Pauzã",
            "Следно →": "Ma nãinte →", "← Назад": "← Nãpoi", "Совладано": "Nvițat", "✨ Направи лекција": "✨ Fã lecție", "Нема активна лекција": "Nu ari lecție activã",
            "▶ Час": "▶ Orã", "Играј": "Gioacã", "🌐 Јазик": "🌐 Limbã", "♿ Пристапност": "♿ Accesibilitate", "Глас": "Boatse", "Брзина": "Agonjie",
            "Отвори": "Dișcl'ide", "Затвори": "Ncl'ide", "Пушти": "Ascultã", "Паузирај": "Pauzã", "Крај на часот": "Bitisi ora", "← Игри": "← Gioaci",
            "Нов збор": "Zbor nou", "Провери": "Verificã", "Одговори": "Apãndãsã", "Нова игра": "Gioc nou", "Тема:": "Tema:", "Колку го знаеш?": "Cât u știi?",
            "Знаев": "Știam", "Делумно": "Ma puțãn", "Накратко": "Pi scurtu", "Поврзано": "Ligat", "Нов разговор": "Zburari nauã", "Прати ↵": "Pitreați ↵",
            "Факултет": "Facultate", "Основно": "Școalã primarã", "Средно": "Liceu", "Архива": "Arhivã"},
    "rom": {"Продолжи со учење": "Akana sikljovav", "Лекции": "Lekcie", "Содржина": "Andrutnipe", "Литература": "Literatura", "Претходни Прашања": "Perel ko ispiti",
            "Предавања": "Predavanja", "Повторување": "Palsikljovipe", "Колоквиум": "Kolokvium", "Тест": "Testo", "Анализа": "Analiza", "Распоред": "Raspored",
            "Прашај ВИ": "Vakeripe", "Игри": "Khelja", "Поставки": "Thovipa", "Учам": "Sikljovav", "Задачи": "Buća", "Пауза": "Pauza",
            "Следно →": "Pal oda →", "← Назад": "← Palpale", "Совладано": "Sikljilem", "✨ Направи лекција": "✨ Ker lekcija", "Нема активна лекција": "Nane aktivno lekcija",
            "▶ Час": "▶ Časo", "Играј": "Khel", "🌐 Јазик": "🌐 Čhib", "♿ Пристапност": "♿ Resipe", "Глас": "Glaso", "Брзина": "Sigipe",
            "Отвори": "Phrav", "Затвори": "Phand", "Пушти": "Mek", "Паузирај": "Pauza", "Крај на часот": "Agor e časoske", "← Игри": "← Khelja",
            "Нов збор": "Nevo lav", "Провери": "Dikh", "Одговори": "Phen o palpalipe", "Нова игра": "Nevo khelipe", "Тема:": "Tema:", "Колку го знаеш?": "Sode džane les?",
            "Знаев": "Džanglem", "Делумно": "Kotor", "Накратко": "Kratkone", "Поврзано": "Phandlo", "Нов разговор": "Nevo vakeripe", "Прати ↵": "Bičhal ↵",
            "Факултет": "Fakulteti", "Основно": "Fundosko škola", "Средно": "Maškarutni škola", "Архива": "Arhiva"},
}

LATIN = {"en", "sq", "bs", "tr", "rup", "rom"}

# Истиот натпис за училиште (тест наместо испит): ист превод.
ALIASES = {
    "паѓал на тестовите и се спомнува во материјалите. Хардкор — за тие што учат за да знаат, не само за да положат.":
        "паѓал на испитите и се спомнува во материјалите. Хардкор — за тие што учат за да знаат, не само за да положат.",
    "паѓал на тестовите и се спомнува во материјалите, толку помалку поени. Целта е":
        "паѓал на испитите и се спомнува во материјалите, толку помалку поени. Целта е",
    "Помалку е подобро. 0 = одговор што речиси никогаш не паѓал на тест, а е точен — тоа значи дека го знаеш материјалот, не само тоа што паѓа.":
        "Помалку е подобро. 0 = одговор што речиси никогаш не паѓал на испит, а е точен — тоа значи дека го знаеш материјалот, не само тоа што паѓа.",
    "Грешки од тестовите": "Грешки од тестовите",
}


def build():
    out = {"pats": {}}
    langs = ["en", "sq", "sr", "bs", "tr"]
    dicts = {l: {} for l in langs}
    for line in ROWS.strip().splitlines():
        parts = line.split("|")
        assert len(parts) == 6, line
        mk, rest = parts[0], parts[1:]
        for l, t in zip(langs, rest):
            if t and t != mk:
                dicts[l][mk] = t
    for l in langs:
        for new, old in ALIASES.items():
            if old in dicts[l] and new not in dicts[l]:
                dicts[l][new] = dicts[l][old]
    en_pats = PATS["en"]
    for l in langs:
        pats = en_pats if l == "en" else [[r, PAT_TR[l].get(t, t)] for r, t in en_pats]
        mk_m, l_m = MONTHS["mk"].split(), MONTHS[l].split()
        pats = pats + [[f"^{a} (\\d{{4}})$", f"{b} $1"] for a, b in zip(mk_m, l_m)]
        out["pats"][l] = pats
        out[l] = {"latin": l in LATIN, "dict": dicts[l]}
    for l, d in DRAFT.items():
        out[l] = {"latin": True, "draft": True, "dict": d}
        out["pats"][l] = []
    path = Path(__file__).resolve().parent.parent / "backend" / "web" / "i18n.json"
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(path, {l: len(out[l]["dict"]) for l in langs + list(DRAFT)})


if __name__ == "__main__":
    build()
