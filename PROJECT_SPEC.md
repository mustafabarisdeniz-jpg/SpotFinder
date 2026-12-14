# PROJE ŞARTNAMESİ VE MİMARİ TASARIM DOKÜMANI (PROJECT_SPEC.md – Final v1.0)

## 1. Proje Kimliği
* **Proje Başlığı:** SpotFinder – Kampüs ve Belediye Ortak Çalışma / Etkinlik Alanı Doluluk ve Eşleşme Platformu
* **Sürüm Durumu:** v1.0 (Sprint 1, Sprint 2, Sprint 3 ve Entegre Web Arayüzü Tamamlandı)
* **Proje Türü:** Kamu / Üniversite Operasyonel Karar Destek ve Topluluk Eşleşme Platformu (E-ticaret veya klasik CRUD bilgi sistemi değildir)
* **Hedef Kitle:**
  * **Birincil:** Üniversite öğrencileri (Örn: Dokuz Eylül Üniversitesi İİBF ve Tınaztepe yerleşkesi öğrencileri) ve belediye gençlik/etüt merkezi kullanıcıları.
  * **İkincil (Kurumsal/Yönetim):** Üniversite kütüphane daire başkanlıkları, belediye kültür/gençlik müdürlükleri ve kampüs çevresi yerel işletmeler.

---

## 2. Problemin Tanımı ve Projenin Amacı
Üniversite kütüphaneleri (özellikle vize/final dönemlerinde 7/24 açık olan merkez kütüphaneler) ve belediyelere ait gençlik/çalışma merkezlerinde yaşanan üç temel operasyonel sorunu çözmek amaçlanmaktadır:
1. **Boşuna Yol ve Zaman Kaybı:** Farklı yerleşkelerden (örneğin İİBF'den Tınaztepe Merkez Kütüphanesi'ne) giden öğrencilerin, kütüphane kapasitesinin dolu olduğunu kapıda öğrenip geri dönmesi.
2. **Hayalet Rezervasyon ve Masa İşgali:** Öğrencilerin masaya eşya bırakıp saatlerce yemeğe/kafeye gitmesi veya randevu alıp gelmemesi nedeniyle gerçek doluluğun gizlenmesi.
3. **Sosyal ve Akademik İzolasyon:** Aynı dersi çalışan, proje grubu arayan veya satranç/etkinlik arkadaşı bulmak isteyen öğrencilerin ortak alanlarda birbirini bulamaması.

**Çözüm:** Anlık doluluk takibi, QR kod doğrulamalı ve ulaşım gecikmesine duyarlı dinamik rezervasyon/mola sistemi, ödül odaklı **SpotRozet** öncelik modeli, geçmiş verilere dayalı yoğunluk tahmini ve masa bazlı çalışma arkadaşı (mikro-lobi) eşleşmesi sunan bütünleşik bir platform.

---

## 3. Teknoloji Yığını (Tech Stack)
* **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 (Async), `asyncpg`, `python-jose` (JWT), `passlib[bcrypt]`
* **Veritabanı:** PostgreSQL 15+ (Neon Cloud Serverless PostgreSQL – SSL & PgBouncer Pooler uyumlu)
* **Arka Plan Görevleri (Background Workers):** APScheduler (`AsyncIOScheduler` – her 1 dakikada bir süresi dolan giriş/mola oturumlarını işleyen, masaları boşa çıkaran ve SpotRozet puanlarını güncelleyen servis)
* **Frontend (Entegre Modern Web Arayüzü):** FastAPI üzerinden doğrudan kök dizinde (`GET /`) servis edilen tek sayfalık (SPA), mobil uyumlu modern HTML5 / CSS3 / Vanilla JS arayüzü (`static/index.html`, `static/styles.css`, `static/app.js`)
* **Versiyon Kontrolü & Proje Yönetimi:** Git, GitHub, Atlassian Jira (3 Sprint Scrum yönetimi)

---

## 4. İş Kuralları ve Akıllı Sistem Özellikleri (Core Business Logic)

### 1. Kurumsal Doğrulama (`.edu.tr`)
* Kullanıcılar yalnızca `.edu.tr` uzantılı kurumsal üniversite e-posta adresleri ile kayıt olabilir.

### 2. QR Check-in, Otobüs Gecikmesi Esnekliği (+10 dk) ve Hayalet Rezervasyon Önleme
* Rezervasyon başlangıç saatinden itibaren **15 dakika** içinde kullanıcı masadaki fiziksel QR kodu doğrulamazsa rezervasyon `APScheduler` tarafından otomatik olarak `CANCELLED_NO_SHOW` statüsüne geçirilir ve masa tekrar boşa (`AVAILABLE`) çıkarılır.
* **Otobüs Gecikmesi Esnekliği:** Kampüs içi ring veya belediye otobüsü gecikmelerinde öğrencinin mağdur olmaması için, öğrenci yoldayken (`PENDING_CHECKIN` durumunda ve standart 15 dk dolmadan) **tek seferlik +10 dakika** ek süre (`is_delay_used = True`, toplam 25 dakika giriş toleransı) alabilir.

### 3. Uzatılabilir Akıllı Mola Yönetimi (45 + 15 Dakika)
* Aktif oturumu (`ACTIVE`) olan öğrenci yemeğe/kahveye çıkarken **"45 dk Akıllı Mola Başlat"** özelliğini kullanır (`ON_BREAK`).
* Yemekhane sırası gibi yoğunluklarda öğrenci mola süresi dolmadan **tek seferlik +15 dakika mola uzatma** (`is_break_extended = True`, toplam 60 dakika) hakkını kullanabilir.
* Mola süresi içinde tekrar masa QR kodu okutulursa oturum `ACTIVE` durumuna döner; süre aşılırsa oturum `EXPIRED_BREAK` olarak sonlandırılır ve masa diğer öğrencilere açılır.

### 4. Yumuşatılmış, Ödül Odaklı SpotRozet Öncelik Puanı Sistemi
Katı cezalandırma yerine sorumlu topluluk davranışını teşvik eden dengeli bir puan ve rozet sistemi uygulanır (`reliability_score`: `0 – 100`, başlangıç: `100`):
* **Ödül Mekanizması (+2 Puan):** Masasına QR ile giriş yapıp işi bittiğinde `Check-out` yapan (erken çıkışla masayı diğer öğrencilere kazandıran) veya oturumunu kurallara uygun tamamlayan öğrenciye **+2 SpotRozet puanı** (maksimum `100`) verilir. Böylece olası aksaklıklarda düşen puanlar düzenli kullanımla telafi edilebilir.
* **Dengeleyici Kesintiler:** Giriş yapmama (`CANCELLED_NO_SHOW`): **-10 puan**; Mola süresi aşımı (`EXPIRED_BREAK`): **-5 puan**.
* **SpotRozet Kademeleri (`spot_badge`):**
  * `ALTIN_SPOT` (**90–100 Puan**): Öncelikli ve tam haklara sahip örnek kullanıcı.
  * `GUMUS_SPOT` (**70–89 Puan**): Standart tüm haklara sahip aktif kullanıcı.
  * `BRONZ_SPOT` (**30–69 Puan**): Hatırlatma/uyarı kademesi; kurallara uygun check-out ile hızla yükseltilebilir.
  * `KISITLI` (**0–29 Puan**): Tekrarlayan ihlal kademesi (`< 20` puan altında geçici yeni rezervasyon kısıtı uygulanır).

### 5. Çalışma Arkadaşı / Mikro-Lobi Eşleşmesi
* Çalışma alanları `SILENT` (Tam Sessiz), `COLLABORATIVE` (Ortak Çalışma) ve `EVENT_SOCIAL` (Sosyal Etkinlik / Satranç) olarak profillenir.
* Gürültü kirliliğini önlemek için `SILENT` salonlarda grup lobisi açılması sistem tarafından engellenir. `COLLABORATIVE` ve `EVENT_SOCIAL` masalarda aktif rezervasyonu olan öğrenci `#YBS_Algoritma`, `#MakroIktisat`, `#Satranc` gibi etiketlerle ve kontenjan belirleyerek mikro-lobi açabilir.
* Diğer öğrenciler etiket filtrelemesiyle açık lobileri bulup katılım isteği gönderir; lobi kurucusu onayladığında (`ACCEPTED`) kontenjan dolarsa lobi otomatik olarak kapanır (`is_open = False`).

### 6. Yoğunluk Tahmin Motoru ve En Yakın Sakin Tesis Önerisi (%85 Kuralı)
* Sistem `occupancy_logs` tablosundaki saatlik geçmiş doluluk verilerini, mevcut canlı doluluk trendini ve tesisin sınav haftası modunu (`is_exam_week_mode` çarpanı) analiz ederek gelecek **3 saat** için saatlik tahmini doluluk oranlarını hesaplar.
* Tahmini yoğunluk **%85'in üzerindeyse** yüksek yoğunluk uyarısı üretilir ve **Haversine coğrafi mesafe formülü** kullanılarak öğrenciye en yakın daha sakin kampüs kütüphanesi veya belediye gençlik merkezi otomatik olarak önerilir.

---

## 5. Maliyet Hesabı ve Kazanç / Sürdürülebilirlik Modeli

### A. Tahmini Geliştirme ve İşletme Maliyeti (İlk 1 Yıl - MVP & Pilot)
| Kalem | Açıklama | Aylık Maliyet | Yıllık Maliyet |
| :--- | :--- | :--- | :--- |
| **Geliştirme Ekibi (4 Kişi)** | Stajyer/Öğrenci Geliştirici Eforu (Açık kaynak & Akademik proje) | 0 ₺ (Ayni) | 0 ₺ |
| **Cloud Veritabanı (PostgreSQL)** | Neon / Supabase Free Tier (500 MB - 10.000 aktif öğrenci için yeterli) | 0 ₺ | 0 ₺ |
| **Backend & Entegre UI Hosting** | Render / Railway Starter Plan (Tek konteynerde FastAPI + Static SPA) | ~350 ₺ ($10) | 4.200 ₺ |
| **Alan Adı (Domain) & SSL** | `.com.tr` veya `.app` alan adı + Let's Encrypt ücretsiz SSL | ~50 ₺ | 600 ₺ |
| **Fiziksel QR Etiket Basımı** | 500 masa için dayanıklı PVC QR kod etiketleri | Tek Seferlik | 1.500 ₺ |
| **TOPLAM MALİYET** | | **~400 ₺/ay** | **6.300 ₺/yıl** |

### B. Kazanç ve Sürdürülebilirlik Modeli (B2B & B2G)
Öğrencilerden kullanım ücreti **alınmaz**; gelir modeli kurumsal ve yerel ekosistem üzerine kuruludur:
1. **B2G Kurumsal SaaS Lisanslama:** Üniversiteler ve belediyelere gençlik/etüt merkezleri için beyaz etiket (White-Label) yıllık yönetim paneli aboneliği (Kurum başı yıllık 35.000 ₺ – 60.000 ₺).
2. **Konum Bazlı Yerel İşletme Sponsorlukları (O2O Kupon Modeli):** Kütüphane doluluğu %85–%90 bandını aştığında veya öğrenci "Akıllı Mola" başlattığında, kampüs çevresindeki (Tınaztepe / Dokuzçeşmeler) anlaşmalı kafe ve kırtasiyelere yönlendirme kuponları sunulur.
3. **Anonim Kapasite ve Yoğunluk Analitiği Raporları:** Belediyelerin yeni etüt merkezi açacağı bölgeleri belirlemesi için anonim talep ısı haritası (heatmap) veri raporlaması.

---

## 6. Veritabanı Şeması (PostgreSQL - ERD Yapısı)

### 1. `users` (Kullanıcılar)
* `id`: UUID (PK)
* `full_name`: VARCHAR(100), NOT NULL
* `email`: VARCHAR(150), UNIQUE, NOT NULL (`.edu.tr`)
* `password_hash`: VARCHAR(255), NOT NULL
* `role`: ENUM(`STUDENT`, `ADMIN`, `STAFF`), DEFAULT `STUDENT`
* `department`: VARCHAR(100)
* `reliability_score`: INT, DEFAULT 100 (0-100 arası SpotRozet güven puanı; hesaplanan `spot_badge`: `ALTIN_SPOT`, `GUMUS_SPOT`, `BRONZ_SPOT`, `KISITLI`)
* `created_at`: TIMESTAMPTZ

### 2. `facilities` (Tesisler / Kütüphaneler / Gençlik Merkezleri)
* `id`: UUID (PK)
* `name`: VARCHAR(150), NOT NULL
* `campus_or_district`: VARCHAR(100)
* `latitude`: DECIMAL(9,6), `longitude`: DECIMAL(9,6)
* `total_capacity`: INT, NOT NULL
* `is_exam_week_mode`: BOOLEAN, DEFAULT FALSE
* `open_time`: TIME, `close_time`: TIME

### 3. `zones_and_spots` (Bölgeler ve Masalar/Koltuklar)
* `id`: UUID (PK)
* `facility_id`: UUID (FK -> `facilities.id`)
* `zone_name`: VARCHAR(100)
* `zone_type`: ENUM(`SILENT`, `COLLABORATIVE`, `EVENT_SOCIAL`)
* `spot_code`: VARCHAR(20), UNIQUE
* `qr_secret_token`: VARCHAR(255), UNIQUE
* `has_power_outlet`: BOOLEAN, DEFAULT TRUE
* `status`: ENUM(`AVAILABLE`, `RESERVED`, `OCCUPIED`, `ON_BREAK`, `MAINTENANCE`), DEFAULT `AVAILABLE`

### 4. `reservations` (Rezervasyonlar ve Oturumlar)
* `id`: UUID (PK)
* `user_id`: UUID (FK -> `users.id`)
* `spot_id`: UUID (FK -> `zones_and_spots.id`)
* `start_time`: TIMESTAMPTZ, NOT NULL
* `end_time`: TIMESTAMPTZ, NOT NULL
* `checked_in_at`: TIMESTAMPTZ, NULLABLE
* `break_started_at`: TIMESTAMPTZ, NULLABLE
* `is_delay_used`: BOOLEAN, DEFAULT FALSE (Tek seferlik +10 dk otobüs gecikmesi hakkı)
* `is_break_extended`: BOOLEAN, DEFAULT FALSE (Tek seferlik +15 dk mola uzatma hakkı)
* `status`: ENUM(`PENDING_CHECKIN`, `ACTIVE`, `ON_BREAK`, `COMPLETED`, `CANCELLED_NO_SHOW`, `EXPIRED_BREAK`)
* `created_at`: TIMESTAMPTZ

### 5. `study_lobbies` (Çalışma Arkadaşı / Mikro-Lobi Eşleşmeleri)
* `id`: UUID (PK)
* `reservation_id`: UUID (FK -> `reservations.id`)
* `host_user_id`: UUID (FK -> `users.id`)
* `topic_tag`: VARCHAR(50) (Örn: `#YBS_Algoritma`, `#MakroIktisat`, `#Satranc`)
* `description`: VARCHAR(255)
* `max_participants`: INT, DEFAULT 2
* `is_open`: BOOLEAN, DEFAULT TRUE

### 6. `lobby_participants` (Lobi Katılımcıları)
* `id`: UUID (PK)
* `lobby_id`: UUID (FK -> `study_lobbies.id`)
* `user_id`: UUID (FK -> `users.id`)
* `status`: ENUM(`REQUESTED`, `ACCEPTED`, `REJECTED`)

### 7. `occupancy_logs` (Yoğunluk Tahmini İçin Tarihsel Loglar)
* `id`: SERIAL (PK)
* `facility_id`: UUID (FK -> `facilities.id`)
* `recorded_at`: TIMESTAMPTZ
* `occupancy_percentage`: FLOAT
* `day_of_week`: INT (0-6)
* `hour_of_day`: INT (0-23)

---

## 7. API Endpoint ve Arayüz Mimarisi (FastAPI)

### Entegre Web Arayüzü & Sistem
* `GET /` – Tek sayfalık modern SpotFinder Web Arayüzü (`static/index.html`)
* `GET /docs` – Etkileşimli Swagger UI API Dokümantasyonu
* `GET /health` – Servis ve arka plan zamanlayıcı sağlık kontrolü

### Auth & Kullanıcı (`/api/v1/auth`, `/api/v1/users`)
* `POST /api/v1/auth/register` – `.edu.tr` doğrulamalı öğrenci kaydı
* `POST /api/v1/auth/login` – JWT Access Token üretimi
* `GET /api/v1/users/me` – Profil, `reliability_score` ve hesaplanan `spot_badge` (SpotRozet) bilgisi

### Tesisler, Masa Filtreleme & Yoğunluk Tahmini (`/api/v1/facilities`)
* `GET /api/v1/facilities` – Tüm tesislerin anlık doluluk oranı ve boş/rezerve/dolu/molada masa sayıları
* `GET /api/v1/facilities/{id}/spots` – Tesis içi masaların kat (`zone_name`), alan profili (`zone_type`), priz (`has_power_outlet`) ve durum (`status`) filtreli listesi
* `GET /api/v1/facilities/{id}/forecast` – Gelecek 3 saatlik yoğunluk tahmini ve `>%85` yoğunlukta Haversine mesafeli en yakın sakin tesis önerisi

### Rezervasyon, QR, Gecikme & Akıllı Mola (`/api/v1/reservations`)
* `POST /api/v1/reservations` – `SELECT ... FOR UPDATE` satır kilitli, tarih/saat çakışma ve SpotRozet kontrollü rezervasyon oluşturma
* `GET /api/v1/reservations` & `GET /api/v1/reservations/active` – Aktif/geçmiş rezervasyonları ve son giriş/mola sayaçlarını görüntüleme
* `POST /api/v1/reservations/{id}/checkin` – Masa `qr_token` doğrulaması ile oturumu başlatma veya moladan dönme
* `POST /api/v1/reservations/{id}/delay` – Yoldaki öğrenci için tek seferlik **+10 dk otobüs gecikmesi esnekliği**
* `POST /api/v1/reservations/{id}/break` – **45 dakikalık** akıllı mola başlatma
* `POST /api/v1/reservations/{id}/break/extend` – Aktif molaya tek seferlik **+15 dk uzatma hakkı**
* `POST /api/v1/reservations/{id}/break/end` – QR doğrulamasıyla molayı bitirme
* `POST /api/v1/reservations/{id}/checkout` – Erken çıkış, bağlı lobiyi kapatma, masayı boşa çıkarma ve **+2 SpotRozet ödül puanı**

### Çalışma Arkadaşı / Mikro-Lobi (`/api/v1/lobbies`)
* `POST /api/v1/lobbies` – Ortak/Sosyal alandaki aktif rezervasyon üzerine `#Etiket` ve kontenjanlı çalışma lobisi açma
* `GET /api/v1/lobbies` – Açık lobileri ders etiketine (`topic_tag`) ve tesise (`facility_id`) göre filtreleyip listeleme
* `GET /api/v1/lobbies/joined` – Öğrencinin katılımcı olarak yer aldığı aktif çalışma grubu oturumlarını listeleme
* `POST /api/v1/lobbies/{id}/join` – Lobiye katılım isteği gönderme
* `POST /api/v1/lobbies/{id}/leave` – Katılımcının kendi lobi/çalışma oturumundan çıkış yapması (check-out / ayrılma ve boş kontenjanı +1 artırma)
* `PATCH /api/v1/lobbies/{id}/participants/{user_id}` – Lobi kurucusunun katılım isteğini onaylaması (`ACCEPTED`) veya reddetmesi (`REJECTED`)

---

## 8. Tamamlanan Scrum / Sprint Yol Haritası
* **Sprint 1 (Tamamlandı):** Katmanlı FastAPI mimarisi, Neon Cloud SSL PostgreSQL bağlantısı, 7 SQLAlchemy async modeli, `.edu.tr` doğrulamalı JWT Auth sistemi ve 3 pilot tesis + 26 masa seed altyapısı.
* **Sprint 2 (Tamamlandı):** Anlık tesis doluluk ve masa filtreleme API'leri, `FOR UPDATE` kilitli rezervasyon motoru, QR check-in, +10 dk otobüs gecikmesi esnekliği, 45+15 dk akıllı mola yönetimi, SpotRozet kademeleri ve 1 dakikalık APScheduler otomasyonu.
* **Sprint 3 (Tamamlandı):** Mikro-Lobi çalışma arkadaşı eşleşme API'leri, `occupancy_logs` tabanlı yoğunluk tahmini ve `%85` üstü en yakın sakin tesis önerisi, tek tıkla demo girişli modern Türkçe Web Arayüzü (`GET /`) ve final dokümantasyon.
