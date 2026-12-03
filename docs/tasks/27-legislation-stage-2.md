# Görev 27: Aşama 2, eksik mevzuatın okunur ve aranır olması

Durum: spec (2026-12-01). Sahip: Themis (yönetici Opus, Claude Code uygular). Onay: Orhan (01.12.2026, Telegram: "1'i başlat ve bitir").
Bağlam: `analiz/2026-11-28-veri-agent-analizi.md` (B2, O1, O4, bölüm 4, Aşama 2), `analiz/2026-11-29-arama-kalitesi.md` (PR-F), `docs/tasks/25-*.md`, `26-*.md`, AGENTS.md md.4, md.25, md.28, K10 (kaynak sırası kanun → yönetmelik → genelge → genel yazı).
Skill'ler: `task-pr-hygiene`, `db-migration` (27a, 27b), `frontend-ui` (27c).

## Bugün (canlı, 01.12 ölçümü)
Arama dizininde kanun 5 kaynak, genelge 2 (2018/38, 2020/8), karar 6.302. Drive `Mevzuat/` (Görüş hariç) 216 dosya; kapsamdaki yönetmelik, tebliğ, genelge, genel yazı ve 9 kanunun hiçbirinin `extraction` kaydı yok. Dashboard yüklemesi 197 dosya: 186'sı dilekçe şablonu, mevzuat 6 (genel yazı 3, genelge 1, kanun 2: 5510 13.10.2026 Aşama 3'e, 7036 zaten yüklü). Yerel deneme (bölücüler, DB'siz): yönetmeliklerin 43/49'unda madde bölücü tutuyor, kalanlarda satır düzeni ("MADDE1", "Amaç Madde 1" aynı satırda); genel yazıların 45/58'i yapısız; 2011/13 tek bölüm, 2013/11 61 bölüm / 1,7 M karakter; 9 kanunun hepsinde madde bölücü tutuyor; 2 docx iç içe tablo yüzünden boş (O1). `/kb/search` vektör adımı filtre yüzünden HNSW kullanmıyor.

## Kapsam (üç PR, sırayla; yüklemeler 27b ve 27c'den sonra)

### 27a (PR-F): vektör indeksi kullanılır olsun, davranış değişmez
1. `chunk.searchable` (bool): bugünkü okunabilirlik filtresinin sonucu (onaylı ebeveyn ya da test bandındaki en yeni extraction). Yükleyiciler, `sync_*`, inceleme (onay / ret / yeniden açma) ve `embed_pending` güncel tutar. Migration + geri dönüş + backfill.
2. Arama `searchable` ile filtreler; kısmi HNSW (`WHERE searchable AND embedding IS NOT NULL`, gerekirse karar için ayrı), `hnsw.iterative_scan = relaxed_order`; kullanılmayan genel indeks kalkar.
3. Tutarlılık komutu (`--check-searchable`): bayrak ile eski filtre aynı kümeyi verir; test + canlıda 0 fark.
4. Kabul (canlı): `EXPLAIN` karar vektör sorgusunda indeks taraması; gruplu `/kb/search` ortanca ≤ 0,8 sn (taban 27a öncesi aynı setle ölçülür); gruplu R@10 ve kanun tür içi R@5 tabanın ± 0,01 içinde.

### 27b: tek belge yükleyicisi, yürürlük durumu, 9 kanun
1. `hukuk-ingest documents`: Yönetmelik, Tebliğ, Genel Yazı ve Genelge (üst klasör + Çalışma Talimatı) için tek komut; tarama raporu + metin önbelleği girdisi. Yol seçimi belge başına ve kayıtlı: (a) maddeli (madde bölücü; numara atlaması sınırlı), (b) numaralı başlıklı (mevcut genelge bölücüsü), (c) yapısız: paragraf sınırında pencereler. 15 bin karakteri aşan birim parçalara bölünür. Seçim kuralı ve eşikleri gerçek dosyalarla test edilir.
2. Madde düzeni normalleştirme ("MADDE1", başlıkla aynı satırda "Madde 1", "Kapsam MADDE 2"). Künye okuyucu: ad, RG tarih/sayı (metin, yoksa dosya adı), genel yazıda sayı + tarih + konu (mevcut `classify` kuralları). Bulunamayan alan boş kalır, uydurulmaz.
3. Dışarıda kalanlar gerekçeli listelenir: `Eskiler/` (eski sürüm, aramaya girmez), genelge ek formları, aynı metnin ikinci kopyası, 200 karakter altı metin, değiştirici kanun metni. docx iç içe tablo okuması (O1).
4. Belge düzeyi yürürlük alanı: `yururlukte` | `mulga` | `bilinmiyor`. Yalnız belgedeki ya da dosya adındaki açık ifadeden (`MÜLGA`, "yürürlükten kaldırılmıştır") doldurulur; varsayılan `bilinmiyor`. Kaynak kartında ve izde görünür, cevapta mülga belge "mülga" diye anılır. Model karar vermez.
5. Türler: genelge (ve iç emri, talimat) `admin_act` içinde kalır, künye biçimi korunur, pencere birimleri `b.N`. Yönetmelik ve tebliğ yeni `regulation`, genel yazı yeni `general_letter` kategorisi (migration). Okuma ucu `/documents/{ref}/units/{no}?as_of=`.
6. Bant: yapı uyarısız high, uyarılı ya da pencere medium, metin kalitesi düşük (OCR uyarısı) low. Tarih: belge tarihi `valid_from`, bilinmiyorsa boş (as_of filtresinden geçer).
7. 9 kanun (`LAWS`): 4447, 6331, 6098, 506 (mülga, 01.10.2008 öncesi metin), 2829, 3713, 5953, 6735, 854; tek anlık görüntü.
8. Dashboard yüklemelerinden 4 mevzuat dosyası (genel yazı 3, genelge 1) aynı yoldan (metin dosya deposundan alınır).
9. Kapsam raporu (her dosya: yol, tür, seçilen yol, birim sayısı, bant, dışarıda kalma nedeni) yükleme öncesi üretilir.

### 27c: tür başına arama ve ajan
1. Gruplu arama türleri: statute 4, regulation 2, admin_act 3, general_letter 2, decision 3 (`limit_<cat>`). Ajan sorgu başına: kanun 3, yönetmelik 2, genelge 3, genel yazı 1, karar 2 (dar soruda 1); serbest okuma türe 5; `TOTAL_READ_CAP` 30 aynı, öncelik K10 sırası. Kural: yeni bir belge türü kendi listesi ve kotasıyla eklenir, başka türün listesine girmez.
2. Künye ayrıştırma ve okuma, kaynak etiketleri (Yönetmelik, Tebliğ, Genel yazı, mülga, teyitsiz), web metinleri.
3. Arama ölçümü `document` beklentisini (dosya sha256 + birim) sayar.

### 27e: sonradan eklenen kanunlar kendi listesinde, mülga kanun varsayılan aramada yok
Neden: 27b'nin 9 kanunu kanun listesine girince kanun tür içi R@5 0,583 → 0,466, gruplu R@10 0,453 → 0,389 düştü; gruplu arama ortancası 0,64 → 0,87 sn. Aday sorgusu 5 çekirdek kanunla sınırlanınca taban değerler geri geldi (ilk 20'yi sonradan süzmek yetmedi).
1. Kanun grupları tek kayıtta: `hukuk_models.statute_groups` (çekirdek 1475, 4857, 5510, 6356, 7036; diğer her kanun "sonradan eklenen"; kayıtsız numara da öyle; 506 `repealed_on` 01.10.2008).
2. Gruplu arama: `statute` yalnız çekirdek (kota 4), yeni `statute_related` (kota 2, `limit_statute_related`); sınır her listenin iki aday sorgusunda `source_id IN (...)`. İsabetlerin türü `statute` kalır.
3. Adı geçen çekirdek dışı kanun (`laws` parametresi ya da sorgudaki numara / ad) kendi listesi `statute:<numara>` (kota 4, `limit_statute_named`); çekirdek kanunun adı bir şey değiştirmez.
4. Mülga kanun varsayılan aramada yok (gruplu ve gruplanmamış); adı geçince ya da `as_of` mülga tarihinden önceyse girer.
5. Düz `results` sırası listelerin geliş sırası: statute, admin_act, decision, regulation, general_letter, statute_related, sonra adı geçen kanunlar (`KB_RESULT_ORDER`).
6. Ajan sorgu başına: çekirdek kanun 3, sonradan eklenen 1, adı geçen kanun 3; okuma bütçesinde kanun sayılır, aynı sorgunun çekirdek kanunlarından sonra okunur. Listelerin iki sorgusu ve embedding paralel.
7. İnceleme düzeltmesi: numara + ad ("5510 sayılı Sosyal Sigortalar Kanunu") yalnız numarayı verir. Ajan `laws_from_query=false` gönderir. Okuma bütçesi listelere göre: çekirdek 5, adı geçen her kanun 3 (soru başına en çok 3 kanun), sonradan eklenenler 2; `TOTAL_READ_CAP` 30 bağlar. Bir arama en çok 6 bağlantı tutar; kanun numaraları 60 sn önbellekte.

## Yükleme ve kabul (canlı, Themis)
- Her yükleme öncesi yedek, önce kuru koşu, sonra parti parti; her partiden sonra embedding sayısı ve hata (> %2 ise dur).
- Kapsam hunisi sonrası: kapsamdaki dosyaların en az %95'i okunur ve dizinde (extraction + chunk + embedding); bel kemiği belgeler (2020/20, 2013/11, 2016/21, 2011/13, Çalışma Talimatı, Sosyal Sigorta İşlemleri Yönetmeliği) %100; kalanlar nedeniyle listeli; sessiz boş metin 0.
- Mevcut set (`eval/retrieval/questions.json`): kanun tür içi R@5 ve gruplu R@10 27a tabanından en çok 0,01 düşük (Görev 26 canlı: 0,593 / 0,453).
- Ayrı set (yönetici tutar, yükleme öncesi yazıldı, uygulayıcı görmez; ≥ 20 soru): beklenen belge kendi tür listesinde ilk 5'te ≥ 0,60, ilk 10'da ≥ 0,75.
- `/kb/search` ortanca ≤ 0,8 sn yüklemeden sonra da.
- Canlı sohbet 6 soru (geçici kullanıcı): yeni türden 4 soruda beklenen belge okunur ≥ 3/4 ve atıf ≥ 2/4; 2 kanun sorusunda gerileme yok; "cevap verilemedi" 0; 5xx 0.

## Kapsam dışı
5510 / 7566 yeni metni ve sürüm bantları (Aşama 3), Yargıtay teyidi ve `Yargı Kararları/` klasörü (Aşama 4), Görüş (maskeleme), `Diğer mevzuat/` (makale, rehber; tek tek sınıflanır), KVKK kararı OCR'ı, `Kitaplar/`, `Denetmenlik/`, kaldırılan belgelerin ek listelerden tespiti (Aşama 3), yönetmelik sürüm geçmişi.

## Riskler
Pencere atfı kaba (belge + parça); kalabalık etkisi yeni türlerle (ayrı listeler bunun için); mülga ya da eski bir genel yazının cevaba girmesi (durum alanı ve etiket; hangisinin yürürlükte olduğu hukuki karar, İbrahim'e); embedding maliyeti (tahmin ~0,5 USD).
