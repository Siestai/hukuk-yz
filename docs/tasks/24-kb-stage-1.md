# Görev 24: Bilgi tabanı ve ajan, Aşama 1 (hızlı toparlama)

Durum: spec (2026-11-28). Sahip: Themis (Claude Code çalıştırır). Onay: Orhan (2026-11-28, Telegram: "10 dolara kadar harcama limiti", merge + deploy + canlı doğrulama Themis'te).
Bağlam: veri ve ajan analizi (KB `analiz/2026-11-28-veri-agent-analizi.md`, Fable 5.2), #127, #125, #121, #84, `docs/tasks/14-kb-search.md`, `docs/tasks/17-agent-v1.md`, `docs/tasks/19-grounded-answer.md`, `docs/tasks/23-ibrahim-iteration-1.md`.
Skill'ler: `task-pr-hygiene`, `db-migration` (24c).

## Sorun

Beta'nın ilk gerçek kullanıcı testi (İbrahim, 28.11) kötü geçti. Analiz kök nedenleri ölçtü:

- Arama indeksinde (`chunk`) yalnız 5 belge var: 4857, 5510, 1475 m.14, 2018/38, 2020/8. 6.177 okunabilir karar (test kuralıyla high + medium) indekste yok; `python -m app.loaders.chunks --category decision` canlıda hiç koşmadı.
- 1.276 genelge chunk'ının hiçbirinin embedding'i yok: genelgeler anlam aramasında hiç çıkmıyor.
- 6356 ve 7036 parser'da hazır, canlıya yüklenmedi; şablonların saydığı 172 kaynağın 41'i bu yüzden okunamıyor.
- Olay tarihi hatası (#127): işe giriş / statü değişikliği tarihi olay tarihi sayılıyor; `as_of` 2013 olunca 2018/38'in bütün bölümleri filtreden düşüyor. Kural soran soruda gereksiz ek soru soruluyor; düzeltme turunda olgular kayboluyor.
- Şablondaki karar künyesi ("9. HD E.2016/28920 K.2017/17860") KB künyesiyle ("Yargıtay 9. HD, E. 2016/28920 K. 2017/17860, 12.03.2017") eşleşmiyor (`agent/sources.py` `covers`); kararlar indekslense de şablon kararları okunamaz.
- Serbest arama zayıf: `chunk.tsv` yalnız gövde metninden (başlık ve künye yok), sıralamada uzunluk normalizasyonu yok, soruda adı geçen madde ("5510 102. madde") aranıyor, doğrudan okunmuyor. Tam metin yarısında recall@10 0,22 (19 soru; hibrit ölçülmedi).

## Hedef

İbrahim ve Baran'ın sorduğu türden soruların, KB'de zaten bulunan veriyle düzgün cevaplanması: ajan elindeki veriyi tam kullansın, eksik veriler (kararlar, 6356, 7036, embedding'ler) canlıya girsin, sonuç ölçülsün.

## Kapsam

### Operasyon (Themis, kod değişikliği yok, canlı; her yazmadan önce `pg_dump`)

O1. **Taban çizgisi:** canlı app konteynerinde `python -m app.eval.retrieval` (hibrit recall@5/@10, 15 soru), sonuç `eval/results/2026-11-28-retrieval-live-baseline.md`.
O2. **Genelge ve 1475 embedding'leri:** `python -m app.loaders.chunks --category admin_act --dry-run`, sonra gerçek; `--category statute` aynı.
O3. **6356 ve 7036:** `hukuk-ingest statutes` çıktısından yalnız bu iki kanunun kayıtları, `app.loaders.statutes` ile `analyzed` (onaysız) yükleme: kuru koşu → yükleme → ikinci koşu 0 yeni kayıt → `chunks --category statute`.
O4. **Karar indeksi:** `python -m app.loaders.chunks --category decision --dry-run` (chunk sayısı + tahmini maliyet), maliyet bütçe defterine yazılır, sonra gerçek koşu. Bütçe: bütün aşama için 10 USD (OpenAI embedding + ajan çağrıları); tahmin 2,7 USD.
O5. Her yüklemeden sonra O1 yeniden; IB-001 ve IB-002 canlıda yeniden sorulur.

### Kod (üç PR)

**24a: soru yakalama (#127).**
1. İşe giriş, ilk sigortalılık, statü değişikliği (ör. 4/c'ye geçiş) tarihleri olay tarihi olarak yazılmaz. Olay tarihi yalnız olayın kendisinin (fesih, ölüm, kaza, tespit, ceza, başvuru) tarihi; intake prompt'u ve `facts.py` buna göre. Şablonun `event_date_fact`'i varsa o olgu tek kaynak (bugünkü kural) kalır.
2. Hak kazanma koşulu soran sorularda ("emeklilik şartlarım", "yaşlılık aylığı koşulları") olay tarihi verilmemişse `as_of` bugündür ve bu "varsayılan" olarak işaretlenir (`as_of_assumed`); geçmiş bir tarih buna dönüştürülmez.
3. Düzeltme turu ("soruyu tekrar düzgün algıla", "doğrusu yaşlılık aylığı"): kullanıcının düzelttiği olgu değişir, önceki turlarda verilen olgular (aynı ya da yeni şablonda aynı anahtarla) korunur; aynı olgu tekrar sorulmaz. Konu değişince eski şablonun olguları anahtar eşleşmesiyle yeni şablona taşınır.
4. Kural soran (olgu vermeyen) soruda kritik olgu eksik diye soru sorulmaz: soru bir kuralın kendisini ("X cezası nedir, dayanağı nedir") soruyorsa cevap kuralı verir, olguya bağlı dallar koşullu yazılır. `idari_para_cezasi` şablonunda `fiil` seçeneklerine işyeri bildirgesi (5510 m.102/1-b) eklenir; `must_read`'e 2020/8 m.2.5 eklenir (bölüm KB'de, high bant).
5. Testler: IB-002 `test_topics.py` `ALSO_ASKED`'dan çıkar; IB-001'in üç turlu akışı (ilk soru, "tekrar algıla", "doğrusu yaşlılık aylığı") için olgu koruma testi; olay tarihi kuralı için birim testleri (işe giriş tarihi, 4/c'ye geçiş tarihi, fesih tarihi). Kayıtlı intake fixture'ları ile, model çağrısı olmadan.

**24b: kaynak okuma (künye ve doğrudan okuma).**
1. Karar künyesi eşleşmesi daire + esas + karar numarası üzerinden (`app/eval/retrieval.py` `matches` mantığı); boşluk, nokta, "Yargıtay" öneki ve tarih eki farkları eşleşmeyi bozmaz. `covers` kanun ve genelge için bugünkü davranışını korur.
2. Soruda geçen künye doğrudan okunur: "5510 102. madde", "5510 sayılı Kanunun 102. maddesi", "4857 m.18", "İş Kanunu 25/II", "2020/8 sayılı genelge" gibi kalıplar arama yerine madde / bölüm okuma ucuna gider ve `must_read` gibi işlenir (okunamazsa nedeniyle `missing`). Kalıplar tablo testli; tanınmayan biçim aramaya kalır.
3. Genelgede bir alt bölüm bulunduğunda (2.5.1.6) üst bölümü (2.5) de okunur; kaynak başına karakter sınırları aynı kalır.
4. Serbest arama sonuç sayısı `SEARCH_LIMIT` 5'ten 8'e; kaynak başına sınırlar ve toplam okuma bütçesi değişmez (ölçümle gerekçelendirilir).

**24c: arama sıralaması.**
1. Migration 0021: `chunk_tsv_refresh` tetikleyicisi künye ve başlığı (`ref`, `title`, `header`) ağırlık A, gövdeyi ağırlık D ile indeksler; tetikleyici `UPDATE OF text, header, title, ref`; mevcut satırlar migration içinde yeniden hesaplanır. Downgrade eski tetikleyiciye döner.
2. Sorgu sözcükleri: Türkçe soru kalıpları ("nedir", "göre", "nasıl", "hangi", "mı/mi") ve 1-2 karakterlik parçalar sorgudan atılır; sayılar künye parçası olarak kalır. `ts_rank_cd` uzunluk normalizasyonuyla (`32`) ve ağırlıklarla.
3. RRF ve otorite ağırlıkları değişmez.
4. `eval/retrieval/questions.json`'a IB-001 ve IB-002 (beklenen: 5510 m.28, 5510 m.102, 5510 m.11, 2018/38 K2-B3-2.1.3, 2020/8 m.2.5) ve genelge beklentisi eklenir; `matches` genelge (`admin_act`, `ref`) beklentisini destekler.
5. Testler gerçek Postgres'te (DB testleri): başlıkta geçen sözcüğün gövdeden önce gelmesi, "5510 102. madde" sorgusunun m.102'yi ilk sırada bulması, uzun ve genel parçanın kısa ve tam eşleşen parçayı geçmemesi.

## Kapsam dışı

Yeni tür parser'ı (yönetmelik, genel yazı, görüş, 9 kanun: Aşama 2), bant kuralının sürüm düzeyine inmesi (K2, ortak kararı), güncel 5510 metni (önce 7566 ve sonraki değiştiren kanunlar kayıt defterine; Aşama 3), yükleme otomasyonu, giriş / hüküm haritasının model değişikliği (K7, önce ölçüm), dergi taramasının otomatik indekslenmesi (Aşama 3), Denetmenlik.

## Kabul kriterleri

- [ ] `chunk`: karar chunk'ı > 40.000; embedding'i boş chunk 0; 6356 ve 7036 maddeleri indekste.
- [ ] Hibrit recall@10 taban çizgisi ölçüldü; Aşama sonunda ölçüm ve fark `eval/results/` altında. Hedef ≥ 0,60 (taban çizgisine göre yeniden değerlendirilir, düşmesi kabul değil).
- [ ] Şablon kaynaklarının canlıda okunabilirliği 113/172'den ≥ 155/172.
- [ ] IB-001 canlıda 3 tekrarın 3'ünde: uygulanan tarih bugün, 2018/38 bölümleri okunur, konu yaşlılık aylığı, aynı olgu ikinci kez sorulmaz.
- [ ] IB-002 canlıda: ek soru yok, 5510 m.11 ve 2020/8 m.2.5 okunur, m.102 okunamıyorsa nedeni `missing` listesinde (#121, bant).
- [ ] 24a/b/c: ruff, mypy, pytest tam suite yeşil (DB testleri yerel Postgres'te), CI yeşil, review bulguları kapalı.
- [ ] Toplam harcama ≤ 10 USD, bütçe defterinde kalem kalem.
