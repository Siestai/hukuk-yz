/**
 * The legal texts of the closed beta, as data (legal content is data, not UI text: frontend-ui).
 * Carried over from the draft `hukuk-metinleri/v1-taslak.md` (sections 1 and 2) without changing
 * its legal content. The draft's internal notes (open questions, product facts, the decision
 * list) are not part of it. Every `(belirlenecek)` is a placeholder of the draft that waits for
 * a decision. Both texts are drafts until the legal review (docs/decisions.md, 2026-12-15).
 */

/** What a placeholder of the draft shows until its value is decided. */
const TBD = "(belirlenecek)";

export type Block =
    | { kind: "p"; text: string }
    | { kind: "list"; items: string[] }
    | { kind: "lettered"; items: string[] };

export type Section = { id: string; heading: string; blocks: Block[] };

export type LegalText = {
    slug: "kvkk" | "kullanim-sartlari";
    title: string;
    updated: string;
    sections: Section[];
};

const p = (text: string): Block => ({ kind: "p", text });
const list = (...items: string[]): Block => ({ kind: "list", items });
const lettered = (...items: string[]): Block => ({ kind: "lettered", items });

export const PRIVACY_NOTICE: LegalText = {
    slug: "kvkk",
    title: "Glarus Kişisel Verilerin İşlenmesine İlişkin Aydınlatma Metni",
    updated: TBD,
    sections: [
        {
            id: "veri-sorumlusu",
            heading: "Veri sorumlusu",
            blocks: [
                p(
                    `Bu metin, 6698 sayılı Kişisel Verilerin Korunması Kanunu'nun ("KVKK") 10. maddesi uyarınca, veri sorumlusu sıfatıyla ${TBD} ("Siestai") tarafından hazırlanmıştır. Başvuru ve sorular için: ${TBD}.`,
                ),
            ],
        },
        {
            id: "islenen-veriler",
            heading: "İşlenen kişisel veriler",
            blocks: [
                list(
                    "Kimlik ve iletişim: ad soyad (görünen ad), e-posta adresi.",
                    "Hesap ve güvenlik: rol, parolanın geri döndürülemez özeti, hesap açılış ve son giriş zamanı, oturum kayıtları, giriş denemeleri ve bu denemelerin IP adresi.",
                    "Kullanım içeriği: Glarus'a yazdığınız sorular, size verilen cevaplar, sohbet başlıkları, bıraktığınız puan, yorum ve düzeltmeler.",
                    "Teknik kayıtlar: cevap süresi, kullanılan model ve işlem miktarı gibi soru içeriği taşımayan kayıtlar.",
                ),
                p(
                    "Sorularınıza kendinizin ya da üçüncü kişilerin (işçi, işveren, müvekkil) kimliğini belirleyen bilgi (ad, T.C. kimlik no, SGK sicil no, adres, sağlık bilgisi vb.) yazmamanızı rica ederiz. Glarus bu bilgilere ihtiyaç duymadan cevap verecek şekilde tasarlanmıştır. Yine de yazılması hâlinde bu bilgiler sohbet içeriğinin parçası olarak aşağıdaki amaçlarla işlenir.",
                ),
            ],
        },
        {
            id: "amaclar",
            heading: "İşleme amaçları",
            blocks: [
                list(
                    "Davetli hesabınızın açılması, girişin sağlanması ve hesabın güvenliği,",
                    "Sorularınıza kaynaklı cevap üretilmesi ve sohbet geçmişinizin size gösterilmesi,",
                    "Kapalı beta kapsamında cevap kalitesinin ölçülmesi ve geliştirilmesi (geri bildirimlerinizin incelenmesi dahil),",
                    "Kullanım kotasının uygulanması ve kötüye kullanımın önlenmesi,",
                    "Hukuki yükümlülüklerin yerine getirilmesi ve olası uyuşmazlıklarda hakların korunması.",
                ),
            ],
        },
        {
            id: "yontem-ve-sebepler",
            heading: "Toplama yöntemi ve hukuki sebepler",
            blocks: [
                p(
                    "Kişisel verileriniz; hesabınız açılırken tarafımıza ilettiğiniz bilgilerden, Glarus'u kullanırken yazdıklarınızdan ve sistemin otomatik tuttuğu güvenlik kayıtlarından, elektronik ortamda toplanır. Hukuki sebepler (KVKK m.5/2):",
                ),
                lettered(
                    "(c) bir sözleşmenin kurulması veya ifasıyla doğrudan ilgili olması (hesap, sohbet, cevap üretimi, kota),",
                    "(ç) veri sorumlusunun hukuki yükümlülüğünü yerine getirmesi (güvenlik ve kayıt yükümlülükleri),",
                    "(e) bir hakkın tesisi, kullanılması veya korunması,",
                    "(f) ilgili kişinin temel hak ve özgürlüklerine zarar vermemek kaydıyla veri sorumlusunun meşru menfaati (güvenlik kayıtları, kalite ölçümü).",
                ),
            ],
        },
        {
            id: "aktarim",
            heading: "Aktarım",
            blocks: [
                p(
                    "Kişisel verileriniz yalnız yukarıdaki amaçlarla ve gerekli ölçüde şu alıcılara aktarılır:",
                ),
                list(
                    `Barındırma ve ağ hizmeti: sunucularımız ${TBD} konumundadır (Avrupa Birliği); ağ trafiği Cloudflare üzerinden geçer.`,
                    "Yapay zekâ hizmet sağlayıcıları (yurt dışı): cevabın üretilmesi için sorunuz, sohbet bağlamı ve ilgili mevzuat/içtihat parçaları Anthropic PBC'ye (ABD); sorunuzun arama için sayısal temsile (embedding) dönüştürülmesi amacıyla soru metni OpenAI'ye (ABD) gönderilir.",
                    "Yetkili kamu kurum ve kuruluşları: kanunen yetkili mercilerin talebi hâlinde.",
                ),
                p(`Yurt dışına aktarım KVKK m.9 kapsamında ${TBD} ile yapılır.`),
            ],
        },
        {
            id: "saklama",
            heading: "Saklama süresi",
            blocks: [
                list(
                    `Hesap verileri: hesap açık kaldığı sürece, kapanıştan sonra ${TBD}.`,
                    `Sohbet ve geri bildirimler: hesap açık kaldığı sürece ya da siz silene kadar; kapalı beta sona erdiğinde ${TBD} içinde silinir veya anonim hâle getirilir.`,
                    `Giriş denemeleri ve güvenlik kayıtları: ${TBD}.`,
                ),
                p("Süre dolunca veriler silinir, yok edilir ya da anonim hâle getirilir."),
            ],
        },
        {
            id: "haklar",
            heading: "Haklarınız (KVKK m.11)",
            blocks: [
                p("Veri sorumlusuna başvurarak:"),
                lettered(
                    "a) kişisel verinizin işlenip işlenmediğini öğrenme,",
                    "b) işlenmişse buna ilişkin bilgi talep etme,",
                    "c) işlenme amacını ve amacına uygun kullanılıp kullanılmadığını öğrenme,",
                    "ç) yurt içinde veya yurt dışında aktarıldığı üçüncü kişileri bilme,",
                    "d) eksik veya yanlış işlenmişse düzeltilmesini isteme,",
                    "e) KVKK m.7'deki şartlar çerçevesinde silinmesini veya yok edilmesini isteme,",
                    "f) (d) ve (e) bentlerindeki işlemlerin aktarıldığı üçüncü kişilere bildirilmesini isteme,",
                    "g) münhasıran otomatik sistemlerle analiz edilmesi suretiyle aleyhinize bir sonucun ortaya çıkmasına itiraz etme,",
                    "ğ) kanuna aykırı işleme sebebiyle zarara uğramanız hâlinde zararın giderilmesini talep etme",
                ),
                p("haklarına sahipsiniz."),
                p(
                    `Başvurunuzu ${TBD} adresine, kayıtlı e-posta adresinizden ya da Veri Sorumlusuna Başvuru Usul ve Esasları Hakkında Tebliğ'de sayılan diğer yollarla iletebilirsiniz. Başvurular en geç 30 gün içinde ücretsiz sonuçlandırılır (KVKK m.13).`,
                ),
            ],
        },
    ],
};

/** The terms are a numbered list; each clause has a bold lead and its text. */
const CLAUSES: { id: string; heading: string; text: string }[] = [
    {
        id: "taraflar",
        heading: "Taraflar ve kapsam",
        text: `Bu şartlar, ${TBD} ("Siestai") ile Glarus kapalı betasına davet edilerek hesap açılan kullanıcı arasındadır. Hesabı ilk girişte bu şartları kabul ederek kullanırsınız.`,
    },
    {
        id: "hizmet",
        heading: "Hizmet",
        text: "Glarus, iş ve sosyal güvenlik mevzuatı, içtihat ve idari düzenlemeler üzerinde kaynak gösteren bir araştırma yardımcısıdır. Kapalı beta sürümüdür: özellikler değişebilir, hizmet kesintiye uğrayabilir, önceden bildirimle sona erdirilebilir.",
    },
    {
        id: "hesap",
        heading: "Davetli hesap",
        text: `Hesap kişiseldir; başkasıyla paylaşılmaz, devredilmez. Parolanızın gizliliğinden siz sorumlusunuz. Yetkisiz kullanım fark ederseniz ${TBD} adresine bildirirsiniz.`,
    },
    {
        id: "ucret-ve-kota",
        heading: "Ücret ve kota",
        text: "Beta süresince hizmet ücretsizdir. Kullanıcı başına günlük soru sınırı uygulanır; sınır dolunca ertesi gün yenilenir. Sınır önceden bildirilmeksizin değiştirilebilir.",
    },
    {
        id: "kurallar",
        heading: "Kullanım kuralları",
        text: "Glarus'u hukuka aykırı amaçla, başkalarının haklarını ihlal edecek şekilde, otomatik toplu sorgu (bot, kazıma) yoluyla ya da sistemi aşırı yükleyecek biçimde kullanamazsınız. Sorularınıza gerekmedikçe kişisel veri yazmazsınız (Aydınlatma Metni, İşlenen kişisel veriler).",
    },
    {
        id: "cevaplar",
        heading: "Cevapların niteliği",
        text: "Cevaplar yapay zekâ yardımıyla üretilir; hukuki görüş, avukatlık ya da müşavirlik hizmeti değildir. Ayrıntı: Sorumluluk Reddi.",
    },
    {
        id: "fikri-haklar",
        heading: "Fikri haklar",
        text: "Glarus'un yazılımı, arayüzü ve marka unsurları Siestai'ye aittir. Cevaplarda yer alan mevzuat ve yargı kararları kamuya açık kaynaklardır; kaynak bağlantısı ve künyesiyle gösterilir. Cevapları kendi mesleki işinizde kullanabilirsiniz; Glarus'u ya da cevaplarını toplu olarak çoğaltıp başka bir hizmet olarak sunamazsınız.",
    },
    {
        id: "geri-bildirim",
        heading: "Geri bildirim",
        text: "Bıraktığınız puan, yorum ve düzeltmeler hizmeti geliştirmek için kullanılır; bunlar için ayrıca bedel talep edilmez.",
    },
    {
        id: "askiya-alma",
        heading: "Askıya alma ve sona erme",
        text: `Bu şartlara aykırılık hâlinde hesap askıya alınabilir veya kapatılabilir. Hesabınızın kapatılmasını istediğinizde ${TBD} adresine yazarsınız; verileriniz Aydınlatma Metni'ndeki saklama süresi bölümüne göre silinir.`,
    },
    {
        id: "sorumluluk",
        heading: "Sorumluluğun sınırı",
        text: "Siestai, kanunun izin verdiği ölçüde, cevapların kullanılmasından doğan doğrudan ya da dolaylı zararlardan sorumlu değildir. Kast ve ağır kusur hâlleri saklıdır.",
    },
    {
        id: "degisiklik",
        heading: "Değişiklik",
        text: "Şartlar güncellenebilir; önemli değişiklik girişte gösterilir ve yeniden kabul istenir.",
    },
    {
        id: "hukuk-ve-yetki",
        heading: "Uygulanacak hukuk ve yetki",
        text: `Türk hukuku uygulanır. Uyuşmazlıklarda ${TBD} mahkemeleri ve icra daireleri yetkilidir.`,
    },
    {
        id: "iletisim",
        heading: "İletişim",
        text: TBD,
    },
];

export const TERMS_OF_USE: LegalText = {
    slug: "kullanim-sartlari",
    title: "Glarus Kapalı Beta Kullanım Şartları",
    updated: TBD,
    sections: CLAUSES.map(({ id, heading, text }) => ({ id, heading, blocks: [p(text)] })),
};
