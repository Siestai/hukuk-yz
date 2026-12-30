# Görev 38: test döneminde `low` bant da okunur

Durum: spec (2026-12-30). Sahip: Claude Code. Onay: Orhan (WP grubu, 30.12.2026: "test dönemi hepsini kapsa").
Bağlam: `docs/decisions.md` 2026-11-22 (K1) ve 2026-12-30 kayıtları; `docs/deploy.md` "Test kaynakları (K1)".
Skill'ler: `task-pr-hygiene` (migration yok, UI yok).

## Hedef

İbrahim'in canlı sorusunda (trace 2456c8de) cevabı taşıyan maddeler KB'de `low` bantta olduğundan ajan okuyamadı. `KB_TEST_SOURCE_BANDS` `low` değerini de kabul eder; bant süzgeci tek yerde (app ayarı) kalır.

## Kapsam

1. `settings.py`: `TestBand` ve doğrulayıcı `low` kabul eder; tanınmayan değer yine hata verir. Ayar boşsa davranış aynı (yalnız onaylı).
2. Süzgeç tek yerden: `admin_acts.NEVER_READABLE` ve ajanın `model_named` okumasındaki `band != "low"` kalkar; search, statutes, documents, admin_acts, eval/retrieval yalnız ayardaki bantlara bakar. Ajan app'in döndürdüğüne güvenir.
3. `low` kaynak mevcut "onaysız (test)" işaretiyle gelir; yeni UI yok.
4. Korunanlar: `rejected` asla okunmaz; md. 4 (olay tarihinde yürürlükte sürüm, başlangıç tarihi bilinmeyen sürüm okunmaz); md. 25 kapısı.
5. `docs/decisions.md`, `docs/deploy.md`, `.env.example`; `eval/cases/IB-013.yaml` (+ `eval/question_types.yaml` QT-103).

## Kapsam dışı

Canlı ortam değişkeninin ayarlanması (deploy sırasında Orhan), UI rozeti, `low` kaynakların toplu incelenmesi, eval koşusu.

## Kabul kriterleri

- `test_settings.py`: `low` kabul, tanınmayan değer hata. `test_search.py`, `test_statutes.py`, `test_admin_acts.py`: `low` ayarda dönüyor, ayarda yokken dönmüyor, `rejected` hiçbir ayarda dönmüyor.
- `test_graph.py`: model adlı `low` kaynak okunur ve izde `unreviewed` olarak görünür.
- `make test`, lint, typecheck temiz.
