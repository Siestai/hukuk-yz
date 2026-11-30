# Görev 26: Soru sınıflaması, şablondan bağımsız arama ve cevap yazımı (genel çözümler)

Durum: spec (2026-11-30). Sahip: Themis (Claude Code çalıştırır). Onay: Orhan (2026-11-30: "bulguları specific olaya göre değil, genel çözüm bulacak şekilde").
Bağlam: `analiz/2026-11-30-ibrahim-sorulari-dogrulama.md` ve `analiz/2026-11-30-t26-genel-cozum-plani.md` (KB), #133, `docs/tasks/25-search-read-stage-1b.md`, `docs/tasks/24-kb-stage-1.md`, AGENTS.md md.4, md.15-16, md.25, md.28.
Skill'ler: `task-pr-hygiene`, `frontend-ui` (26b, 26d).

## Hedef

Canlı doğrulamada (30.11) altı sorunun hepsi cevap aldı, ama dört genel hata sınıfı görüldü. Bu görev sınıfları kapatır; hiçbir düzeltme tek bir soruya özel yazılmaz.

| Sınıf | Görülen | Ölçüm (bugün) |
|---|---|---|
| A. Soru sınıflanmadan tek akışa giriyor | Bilgi sorusu olay gibi sunuluyor: kart, "Bilinmiyor" rozetleri, "Koşullu cevap", hesap kutusu | 6/6 cevapta; kod deseni 27 sorunun 4'ünü tanıyor |
| B. Arama soru diline ve şablona bağımlı | "ihbar" 4857 m.17'yi, "emeklilik ... 4a sonra 4c" belirleyici kaynakları bulamıyor | m.17 kanun listesinde ilk 25'te yok; 2018/38 K3-2 ilk 40'ta yok |
| C. Şablon kapsamı denetlenmiyor, dal yok, giriş adımı kararsız | Gereken madde şablonda yok; yaşlılık sorusunda ölüm kaynakları okunuyor; soruda yazan olgu yeniden soruluyor | 13 şablonun 1'i dala göre okuyor; IB-001 5 koşuda 3 gereksiz soru |
| D. Cevap sorulan yönü ayırmıyor | Usul adımı (sevk onayı, başvuru) hak kazanma koşulu gibi; okunan madde (m.11) cevaba girmiyor; birden fazla sigortalılık halinde statü tespiti yok | IB-001 4/5; işyeri bildirgesi 2/2 süresiz |

## Kapsam (dört PR, sırayla merge)

### 26a: ölçüm seti ve şablon denetimi (davranış değişikliği yok)

1. `eval/question_types.yaml`: en az 80 etiketli soru (`id`, `question`, `type`: `bilgi` | `olay`, `domain`: `is_hukuku` | `sosyal_guvenlik` | `karma`, `source`). Kaynak: `eval/cases/*.yaml` soruları, KB soru bankası, 30.11 doğrulamasının altı sorusu, her biri için en az bir farklı yazılış ve karşı vakalar (aynı konunun olay hali). En az 30 olay, en az 40 bilgi, en az 20 sosyal güvenlik. Etiket kuralı (#133): soruda belirli bir kişinin olgusu (tarih, süre, tutar, yaşanmış olay, birinci tekil ya da iyelikli anlatım) yoksa bilgi; statü, işveren türü, hak adı gibi kapsam sözcükleri soruyu olay yapmaz.
2. Tür ölçüm komutu `python -m agent.eval_types [--file ...] [--llm] [--json PATH]`: sınıflayıcıyı set üzerinde koşar; karışıklık tablosu, doğruluk, yön bazında hata (olay → bilgi, bilgi → olay), alan doğruluğu. `--llm` olmadan yalnız kod katmanı (model çağrısı yok). 26a'da bugünkü `facts.is_rule_question` deseni taban olarak raporlanır.
3. Yeni vakalar `eval/cases/`: IB-003 (kıdem koşulları), IB-004 ve IB-005 (ihbar, iki yazılış), IB-006 (işyeri bildirgesi vermeme cezası), IB-007 (karşı vaka: "3 yıl çalışan işçiyi 10.10.2026'da bildirimsiz çıkardım, ihbar tazminatı ne kadar"). Vaka şemasına isteğe bağlı alanlar: `expected.question_type`, `expected.domain`, `expected.must_read` (okunanlar arasında olmalı), `expected.asks` (`none` | `some`). `eval/score.py` bunları ölçer (girdi yoksa `None`); mevcut metrikler ve eşikler değişmez. Teyitsiz Yargıtay künyesi `must_cite`'a girmez (`eval/candidates/unverified-decisions.yaml` kuralı).
4. `eval/retrieval/questions.json`: en az 14 yeni soru (altı soru, IB-001'in belirleyici kaynakları, farklı yazılışlar); 1475 m.14 artık beklenti olabilir. README güncellenir.
5. `eval/kb_manifest.json`: canlı KB'deki güncel kanun maddesi ve genelge bölümü künyeleri ve bantları (Themis üretir, PR'a dosya olarak verilir; kişisel veri içermez). Yenileme komutu README'de.
6. Şablon denetim testleri (`services/agent/tests/test_topics.py`, bütün şablonlar):
   - her `must_read` ve `basis` künyesi manifestte var ve okunabilir bantta (approved, high, medium); değilse şablonun `not_read` listesinde gerekçesiyle yazılı (yeni isteğe bağlı şablon alanı: `not_read: [{ref, reason}]`);
   - şablonun `description`, `traps` ve soru `why` metinlerinde geçen her künye `must_read`, `basis` ya da `not_read` içinde;
   - bulgular testi kırmadan önce düzeltilir ya da `not_read`'e gerekçeyle yazılır; hukuki içerik eklemek gerekiyorsa (yeni madde) 26c'ye bırakılır ve PR açıklamasında listelenir.
7. Kabul: ruff, mypy, pytest yeşil. `eval/results/2026-11-30-t26a-baseline.md`: bugünkü desenin tür doğruluğu (beklenti: bilgi sorularının çoğu kaçıyor), denetim bulguları listesi. Canlı arama tabanı (yeni sorular, tür içi R@5 / R@10) merge sonrası Themis tarafından eklenir.

### 26b: soru sınıflaması akışı yönetir (#133)

1. **Sözleşme (`hukuk_models.chat`):** `QuestionType = Literal["bilgi", "olay"]`, `LawDomain = Literal["is_hukuku", "sosyal_guvenlik", "karma"]`. `FactsEvent` ve kalıcı tur kaydı `question_type` ve `domain` taşır (varsayılan `olay`, alan boş olabilir: eski kayıtlar bozulmaz). `Answer.question_type` (varsayılan `olay`). `AnswerStatus`'a `general` eklenir: bilgi sorusunun cevabı. `general` cevapta: `fact_chips` yalnız kullanıcının verdiği (bilinen) kapsam olgularını taşır, bilinmeyen rozet yoktur; `calculations` boştur; `missing_info` isteğe bağlıdır ve "duruma göre değişenler" anlamındadır; hüküm haritası satırları olaya uygulanmaz (`fact_value` boş, sonuç sütunu gösterilmez). OpenAPI ve üretilen TS tipleri yeniden üretilir, elle düzenlenmez.
2. **Sınıflama (`agent/classify.py`, saf kod + modelin etiketi):**
   - Kesin olay işaretleri: soruda tam tarih; birinci / ikinci tekil ya da iyelikli yaşanmış anlatım ("çıkardım", "işe başladım", "işçimiz", "müvekkil", "babam"); kişiye bağlı sayı + birim ("4 yıldır çalıştığım", "250 günüm"); önceki turlardan bilinen kişisel olgu.
   - Kesin bilgi işaretleri: kesin olay işareti yokken genel soru kalıbı ("koşulları / şartları nelerdir", "nedir", "nasıl hak kazanılır", "hangi hallerde", "kaç gün / hafta", "var mıdır", "... mı" ile biten genel soru).
   - Karar: kesin olay → `olay`; değilse kesin bilgi → `bilgi`; ikisi de yoksa giriş modelinin `question_type` etiketi. Şablonun kapsam olguları (dal seçeneği, statü seçeneği) kişisel olgu sayılmaz.
   - Alan: şablonun `domain` alanı; `genel` şablonda soruda geçen kanun numarası (5510, 506, 1479 ... → sosyal güvenlik; 4857, 1475, 6356, 7036 → iş hukuku; ikisi → karma), yoksa modelin etiketi. Bütün şablonlar (`genel` hariç) `domain` yazar; test bunu zorlar. Kanun → alan eşlemesi `app/decision_domain.py` ile tek kaynaktan gelir (paylaşılan modüle taşınır ya da tutarlılık testi yazılır).
   - `IntakeOutput.asks_rule` yerine `question_type` ve `domain` gelir; `is_rule_question` kaldırılır ya da `classify`'a taşınır (ölü kod kalmaz). İz: `intake` çıktısında `question_type`, `domain`, kararı veren katman (`code_case`, `code_rule`, `model`).
3. **Akış, tür `bilgi` iken:** netleştirme sorusu sorulmaz; olay kartı gösterilmez; karar kotası bugünkü kural sorusu kotasıdır; hüküm haritası satırları kural satırıdır (model olgu değeri ve met / not_met yargısı yazmaz; "dar taslak" kuralı buna göre uyarlanır); taslak `general` durumla yazılır, her bilinmeyen kritik olgu için dal zorunluluğu yoktur; başlık kuralı söyler. Kapı: `general` cevabın başlığında olay çerçevesi ("somut olayda", "bilinmediğinden", "belirlenememektedir" + olgu) varsa taslak bir kez düzeltmeye gider. Durum notu: "Genel kural açıklamasıdır; somut olayda sonuç olgulara göre değişir." md.25 kapısı (okunmayan kaynağa atıf yok, alıntı doğrulama) aynen geçerlidir.
4. **Akış, tür `olay` iken:** bugünkü davranış değişmez (kart, netleştirme, koşullu / net cevap).
5. **Web:** kart yalnız `olay` iken; `general` için etiket "Genel bilgi", `missing_info` başlığı "Duruma göre değişenler", hüküm haritası başlığı "Kanundaki koşullar" ve yalnız koşul + dayanak sütunu, hesap kutusu yok; kopyalama metni (`answer-text.ts`) aynı kurallar. Giriş adımının canlı etiketi tür bilinmeden yazıldığı için nötr olur ("Soru inceleniyor"). 360 / 768 / 1440 ekran görüntüleri PR'da.
6. **Testler:** `test_classify.py` tablo testi (`eval/question_types.yaml` üzerinde kod katmanı); `test_graph.py` bilgi akışı (soru yok, kart olayı `bilgi`, `general` cevap) ve olay karşı vakası; `test_gate.py` `general` kuralları ve olay çerçeveli başlık reddi; `test_holding.py` kural satırları; web bileşen testleri; `eval/tests/test_score.py` yeni metrikler.
7. **Kabul (çevrimdışı):** kod katmanı `eval/question_types.yaml` üzerinde: karar verdiği sorularda doğruluk ≥ %97, olay → bilgi hatası 0, karar verme oranı ≥ %60. ruff, mypy, pytest, web test ve build yeşil.
8. **Kabul (canlı, Themis ölçer):** ayrı tutulan 40 soruda (KB, uygulayıcıya verilmez) gerçek giriş modeliyle tür doğruluğu ≥ %90, olay → bilgi hatası ≤ 1, alan doğruluğu ≥ %85. Altı bilgi sohbeti (30.11'in dört bilgi sorusu + iki görülmemiş soru): 6/6 netleştirme yok, kart yok, durum `general`, bilinmeyen rozet yok, başlıkta olay çerçevesi yok; en az 5/6 cevap üretir. Üç olay sohbeti (IB-001, IB-007, bir görülmemiş): 3/3 `olay`, kart var; eksik kritik olgusu olanlarda netleştirme sorulur. Bilgi sohbetlerinde ortanca maliyet ≤ 0,26 USD.

### 26c: şablondan bağımsız arama, şablon dalları, gereksiz soru freni

1. **Hukuk diliyle sorgu:** `IntakeOutput.search_queries` (0-2 cümle, her biri en çok 25 kelime): sorunun kanun ve genelge diliyle yazılmış hali (terimler: "bildirim süresi", "yaşlılık aylığı", "birden fazla sigortalılık hali" gibi; madde numarası uydurulmaz, olgu eklenmez). Talimat geneldir; soruya özel eşleme kodda tutulmaz. `plan.queries` sırası: özgün soru, model sorguları, sonra şablon sorguları. Serbest okuma bütçeleri (`FREE_PER_CATEGORY`, `TOTAL_READ_CAP`) değişmez. İz: `search_queries`, sorgu başına tür bazında getirilen künyeler.
2. **Alan içi kanun önceliği:** serbest aramanın kanun listesinde, alan `is_hukuku` ya da `sosyal_guvenlik` ise o alanın kanunlarındaki maddeler önce okunur; kalan yer öteki maddelere verilir (sert filtre değil; `karma` ve bilinmeyen alanda öncelik yok). Bunun için kanun kotası aramada iki katı istenir, okuma kotası aynı kalır.
3. **Dal kuralı (şablon şeması):** `queries` öğeleri `must_read` gibi `when` alabilir (`{text, when}`; düz metin eski biçim olarak geçerli kalır). Dal olgusu olan şablonda (seçenekli, sorulmayan bir olgu ya da başka bir `when` içinde kullanılan seçenekli olgu) her `must_read` ve `queries` öğesi ya `when` taşır ya da `common: true`; test bütün şablonlarda zorlar. 13 şablon bu kurala göre gözden geçirilir; etiketler şablonun kendi notlarına ve konu kartlarına dayanır, kuşkulu olan `common` kalır. PR açıklaması şablon başına dal tablosunu verir (uzman teyidi için).
4. **Denetimin gösterdiği eksikler:** `kidem_ihbar`: dallar kıdem hakkı, ihbar, tazminata esas ücret, askerlik; 4857 m.25 ihbar ve kıdem hakkı dallarında zorunlu. `olum_yaslilik_aylik`: yaşlılık dalında 5510 Geçici m.2, 2018/38 K3-2 ve K3-2.3 zorunlu; ölüm kaynakları ölüm dallarında; olay tarihi olgusunun etiketi dala göre yanıltıcı olmayacak biçimde düzeltilir. Öteki şablonlarda denetimin (26a) ve dal kuralının çıkardıkları. Low banttaki kaynak eklenmez (`not_read`).
5. **Dal seçimi için takma adlar:** `Option.aliases` (isteğe bağlı sözcük listesi). Model dal olgusunu boş bırakırsa ve soruda tek bir seçeneğin takma adı geçiyorsa kod doldurur; iki seçenek eşleşirse doldurmaz. Yalnız seçenekli olgularda.
6. **Gereksiz soru freni:** netleştirme sorulacaksa (tür `olay`, bilinmeyen kritik olgu var) sormadan önce hızlı modele küçük bir kontrol çağrısı yapılır: girdi kullanıcının mesajı ve sorulacak olgular (etiket, soru metni, seçenekler); çıktı olgu başına ya "yazılmamış" ya da değer + sorudan birebir alıntı. Alıntı mesajda birebir geçiyorsa ve değer olgunun türüne uyuyorsa (tarih, seçenek) olgu doldurulur; `build_facts`'in tarih kuralları (olay tarihi başlangıç tarihi olamaz) aynen geçerlidir. Sonra kritik eksikler yeniden hesaplanır. İz: `ask_guard` (kontrol edilen, doldurulan olgular). Çağrı yalnız soru sorulacak turda yapılır.
7. **Testler:** `test_plan.py` sorgu sırası ve dal filtresi; `test_nodes.py` / `test_graph.py` alan içi öncelik ve bütçenin korunması; `test_topics.py` dal kuralı ve takma ad; `test_facts.py` fren (alıntı yoksa doldurmaz, başlangıç tarihi olay tarihi olmaz, gerçekten eksik olgu yine sorulur).
8. **Kabul (çevrimdışı):** testler yeşil; bütün şablonlar dal kuralından geçer; `python -m agent.eval` sahte modelle çalışır.
9. **Kabul (canlı, Themis ölçer; ölçü `app.eval.retrieval` tür içi, okunabilir beklentiler, sorgu = özgün soru + model sorguları, künye başına tek sonuç):** eski 18 soruda kanun R@5 ≥ 0,56 ve R@10 ≥ 0,63 (bugün 0,50 ve 0,563); ayrı tutulan 14 soruda kanun R@5 kendi tabanı + 0,10; ihbar soruları (iki geliştirme + üç ayrı) içinde 4857 m.17 kanun listesinin ilk 5'inde en az 4/5; IB-001 cümlesinde genelge listesinin ilk 3'ünde K3-2 ya da K3-2.3. Sohbet: IB-001 x2: K3-2, K3-2.3 ve Geçici m.2 okunur 2/2, gereksiz soru 0/2; ihbar x2 (biri görülmemiş): 4857 m.17, m.24, m.25 okunur 2/2 ve askerlik / emeklilik sorgularının kaynakları okunmaz. Tur başına ek arama ≤ 2; ortanca sohbet maliyeti 26b'dekini aşmaz.

### 26d: cevap yazımı (sorulan yön, hak kazanma koşulu / usul, statü tespiti, zorunlu atıf)

1. **Sorulan yön:** `IntakeOutput.asked_aspects`: `kosul`, `usul`, `tutar`, `sure`, `yaptirim`, `dayanak` içinden bir ya da birkaçı (kod kalıpları + model; boşsa `kosul` varsayılmaz, kural uygulanmaz).
2. **Satır yönü:** hüküm haritası satırı `aspect` taşır (`kosul`: hakkın doğumu için aranan yaş, süre, gün, olay, nitelik; `usul`: hakkın kullanılması ya da ödemenin başlaması için yapılan işlem: yazılı istek, başvuru, bildirim, belge, onay, sevk, ilişik kesme, başvuru süresi; `tutar`; `sure`; `yaptirim`). Tanım talimatta geneldir, konuya özel değildir.
3. **Kapı kuralı:** sorulan yönler `usul` içermiyorsa ve `kosul` içeriyorsa, `usul` satırı başlığın dayanağı (`headline_rows`) olamaz ve maddeler yalnız `usul` satırının alıntısına dayanamaz; ihlalde taslak bir kez düzeltmeye gider, son taslakta o madde düşer. Satır hüküm haritasında "usul" etiketiyle kalır (web). Sorulan yön `usul` içeriyorsa kural uygulanmaz.
4. **Cevap iskeleti (talimat, yöne göre):** `yaptirim`: yükümlülük ve süresi, yaptırım, artıran / azaltan haller, dayanak. `kosul`: koşullar tek tek, istisnalar, hakkı düşüren haller. `tutar`: formül, esas alınan ücret / kazanç, hesap girdileri (hesap yapılmaz). `sure`: süre, başlangıcı, sonucu.
5. **Statü ve dönem tespiti:** sosyal güvenlik şablonlarında sigortalılık geçmişi tek olgu yerine ayrı olgularla tutulur (ilk sigortalılık hali, son hal, birden fazla hale tabi olma); `genel` şablonun statü sorusu da buna uyar. Birden fazla hal ya da geçiş tarihinden önce ilk sigortalılık varsa belirleyici kaynaklar (dalın `must_read`'i, 26c) okunur ve talimat sırayı dayatır: önce "hangi hüküm / hangi sigortalılık hali esas alınır ve bunu hangi olgu belirler", sonra koşullar; belirlenemiyorsa iki dal ayrı yazılır. Kodda hukuki sonuç cümlesi yoktur.
6. **Zorunlu atıf:** `MustRead.cite: true` (isteğe bağlı): kaynak okunduysa ve dalındaysa cevabın bir maddesi ya da dalı ona atıf yapmalıdır; yapmıyorsa taslak bir kez düzeltmeye gider, yine yoksa cevap geçer ve ize `uncited_required` yazılır. Kullanım: yükümlülüğü koyan madde (ceza sorularında), statü belirleyen kaynaklar. Bütün şablonlarda gözden geçirilir.
7. **Testler:** `test_gate.py` (usul satırı kuralı iki yönde, zorunlu atıf düzeltmesi ve geçişi), `test_holding.py` (`aspect`), `test_prompts.py` (iskelet yönle seçilir), `test_topics.py` (`cite` yalnız `must_read`'de), web testi (usul etiketi).
8. **Kabul (canlı, Themis ölçer, geçici kullanıcı):** IB-001 x5: 5/5 cevap; 5/5 başlık ve maddelerde sevk onayı, ilişik kesme, başvuru koşul olarak yok; 5/5 ölüm aylığı ve hak sahibi içeriği yok; en az 4/5 K3-2, K3-2.3 ya da Geçici m.2'ye atıf ve hangi halin esas alınacağı ya da bunu hangi olgunun belirlediği yazılı; 0/5 gereksiz soru. 30.11'in öteki beş sorusu: 5/5 cevap; işyeri bildirgesi iki yazılışta 5510 m.11 atfı ve süre 2/2; iki ihbar yazılışında maddeler 4857 m.17'ye ve m.24 / m.25'ten en az birine dayanır 2/2. Görülmemiş üç "hak kazanma koşulu" sorusunda maddelerde usul adımı yok en az 2/3; bir usul sorusunda usul yazılır 1/1. Ortanca maliyet ≤ 0,26 USD, ortanca süre ≤ 110 sn. IB-001'in hukuki doğruluğu bu kabulün parçası değildir (uzman beklenen cevabı yazacak).

## Kapsam dışı

- Low bant onayları (5510 m.53, Geçici m.4, Geçici m.7, Geçici m.9, m.4, m.48) ve IB-001'in beklenen hukuki cevabı: uzman ve Orhan.
- Ceza tutarının TL olarak yazılması (hesap motoru).
- Kaynak tarafında "bilinen ad" zenginleştirmesi, tam metin araması onarımı, vektör indeksi, taslak adımı girdi bütçesi, giriş adımındaki şablon listesinin küçültülmesi.
- 1475 m.14'teki eski madde numaralarının bugünkü karşılığı (uzman teyidi bekler).
- Ortaklara mesaj, Denetmenlik.

## Kabul kriterleri (özet)

- [ ] 26a-26d: ruff, mypy, pytest (DB testleri yerel Postgres), web test ve build, CI yeşil; bağımsız review bulguları kapalı; merge, deploy, canlıda yeni kod doğrulanır.
- [ ] Her PR'ın çevrimdışı ve canlı kabulü yukarıdaki sayılarla; sonuçlar `eval/results/2026-11-30-t26*.md`.
- [ ] Ayrı tutulan set (40 tür, 14 arama sorusu ve sohbet soruları) geliştirme sırasında kullanılmaz; 26d canlıya çıkınca depoya eklenir.
- [ ] Canlı sohbetler geçici kullanıcıyla, eşzamanlı en çok 3; harcama defterde. Bütçe (Orhan, 30.11): görev 26 için 10 USD, 8 USD'de durulur ve sorulur. Tahmin: 26b ~2,7, 26c ~1,1, 26d ~3,5 USD.
- [ ] Eşik tutmazsa ölçülür, nedeni yazılır, durulur; eşik gevşetilmez.

## Notlar Claude Code için

- Düzeltmeyi tek soruya göre yazma: kodda soru metni, konuya özel eş anlamlı tablosu ya da tek vakaya özel cümle olmaz. Şablon içeriği (dal, takma ad, zorunlu atıf) veri olarak şablonda durur ve bütün şablonlar aynı kuraldan geçer.
- Eval beklentisini kodu geçirmek için değiştirme; beklenti yanlışsa kanıtla ve PR açıklamasına yaz.
- Üretilen dosyaları (OpenAPI JSON, TS tipleri) elle düzenleme, komutla yeniden üret.
- `data/`, `.env`, canlı sistem ve KB'deki `eval/heldout/` okunmaz.
