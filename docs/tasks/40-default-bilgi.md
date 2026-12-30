# Görev 40: varsayılan soru türü "bilgi"

Durum: uygulandı (2026-12-30). Sahip: Claude Code. Onay: Orhan (WP grubu, 30.12.2026, kök neden 3, önerilen seçenek).
Bağlam: `docs/decisions.md` 26b, #133, 154a, 154d kayıtları; `services/agent/agent/classify.py`.
Skill'ler: `task-pr-hygiene`.

## Kural (İbrahim)

"Hak kazanma koşulları soruluyorsa şartların sağlandığı varsayılır; ücret, askerlik, hizmet süresi gereksiz."

- Soru belirli bir kişinin gerçekleşmiş olayını anlatmıyorsa `bilgi`. Kişi tanımı (yaş, öğrenim, statü, "işe başlayan kişi") ve kuralın kapsamını belirleyen tarih (işe giriş, ilk sigortalılık) olay yapmaz; cevapta varsayım olarak kullanılır.
- Kural kalıbı ("faydalanabilir mi", "hangi şartlarda", "nelerdir", "hak kazanır mı") + birinci şahıs ya da gerçekleşmiş olay izi yok → `bilgi`; modelin `somut` demesi çevirmez.
- `olay` yalnız: birinci şahıs ya da belirli kişinin gerçekleşmiş olayı, önceki olay turunun devamı, kullanıcının kendi durumunu sorması. Mevcut case signal'lar korunur.
- `bilgi` cevabında eksik olgu sorulmaz; şartlar dal dal yazılır.

## Örnekler

| Soru | Beklenen tür | Karar |
|---|---|---|
| "19 yaşında lise öğrencisi sağlık hizmetlerinden faydalanabilir mi ailesi üzerinde" (30.12, trace 2456c8de) | `bilgi` | `code_rule`, önceki tur `olay` olsa da `yeni` soruda |
| "3.4.2006'da işe başlayan kişi emeklilik nedeniyle hangi şartlarda kıdem tazminatına hak kazanır" (05.12) | `bilgi` | `code_rule` (kapsam tarihi) |
| "Elden ücret verdiğim tespit edildi, asgari ücret desteği açısından sıkıntı yaşar mıyım" (kontrol) | `olay` | `code_case` |

## Değişiklik

- `classify.classify`: kural işaretli soru, ilişkisi `yeni` ise önceki tur `olay` olsa da kodla `bilgi`. Önceden önceki `olay` turu her yeni soruda kodu susturuyor, karar modelin `somut`una kalıyordu. `devam` ve ilişkisiz mesajlarda 26b güvenlik kuralı aynen durur ("Kaç gün gerekir?" olay turundan sonra modele kalır).
- `prompts.INTAKE_INSTRUCTIONS`: scope tanımı kişi tanımı ≠ olay diye netleşti. `GENERAL_DRAFT`: şartlar dal dal, eksik olgu sorulmaz.
- Test: `test_agent_classify.py` (üç örnek, her önceki tur türünde); `test_a_former_olay_turn_stays_a_trace_unless_the_question_is_new` ve `test_graph.py` QF-013 beklentisi gerekçeyle güncellendi (tür aynı, karar katmanı `model` → `code_rule`).
- Eval vakası bu görevde eklenmedi (IB-003 görev 38'de).
