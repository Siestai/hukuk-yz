# Retrieval eval, task 25a taban ölçümü (canlı, 2026-11-29 13:00 UTC)

Koşu: canlı app konteyneri, main 00f9ffa (#135), `python -m app.eval.retrieval --file questions.json --per-category`, as-of 2026-11-29, 18 soru, 42 beklenti. Arama davranışı değişmedi (25a yalnız ölçüm).

## Tek liste (bugünkü ajan araması)
- Genel: R@5 0,060, R@10 0,088, R@20 0,218, MRR 0,146
- Kanun beklentileri (tek listede): R@10 0,028
- Genelge: R@10 0,500 (2 beklenti)
- Karar: R@10 0,375 (9 beklenti)
- İlk 10 tür dağılımı: kanun %8, genelge %42, karar %51

## Tür başına ayrı arama (yalnız okunabilir beklentiler)
- Kanun: R@5 0,469, R@10 0,531, R@20 0,750, MRR 0,455 (22 beklenti)
- Genelge: R@10 0,500
- Karar: R@10 0,375

## Okunamayan beklenti
9/42 (beklenen madde high+medium bantta değil): 5510 m.102 (x4), m.80 (x2), m.57, m.35, 4857 m.63.

## Kabul karşılaştırması (spec 25a madde 4)
- R@10 0,074 ± 0,01 bekleniyordu, ölçülen 0,088: aralığın 0,004 üstünde. Olası neden: 25a künye başına tek sonuç sayıyor (aynı maddenin ikinci parçası artık ilk 10'da yer kaplamıyor); 0,074 eski sayımla ölçülmüştü.
- Okunamayan 9/42: tuttu.
- Tür içi kanun R@10 0,50 ± 0,03 bekleniyordu, ölçülen 0,531: sınırda (0,53).
- Eşik gevşetilmedi; sapma Orhan'a soruldu.

Ham çıktı: `loops/t25a-live-eval.log`.
