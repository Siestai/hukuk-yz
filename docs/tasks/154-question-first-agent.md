# Görev 154: Ajan soruyu cevaplar, konu şablonunu değil (#154)

Durum: spec (2026-12-05). Sahip: Themis (Claude Code çalıştırır). Onay: Orhan (05.12.2026: dört çözüm yönü; merge ve deploy ayrıca onaylanır).
Bağlam: #154 ve yorumu, ortak geri bildirimi (05.12.2026, KB `eval/ibrahim-test-seti-taslak.md`), `docs/tasks/26-question-type-retrieval-answer.md`, AGENTS.md md.4, md.25, md.29.
Skill'ler: `task-pr-hygiene`, `frontend-ui` (yalnız web değişirse).

## Sorun (kanıt: canlı sohbetler 02.12 ve 05.12, kod `main` 0ac97af)

| Görülen | Kök neden |
|---|---|
| "3.4.2006 da işe başlayan kişi ... hangi şartlarda" sorusuna fesih tarihi ve çalışma süresi soruldu; "2 yıl" cevabıyla ajan "2 yıllık hizmet şartı karşılamıyor" dedi | Soruda tam tarih tek başına olay işareti (`classify.py` `_CASE["date"]`, `classify()` içinde kod kararı); olay olunca şablonun kritik olguları sorulur (`facts.critical_unknown`), soru ne sorarsa sorsun |
| Elden ücret + teşvik sorusu idari para cezası şablonuna düştü, ceza türü ve alt bent soruldu | Giriş talimatı "kapsamı soruya en yakın konuyu seç" der (`prompts.INTAKE_INSTRUCTIONS`); şablonsuz yol yalnız `genel` yedeği, onun da kritik olguları var |
| Tutanak saatinden önce verilen işe giriş bildirgesine "iki asgari ücret" denildi | Olgu seçeneği şablondan (fiil = denetim tespiti); 2020/8 m.8.2.1 / 8.2.2 şablonun `must_read`'inde yok, tutanak anı ile bildirge anı karşılaştırılmıyor |
| 2006 girişli kıdem sorusunda 9000 gün kuralı yazıldı (03.12), Geçici m.9 okunmadı ya da atıf almadı | Zorunlu kaynak yalnız şablondan (`plan.make_plan`), sorunun verdiği tarih kaynak seçmiyor |
| Aynı sohbette kıdem sorusundan sonra sorulan ceza sorusu kıdem olgularıyla geldi | Önceki turların olguları anahtar üstünden yeni konuya taşınır (`facts.build_facts`), kişisel olgu varsa yeni soru kod tarafından olay sayılır (`classify()` `personal_facts`) |
| "Olay tarihi 01.12.2026" devam mesajından sonra statü soruldu, cevap "Doğrulanmış kaynakla cevap verilemedi" | Devam mesajı yeni soru gibi işlenir: tarih olay yapar, `genel` şablonun kritik statü olgusu sorulur, asıl soru (çıraklık farkı) kaybolur |
| Cevap "17. maddenin II numaralı bendi dışındaki işveren feshi" diye kanun göndermesini kopyaladı | Taslak talimatında hukukçu terimi kuralı yok |

## Kapsam (üç PR, sırayla; her biri öncekinin üstünde)

### 154a: soru analizi akışı yönetir
0. Ölçüm seti (Themis, koddan önce yazıldı; 154a'nın ilk commit'i): `eval/cases/IB-008..IB-011` (ortağın 05.12 soruları T1-T4; T5 = IB-003, kanun göndermesi kopyası `must_not`), `eval/question_types.yaml` QT-098..QT-101, `eval/question_first.yaml` (5 IB + 14 QF vakası; 4'ü çok turlu). Uygulayıcı beklentileri değiştirmez; yalnız şablon test tablolarını (`test_topics.py`) yeni vakalara uyarlar.
1. Giriş adımı (aynı tek hızlı model çağrısı, ek çağrı yok) önce soruyu çözümler: sorulan yön (`asked_aspects`'e `karsilastirma` eklenir), kapsam (`genel`: kuralı / hak kazanma koşullarını sorar; `somut`: verilen olayın sonucunu sorar), soruda verilen olgular, sohbetle ilişki (`yeni` | `devam`), şablona uyum (konu ancak kapsamı sorulan konuyu kapsıyorsa seçilir; değilse şablonsuz yol). "En yakın konuyu seç" kalkar.
2. Tür: tam tarih tek başına olay işareti değildir (iz olur). Giriş, ilk sigortalılık, statü değişikliği gibi kapsam tarihleri soruyu olay yapmaz. Genel şart sorusu (`genel` kapsam) `bilgi` olur: hiçbir olgu sorulmaz. Kod katmanının kararları yine önce gelir; olay → bilgi hatası kod tarafından yapılmaz (26b kuralı).
3. Sorulacak olgu: yalnız (a) somut soruda, (b) sorulan yönün sonucunu değiştiren, (c) mesajda ve devam eden sohbette verilmemiş olgu. Şablonun kritik olguları üst sınırdır; analiz listeden çıkarır, ekleyemez. Şablon olgusuna yön bilgisi (`affects`) veri olarak eklenebilir; kural bütün şablonlarda aynıdır. Sorulmayan ama sonucu değiştiren olgu cevapta dal olarak yazılır (missing_info).
4. Şablonsuz yol: konu yoksa şablon olgusu sorulmaz; plan soru + model sorgularıyla serbest arar, cevap dallarla yazılır.
5. Sohbet: `yeni` soruda önceki turların olguları ne modele verilir ne taşınır ne de türü etkiler. Yalnız olgu veren `devam` mesajında cevaplanan soru önceki sorudur (olgu eklenmiş hali); tür önceki turunki kalır, yeni tarih yalnız uygulanacak tarih olur.
6. Ölçüm araçları: `agent.eval` çok turlu vakaları (`eval/question_first.yaml`, `turns`) koşar; `asks`, `must_not_ask`, `must_contain`, `no_fallback` puanlanır; `agent.eval_types --asks` giriş katmanını (gerçek model ya da kayıtlı çıktı) koşup tür, konu ve sorulacak olguları raporlar.
7. Testler: `test_classify.py` (tarih tek başına karar vermez, `eval/question_types.yaml` tablo testi), `test_facts.py` / `test_graph.py` (genel şart sorusunda soru yok, devam mesajı, yeni soruda olgu taşınmaz, şablonsuz yol, karşı vaka hâlâ sorar), `eval/tests`.
8. Kabul (çevrimdışı): ruff, mypy, pytest, CI yeşil. Kod katmanı 97 soruda karar verdiğinde doğruluk %100, olay → bilgi 0, karar oranı ≥ %55. Sahte modelle `question_first.yaml` vakalarının kod yolu: `asks: none` turlarında soru 0.
9. Kabul (canlı, Themis ölçer, giriş katmanı gerçek modelle): `question_first.yaml` ve ayrı tutulan setin `asks: none` turlarında sorulan olgu 0; `must_not_ask` ihlali 0; tür doğruluğu ≥ %90. 97 soruluk set: bilgi etiketli sorularda soru sorulan 0; tür doğruluğu ve olay → bilgi sayısı tabandan kötü değil. Görev 26'nın ayrı 40 sorusu: tür ≥ %95, olay → bilgi ≤ 2 (26b canlı).

### 154b: sorudan gelen kaynaklar, şablon kontrol listesi, hukukçu dili
1. Zorunlu kaynak sorudan da gelir: (a) giriş adımı sorunun belirleyici hükümlerini künye olarak adlandırabilir (en çok 3); KB'de çözülen okunur, çözülmeyen yalnız ize yazılır, hiçbiri uydurma atıf olmaz (md.25). (b) Şablon `must_read` öğesi soruda yazan tarihe bağlanabilir (ör. ilk sigortalılık / işe giriş 8.9.1999 ile 30.4.2008 arası: 5510 Geçici m.9); kural veri olarak şablonda, mekanizma geneldir.
2. Şablon kontrol listesidir: konu uyuyorsa zorunlu kaynakları, dalları ve tuzakları kullanılır; soruları sürmez. `idari_para_cezasi`: işe giriş bildirgesi dalında 2020/8 m.8.2.1 ve m.8.2.2 okunur ve atıf alır; tuzak: tutanağın tarih ve saati ile bildirgenin verildiği an karşılaştırılır, tutanaktan önce verilen kendiliğinden sayılır (m.102/2 indirimi, 2020/8 m.3.1).
3. Hukukçu dili: taslak kanunun göndermesini kopyalamaz, hukukçunun terimini yazar (haklı fesih, haksız fesih, kendiliğinden verilme ...); terim listesi veri dosyasıdır, alıntılar birebir kalır. Kapı: başlık ve maddelerde kanun göndermesi kalıbı ("numaralı bendi dışındaki" gibi) bir düzeltme turu ister.
4. Testler: `test_plan.py` (tarihe bağlı kaynak, adlandırılan künye çözülür / çözülmez), `test_topics.py`, `test_gate.py`, `test_prompts.py`.
5. Kabul (canlı, geçici kullanıcı, IB vakaları ikişer): IB-009 Geçici m.9 atfı 2/2, 9000 / 7200 gün 0/2; IB-008 2020/8 m.8.2.1 atfı ve bir asgari ücret 2/2; IB-011 Geçici m.112 atfı 2/2, ceza şablonu sorusu 0/2; IB-003 ve IB-010 kanun göndermesi kopyası 0/4; beş IB vakasında soru 0/10. QF-004, QF-006, QF-007, QF-008: atıf ≥ 3/4. Ayrı set QH-001, QH-003, QH-004: atıf ≥ 2/3. Kanun R@5 ≥ 0,583, gruplu R@10 ≥ 0,453 (27e canlı; arama değişmezse ölçülmez). Cevap başına ortanca maliyet ve süre tabanın en çok %30 üstünde.

### 154c: somut olayda hesap
1. Soru giriş tarihi ve gün sayısı verip hak kazanmayı sorarsa kod hesaplar: eksik gün = eşik - verilen gün; en erken tarih (kesintisiz ve ayda 30 gün bildirim varsayımı cevapta yazılır); "en az 1 yıl kıdem koşuluyla" gibi koşul dal olarak yazılır. Eşikler model tarafından okunan alıntıdan yapılandırılmış alınır, sayı alıntıda birebir geçmezse hesap yapılmaz; aritmetik yalnız kodda (md.29). Hesap sonucu ize ve cevaba aynı değerle girer; kapı farklı sayıyı reddeder.
2. Kabul (canlı): QF-005 x2 ve QH-002 x2: eksik gün ve en erken tarih 4/4, soru 0/4, Geçici m.9 atfı 4/4.

## Ölçüm sırası ve bütçe
- Taban (kod değişmeden, canlı `main`): beş IB vakası + QF-005, QF-008, QF-011, QF-014 sohbetleri; giriş katmanı bütün setlerde. Sonra her PR canlıya çıkınca kendi kabulü; PR'lar birlikte merge edilirse kabul bir kez, birlikte ölçülür.
- Canlı sohbetler geçici kullanıcıyla, eşzamanlı en çok 3; harcama defterde (`task24-budget`). Ayrı tutulan set (KB `eval/heldout/t154-heldout.yaml`) uygulayıcıya verilmez, görev sonunda depoya eklenir.

## Kapsam dışı
- Hak kazanma koşulu mu usul mü (başvuru, ilişik kesme): bugünkü davranış (usul) kalır, uzman kararı.
- Ceza tutarının TL olarak yazılması, low bant onayları (5510 m.81, 506 m.60), 5510 / 7566 onayı, yeni konu şablonu.

## Notlar Claude Code için
- Tek soruya özel kod yok: soru metni, konuya özel eş anlamlı tablosu, vaka kimliği kodda geçmez. Şablon içeriği veri olarak şablonda durur, bütün şablonlar aynı kuraldan geçer.
- Eval beklentisini kodu geçirmek için değiştirme; beklenti yanlışsa kanıtla, PR'a yaz. Eşik gevşetilmez.
- Kullanıcının sözleri loga ve ize girmez (KVKK md.31); yalnız sayaç, sabit kod, künye.
- `data/`, `.env`, canlı sistem ve KB'deki `eval/heldout/` okunmaz.
