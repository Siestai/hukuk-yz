# Görev 28: Test sürecinde model çağrıları abonelik OAuth token'ı ile

Durum: spec (2026-12-06). Sahip: Claude Code. Onay: Orhan (06.12.2026: test sürecinde eval ve chat OAuth ile; gerçek kullanıcıdan önce kaldırılır).
Bağlam: `docs/decisions.md` 2026-12-06 kaydı, `docs/tasks/17-agent-v1.md`, `services/agent/agent/llm.py`. Esin kaynağı: xbooks `agent-service` (`llm-gateway`, `key-pool`); kod kopyalanmaz, tasarım uyarlanır.
Skill'ler: `task-pr-hygiene`.

## Hedef

API bütçesi yokken ajan (chat ve eval) Claude abonelik token'ı (`sk-ant-oat…`, `claude setup-token`) ile çalışır. Token tanımlı değilse bugünkü davranış (API anahtarı) aynen sürer. Çağıran kod (`nodes.py`, `eval.py`) hangi kimlik bilgisiyle çalıştığını bilmez; seçim `Llm` içinde kalır.

## Kapsam

Yalnız `services/agent`. Chat ve eval aynı `Llm.run` yolundan geçtiği için tek değişiklik ikisini de kapsar.

1. **Deneme (koddan önce, sonucu PR açıklamasına):** gerçek token ile tek çağrı. Soru: Claude Code kimlik satırı sistem isteminin başına aynı metin içinde eklenince yetiyor mu, yoksa ayrı ilk blok mu olmalı? Ayrı blok gerekiyorsa istek gövdesindeki `system` alanı HTTP katmanında (istemcinin istek kancası) iki bloğa çevrilir. Deneme `strict=False` çıktı aracıyla ve iki kademenin modelleriyle yapılır.
2. **Ayarlar (`settings.py`, `LlmSettings`):**
   - `CLAUDE_CODE_OAUTH_TOKEN_1..N`: havuz, sırayla. Numarasız `CLAUDE_CODE_OAUTH_TOKEN` okunmaz (Claude Code'un kendi değişkeni; inceleme kararı, `docs/decisions.md`).
   - `CLAUDE_OAUTH_LIMIT_5H_n`, `CLAUDE_OAUTH_LIMIT_7D_n`: anahtar başına kullanım tavanı, 0–1; verilmezse 1.0. Sabit tavan (xbooks'taki haftaya yayılan dinamik tavan alınmaz: API yedeği olmadığı için haftanın başında testi durdurur).
   - `CLAUDE_OAUTH_PROBE_MODEL` (varsayılan hızlı kademenin modeli), `CLAUDE_OAUTH_PROBE_CACHE_SECONDS` (varsayılan 30).
   - Değerler `SecretStr`; loglara ve ize token ya da parçası yazılmaz, yalnız havuz sırası.
3. **Havuz (`agent/credentials.py`, yeni):**
   - Yoklama: `max_tokens: 1` isteği, `Authorization: Bearer`, `anthropic-beta: oauth-2025-04-20`; `anthropic-ratelimit-unified-5h-utilization`, `-7d-utilization`, `-7d-reset` başlıkları okunur. Başarılı sonuç anahtar başına önbelleklenir; başarısız sonuç önbelleklenmez.
   - Seçim: iki tavanın da altındaki ilk anahtar. 401/403 alan anahtar süreç boyunca devre dışı kalır ve WARNING yazılır.
   - Gerçek çağrı 429 dönerse o anahtar önbellek süresi kadar atlanır ve sıradaki anahtarla **bir kez** yeniden denenir.
4. **`Llm.run`:** yalnız `anthropic:` modellerinde havuza sorar.
   - Anahtar var: `AsyncAnthropic(auth_token=…, api_key=None)` + beta başlığı ile kurulan istemci `AnthropicProvider(anthropic_client=…)` üstünden verilir; sistem istemi kimlik satırıyla başlar (1. adımın sonucuna göre). SDK ortamdan `ANTHROPIC_API_KEY` almaz.
   - Havuz tanımlı ama uygun anahtar yok: `ANTHROPIC_API_KEY` varsa API modu; yoksa `StopRun` türünden `LlmUnavailable`. Düğümler bunu yutmaz; chat kullanıcıya "Model kotası doldu, daha sonra tekrar deneyin" olayını gönderir, eval koşuyu `quota_exhausted` ile durdurur ve o ana kadarki sonuçları yazar.
   - Havuz tanımsız: bugünkü yol, bayt bayt aynı istek.
   - Test modelleri (`TestModel`, `FunctionModel`) havuza hiç uğramaz.
5. **İz ve eval çıktısı:** düğüm kaydına `auth_mode` (`oauth` | `api`) ve `key_index` eklenir. Eval sonuç dosyası koşunun modunu yazar; karışık modlu koşu raporda işaretlenir. OAuth'ta `cost` API fiyatıyla hesaplanan **itibari** değerdir (gerçek fatura yok); `--budget-usd` aynı itibari değerle çalışmayı sürdürür.
6. **Başlangıç uyarısı:** havuz doluysa ajan açılışta tek WARNING yazar: "abonelik OAuth modu: yalnız test süreci (görev 28)".
7. **Belgeler:** `.env.example` (yer tutucular), `docs/deploy.md` (token nasıl üretilir, Dokploy'da hangi değişkene yazılır, nasıl geri alınır), AGENTS.md'de kısa bölüm.
8. **Testler** (ağ yok; `httpx.MockTransport`): `test_credentials.py` (tavan altı / üstü, önbellek, 401 devre dışı, 429 sonraki anahtar, başlık eksik), `test_llm.py` (OAuth isteğinde Bearer + beta başlığı var, `x-api-key` yok, sistem kimlik satırıyla başlıyor; havuz boşken istek değişmiyor; anahtar yok + API anahtarı yok → `LlmUnavailable`), `test_agent_settings.py`, `test_eval.py` (mod sonuç dosyasında, kota bitince koşu durur), `test_graph.py` (`LlmUnavailable` kullanıcıya kota mesajı olur).

## Kapsam dışı

- Kullanıcı başına harcama defteri ve aylık bütçe (ayrı görev; gerçek kullanıcıdan önce).
- Kullanıcıların kendi Claude hesabını bağlaması.
- `app` içindeki yükleme tespiti (`detect_llm.py`, varsayılan `none`) ve embedding'ler (OpenAI).
- İstem önbelleği (prompt caching).
- Redis / çok replikalı kira kaydı: ajan tek replika, çağrılar kısa.

## Kabul kriterleri

- `make lint`, `make typecheck`, `make test` yeşil; CI yeşil.
- Çevrimdışı: 8. maddedeki testler geçer; havuz tanımsızken mevcut testlerin hiçbiri değişmeden geçer.
- Canlı (Orhan'ın makinesi, `ANTHROPIC_API_KEY` **boş**, tek token): `python -m agent.eval --set eval/question_first.yaml --budget-usd <tavan>` cevap üretir; sonuç dosyasında mod `oauth`; logda token geçmez (`grep -c "sk-ant" <log>` → 0).
- Canlı chat: yerel yığında bir soru uçtan uca cevaplanır; düğüm kayıtlarında `auth_mode: oauth`.
- Tavan testi: `CLAUDE_OAUTH_LIMIT_5H_1=0` ile ajan chat'e `internal_error` + `reason: model_quota` olayı gönderir, eval `quota_exhausted` ile durur. (Kullanıcıya özel Türkçe kota mesajı `app` ve `web` değişikliği ister: takip işi, bu görevin kabulü değil; `docs/decisions.md` 2026-12-06.)

## Çıkış koşulu (gerçek kullanıcıdan önce)

- Token değişkenleri sunucudan silinir, ajan API anahtarıyla çalışır; bu görevin kodu ya kaldırılır ya da yalnız yerel geliştirmeye kapatılır (karar o gün).
- Temel eval seti API modunda yeniden koşulur: OAuth modunda sistem istemi kimlik satırı taşıdığı için test sürecindeki sonuçlar üretim tabanı sayılmaz.
- Gerçek kişisel veri içeren hiçbir soru abonelik hesabından geçmez (md. 31).

## Notlar Claude Code için

- Token yalnız `.env` (gitignored) ve Dokploy ortam değişkenlerinde durur. Repo herkese açık.
- Abonelik kotası Orhan'ın kendi Claude Code kullanımıyla ortaktır; tam eval koşusundan önce `--estimate` ile bak, 5 saatlik tavanı buna göre öner.
- xbooks'ta `maxRetries: 0` var (bir çağrı = bir deneme). Burada Pydantic AI'ın şema yeniden denemesi (`RETRIES = 2`) kalır; SDK'nın ağ yeniden denemesi OAuth istemcisinde kapatılır, 429 yönetimi havuzdadır.
