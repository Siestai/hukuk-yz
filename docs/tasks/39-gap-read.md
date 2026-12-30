# Görev 39: eksik hükmü ikinci turda oku (gap read)

Durum: uygulandı (2026-12-30). Sahip: Claude Code. Onay: Orhan (WP grubu, 30.12.2026, kök neden 2, önerilen seçenek).
Bağlam: `docs/decisions.md` K1 (test kaynak kuralı), 154b (sorudan gelen kaynaklar), 26c kayıtları; `services/agent/agent/nodes.py` (`retrieve`, `holding_map`), `plan.py` `_model_named`.
Skill'ler: `task-pr-hygiene` (migration yok, arayüz yok).

## Sorun

Şablonu olmayan soruda (topic `genel`) `must_read` boş kalır; doğru madde ancak intake'in tahmin ettiği en çok üç `provisions` ya da aramayla gelirse okunur. İbrahim 30.12 trace 2456c8de: "19 yaşında lise öğrencisi sağlık hizmetlerinden faydalanabilir mi ailesi üzerinde". Intake yalnız `5510 m.60`ı adlandırdı; cevabı belirleyen `5510 m.3` (10-b: lise ve dengi öğrenimde 20 yaş) hiç adlandırılmadı. holding_map 22 kaynaktan 1 satır çıkardı, `result: unknown`; cevap "belirlenememektedir" oldu.

## Çözüm

`holding_map` ile `draft` arasında koşullu bir `gap_read` düğümü; soru başına en çok bir tur.

1. **Tetik** (`nodes.gap_trigger`): bu soruda gap read yapılmadıysa ve (a) doğrulanmış satır yoksa (`no_rows`) ya da (b) en az bir satır `unknown` ise (`unknown_rows`). İki istisna: `bilgi` sorusunun kural haritasında her satır kodla `unknown`dır, tetiklemez; yalnız varsayılan bir olgu yüzünden `unknown` kalan satır (`assumed_rows`, 29b-2) eksik hüküm değildir, sayılmaz.
2. **Model** (`fast` tier, `GapReadDraft`): girdi soru, `unknown` satırların koşulu ve olgusu, okunan kaynakların künyeleri. Çıktı en çok üç künye ve her biri için tek cümle gerekçe. Künyeler `kunye.provision_ref` ile ayrıştırılır; künye olmayan düşer.
3. **Okuma:** okunmuş künye (plan `must_read`, `model_named`, okunan kaynaklar) ve okunamamış `must_read` tekrar istenmez. Kalanlar `_read_named` ile okunur; bu, `retrieve`in 154b okumasının ortak yardımcısıdır (`_resolve` + `_read_ref`; bant süzgeci yoktur: hangi bandın döneceğini yalnız app'in `KB_TEST_SOURCE_BANDS` ayarı belirler, görev 38). App'in döndürmediği (bulunamayan, okunamayan) künye yalnız sayılır: atıf yapılmaz, `unread` ve `missing` listesine girmez (154b ile aynı).
4. **İkinci harita:** yeni kaynak okunduysa kaynaklar `plan.model_named`e eklenir (holding girdisinde zorunlu kaynak gibi gösterilir) ve `holding_map` birleşik kaynaklarla bir kez daha koşar; ikinci harita birincinin yerini alır. Okunmadıysa akış `draft`a aynen devam eder. Döngü yoktur: `state.gap_read` soru başına bir kez doludur.
5. **Graph:** `holding_map` → koşullu kenar (`gap_read` / `draft`); `gap_read` → koşullu kenar (`holding_map` / `draft`). Ek adım olayı "Eksik hüküm okunuyor" (`gap_read`); ikinci `holding_map` adım olayını yinelemez.
6. **Okuma sınırı:** `TOTAL_READ_CAP` (30) serbest aramanın sınırıdır ve `retrieve` bitince uygulanır. Gap kaynakları ayrı bir kotayla (`GAP_READ_QUOTA` = 3) bunun dışında okunur: gerekçe kodda yorumdadır (modelin adlandırdığı hüküm, ilk turun karar veremediği satır için seçilir; kesilirse gap read anlamsızlaşır). Toplam en çok 33'tür; holding girdisinin karakter bütçesi (`holding_input`) modele gösterileni yine sınırlar. Gap kaynakları adlandırılmış kaynak sınırıyla (`MAX_NAMED_SOURCE_CHARS`) kısaltılır.
7. **md.25:** model yalnız künye adlandırır; atıf, okunmuş kaynaktaki doğrulanmış alıntıyla yapılır. Şablonlu konularda da çalışır.
8. **İz** (`node gap_read`): `reason`, `unknown_rows`, istenen künyeler (`requested`), okunanlar (`read`), `not_read`, `dropped` (künye olmayan), `already_read`, `error` (model hatası: tur aynen sürer); süre, token ve maliyet düğüm kaydındadır. Modelin gerekçe cümlesi izde yoktur (olay sözü içerebilir, KVKK md.31). `holding_map` kaydında `after_gap_read` alanı ikinci koşuyu ayırır.

## Kapsam dışı

Birden fazla gap turu, gap read için ayrı model katmanı, arayüz değişikliği.

## Test ve eval

- Birim (`test_nodes.py`, `test_graph.py`): tetik koşulları (unknown var/yok, satır yok, ikinci kez tetiklemez, bilgi ve varsayım istisnaları), okunmuş künye elenir, app'in döndürmediği künye atıfsızdır ve `unread`e girmez, app'in döndürdüğü `low` bantlı künye okunur (izde `unreviewed`), en çok üç künye, model hatasında akış sürer, `holding_map` ikinci kez koşar ve ikinci harita yeni kaynağı görür.
- **Eval:** İbrahim 30.12 vakası (lise öğrencisi, `5510 m.3`) görev 38 dalında eklenir; bu dalda vaka eklenmedi. Gap read o vaka ile ölçülür: beklenti `5510 m.3`ün okunması ve cevabın "belirlenememektedir" yerine 20 yaş sınırına dayanması. Ayrıca mevcut vakalarda `gap_read` tetik oranı ve ek maliyet izden okunur (şablonlu vakalarda tetiklenmemesi beklenir).
