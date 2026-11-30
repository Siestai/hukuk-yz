# Görev 25: Arama ve okuma, Aşama 1b (ölçüm, tür başına arama, okuma bütçesi)

Durum: spec (2026-11-29). Sahip: Themis (Claude Code çalıştırır). Onay: Orhan (2026-11-29, Telegram: "1-3 arası için plan yap, impl başla, live olunca haber ver"). Bütçe: task 24 ile ortak 10 USD tavanı (kalan ~5,2 USD); PR-C canlı model eval'i ~3 USD.
Bağlam: `analiz/2026-11-29-arama-kalitesi.md` (Fable 5.2, KB), `docs/tasks/24-kb-stage-1.md`, #133, #121, AGENTS.md md.28 (kaynak türleri ayrı), md.15-16 (otorite sırası).
Skill'ler: `task-pr-hygiene`, `db-migration` (25b).

## Sorun

Karar indeksi canlıya girince (task 24) kanun, genelge ve karar tek listede yarışıyor. 45.607 karar parçası kanun maddelerini ilk 10'un dışına itiyor: canlı R@10 0,336 → 0,074; ilk 10'un %48'i karar, %44'ü genelge, %8'i kanun. Beklenen madde kendi türünde çoğu soruda ilk 1-6 sırada, tek listede 67-184. sırada.

Ajan tarafı: IB-001'de serbest arama 40 kaynak ekliyor (24 genelge, 14 karar, 2 kanun); hüküm haritasına 53 kaynak, 104-157 bin token gidiyor; düzeltme turu 0 satır dönünce ilk taslağın geçerli satırları da atılıyor (`nodes.py` `holding_map`: ikinci taslak ilkinin yerine geçiyor). 3 koşudan 2'si "doğrulanmış kaynakla cevap verilemedi".

Bugünkü ölçü (`app.eval.retrieval`) tek sayı veriyor: kalabalığı, okunamayan (low bant) beklentiyi ve tür içi kaliteyi ayırt etmiyor.

## Kapsam (üç PR, sırayla merge)

### 25a (PR-A): ölçümü onar, davranış değişikliği yok
- [x] 1. `python -m app.eval.retrieval`: tarih verir (varsayılan bugün), künye başına tek sonuç sayar; tür başına R@5, R@10, MRR; "okunamayan beklenti" sayısı (beklenen madde/bölüm high+medium bantta değilse); ilk 10'un tür dağılımı; `--category` ve `--per-category` seçenekleri; `--json PATH` çıktısı.
- [x] 2. `matches` genelge (`admin_act`, ref + bölüm önek kuralı) beklentisini destekler (24c'de eklendiyse korunur).
- [x] 3. Testler: saf `recall`, `mrr`, tür ayrımı, okunamayan sayımı (+ `expectation_status` DB testleri, `_run` / `main` testleri).
- [ ] 4. Kabul (canlı koşu merge sonrası yapılır: `eval/results/2026-11-29-retrieval-t25a.md` canlı koşudan sonra eklenir): canlıda bugünkü ayarla R@10 0,074 ± 0,01, okunamayan beklenti 9/42 civarı, tür içi kanun R@10 0,50 ± 0,03 raporlanır (sonuç `eval/results/2026-11-29-retrieval-t25a.md`).

### 25b (PR-B): tür başına arama + karar alanı
1. `/kb/search?group_by_category=true`: her tür (statute, admin_act, decision) kendi filtresiyle aranır (TM + vektör, ağırlıklı RRF TM:vektör 1:3, tür başına aday 200), cevapta tür başına ayrı liste ve tür başına `limit_<cat>` kotası. Künye başına tek sonuç (aynı madde/bölüm/kararın en iyi parçası). Varsayılan (tek liste) davranış değişmez.
2. **Karar alanı (İbrahim, #133):** kararlara `domain` (`sosyal_guvenlik`, `is_hukuku`, `karma`, `bilinmiyor`) eklenir. Kural deterministik ve belgelenmiş: önce ilgili kanun alanı (5510, 506, 1479, 2925, 2926, 4447 → sosyal güvenlik; 4857, 1475, 6356, 7036, 6098 iş sözleşmesi hükümleri → iş hukuku; ikisi birden → karma), yoksa daire (Yargıtay 10. ve 21. HD → sosyal güvenlik; 9. ve 22. HD → iş hukuku; BAM daireleri numarasıyla eşlenmez), yoksa `bilinmiyor`. Chunk'a da yansır (filtre için). `/kb/search?domain=` filtresi (karar listesine uygulanır; `bilinmiyor` ve `karma` her iki alanda da döner). Migration 0022 (+ geri dönüş), mevcut satırlar migration içinde ya da ayrı backfill komutuyla (`python -m app.loaders.decision_domain`, kuru koşu destekli) doldurulur.
3. Kabul (25a ölçüsüyle, eski set): kota 4/3/3 ile R@10 ≥ 0,33; tür içi kanun R@5 ≥ 0,50, R@10 ≥ 0,55; ilk 10'da kanun payı ≥ %35; `/kb/search` ortanca süre ≤ 1,5 sn; domain dağılımı raporlanır (beklenti: sosyal güvenlik ~%13-20).
4. Testler (gerçek Postgres): tür başına liste ve kota, künye tekilleştirme, internal_only özetin gösterilmemesi korunur, domain kuralı tablo testi, domain filtresi, migration up/down.

### 25c (PR-C): ajanın okuma bütçesi ve hüküm haritası
1. `retrieve`: serbest arama `group_by_category` ile; sorgu başına kanun 3, genelge 3, karar 2; serbest aramadan okunan toplam kaynak en çok 15 (must_read ve künyesi sorulan kaynak sınıra dahil değil, önce onlar okunur). Kural sorusunda (`rule_question`) karar kotası 1. Şablonun / sorunun alanı biliniyorsa (`topic` alanı: sosyal güvenlik şablonları) karar araması `domain` filtresiyle; sosyal güvenlik sorusunda karar kotası 1.
2. `holding_map`: düzeltme turundan sonra iki taslağın doğrulanan satırlarının birleşimi alınır (aynı satır iki kez sayılmaz); düzeltme turu geçerli satır sayısını azaltamaz.
3. Hüküm haritası girdisi için kaynak başına ve toplam karakter bütçesi (toplam ≤ ~30 bin token tahmini); önce must_read, sonra kanun, genelge, karar.
4. İz: serbest aramadan gelen kaynak sayısı tür bazında, hüküm haritası girdi token'ı.
5. `olum_yaslilik_aylik.yaml`: 5510 m.28 must_read'e (İbrahim onayı bekliyor: PR açıklamasında belirtilir; merge'ü engellemez, test döneminde 28.11 kuralı geçerli). Eskimiş bant notu düzeltilir.
6. Testler: sahte KB ile kota ve üst sınır; düzeltme turu boş dönünce ilk taslağın satırları kalır; birleşimde tekrar yok; bütçe kesmesi sırası.
7. Kabul (canlı, deploy sonrası): IB-001 5 tekrarın 5'inde cevap ("cevap verilemedi" 0); okunan kaynak ≤ 30; hüküm haritası girdisi ≤ 30 bin token; 5510 m.28 okunanlar arasında; IB-002 cevap üretir; kıdem bilgi sorusu (İbrahim 29.11) en az cevap üretir (olay kartı sorunu #133'te, burada kabul şartı değil). Canlı model maliyeti ≤ 3 USD.

- 2026-11-29, taslak girdi bütçesi: takip. `draft` düğümü okunan tüm kaynakları görür (bütçesiz, v1 kapsamı dışı); girdi boyutu (karakter, tahmini token) izde `draft.input_chars` / `input_tokens_est` olarak tutulur, canlı kabulde bakılır. Bütçe sonraki görevde.

### 25d: toplam okuma sınırı ve hüküm haritası düzeltme tetiği (25c takibi)
Canlı 25c sonucu (29.11): IB-001 4/5; kaynak 34 (> 30, must_read ve üst bölümler serbest sınırın dışında); başarısız tekrarda ilk taslak tek satır `not_applicable`, düzeltme turu tetiklenmedi, cevap "doğrulanmış kaynakla cevap verilemedi".
1. `TOTAL_READ_CAP = 30` (`nodes.py`): hüküm haritasına bir turda en çok 30 kaynak girer. Öncelik: must_read (künyesi sorulan must_read dahil) → künyesi sorulan ama must_read olmayan → bunların üst bölümleri → serbest kanun → serbest genelge → serbest karar. Sığmayan must_read sessizce düşmez: `missing` içinde `truncated`, `unread`'e eklenir. Bir kez okunan üst bölüm bir kez sayılır. İz: `read_cap`, `read_by_category`, `over_cap` (künye, tür, öncelik: 0 must_read, 1 künyeli, 2 üst bölüm, 3 serbest kanun, 4 serbest genelge, 5 serbest üst bölüm, 6 serbest karar). Aynı öncelikte okuma sırası geçerlidir: önce okunan kalır. Kısmen kesilen bütün-metin must_read de `missing` içinde `truncated` olur.
2. `holding_map`: doğrulanan taslak "dar" ise (geçerli satır < 2 ve en az bir `not_applicable` satırı var ya da hiç satır yok; ya da satırların yarısından fazlası `not_applicable`; tek `met` satırlı taslak dar sayılmaz) ve okunanlar arasında kanun ya da must_read kaynağı varsa tek düzeltme turu çalışır (dar taslak başına bir ek hüküm çağrısı kabul edilmiştir); geri bildirim `not_applicable` satırları sayar, olgularla ve soruyla yeniden değerlendirmeyi, genel koşul sorusunda satırın koşul olarak yazılmasını ister. İki taslağın birleşimi (25c) sürer; düzeltme geçerli satırı azaltamaz. İz: `thin`.
3. Kabul (canlı, deploy sonrası, Themis ölçer): IB-001 5/5 cevap; okunan kaynak ≤ 30; hüküm haritası girdisi ≤ 30 bin token; 5510 m.28 5/5 okunur; IB-002 cevap verir ve 5510 m.102'ye atıf yapar; kıdem sorusu cevap alır.

## Kapsam dışı

#133'ün soru türü ayrımı (bilgi / olay) ve olay kartı (sonraki görev), sorgu yeniden yazımı (PR-D), tam metin onarımı (PR-E), vektör indeksi (PR-F), low bant kararı (K2), Aşama 2 yüklemeleri, Denetmenlik.

## Kabul kriterleri (özet)

- [ ] 25a, 25b, 25c: ruff, mypy, pytest tam suite yeşil (DB testleri yerel Postgres'te), CI yeşil, review bulguları kapalı, merge, deploy, canlı doğrulama.
- [ ] Ölçüm sonuçları `eval/results/` altında: taban (25a), 25b sonrası, 25c sonrası.
- [ ] IB-001 5/5 cevap, IB-002 cevap.
- [ ] Harcama defterde, toplam ≤ 10 USD.
