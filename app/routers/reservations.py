import uuid

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.reservation import (
    QRCheckInRequest,
    ReservationCreateRequest,
    ReservationResponse,
)
from app.services.reservation_service import (
    apply_bus_delay,
    checkin_with_qr,
    checkout_reservation,
    create_reservation,
    extend_smart_break,
    list_user_reservations,
    start_smart_break,
)

router = APIRouter(
    prefix="/reservations", tags=["Reservations (Dinamik Rezervasyon, QR & Mola)"]
)


@router.post(
    "",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Çakışma ve SpotRozet Kontrollü Masa Rezervasyonu Oluştur",
    description=(
        "Seçilen masayı veritabanı seviyesinde kilitleyerek (`SELECT ... FOR UPDATE`) "
        "tarih/saat çakışmasını ve kullanıcının SpotRozet güven puanını kontrol eder. "
        "Başarılı olduğunda `PENDING_CHECKIN` statüsünde rezervasyon başlatır."
    ),
    responses={
        201: {"description": "Rezervasyon başarıyla oluşturuldu."},
        400: {"description": "Geçersiz tarih/saat aralığı veya bakımdaki masa."},
        403: {"description": "Yetersiz SpotRozet güven puanı (< 20)."},
        404: {"description": "Masa bulunamadı."},
        409: {"description": "Masa veya kullanıcı için zaman çakışması mevcut."},
    },
)
async def create_new_reservation(
    payload: ReservationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await create_reservation(db, current_user, payload)


@router.get(
    "",
    response_model=list[ReservationResponse],
    summary="Kullanıcının Aktif / Geçmiş Rezervasyonlarını Listele",
    description=(
        "Giriş yapan öğrencinin rezervasyonlarını döndürür. Varsayılan olarak yalnızca aktif "
        "(`PENDING_CHECKIN`, `ACTIVE`, `ON_BREAK`) oturumları listeler; `active_only=false` ile tüm geçmiş görülebilir."
    ),
)
async def get_my_reservations(
    active_only: bool = Query(
        default=True,
        description="True ise yalnızca aktif/bekleyen rezervasyonları, False ise tüm geçmişi listeler",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ReservationResponse]:
    return await list_user_reservations(db, current_user, active_only=active_only)


@router.get(
    "/active",
    response_model=list[ReservationResponse],
    summary="Aktif Rezervasyonlarımı Görüntüle",
    description="Öğrencinin devam eden (`PENDING_CHECKIN`, `ACTIVE`, `ON_BREAK`) tüm rezervasyonlarını listeler.",
)
async def get_my_active_reservations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ReservationResponse]:
    return await list_user_reservations(db, current_user, active_only=True)


@router.post(
    "/{id}/checkin",
    response_model=ReservationResponse,
    summary="QR Token ile Oturumu Aktifleştir (Check-in / Moladan Dönüş)",
    description=(
        "Masa üzerindeki fiziksel `qr_token` doğrulanarak `PENDING_CHECKIN` durumundaki rezervasyonu "
        "`ACTIVE` yapar ve masayı `OCCUPIED` durumuna geçirir. Eğer öğrenci `ON_BREAK` (molada) ise "
        "molayı sonlandırarak oturumu tekrar `ACTIVE` hale getirir."
    ),
    responses={
        200: {"description": "QR doğrulaması başarılı, oturum aktif."},
        400: {"description": "Hatalı QR token veya check-in zaman penceresi dışı."},
        403: {"description": "Rezervasyon başka bir kullanıcıya ait."},
        404: {"description": "Rezervasyon bulunamadı."},
    },
)
@router.post("/{id}/check-in", response_model=ReservationResponse, include_in_schema=False)
async def checkin_endpoint(
    payload: QRCheckInRequest,
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await checkin_with_qr(db, current_user, reservation_id, payload.qr_token)


@router.post(
    "/{id}/delay",
    response_model=ReservationResponse,
    summary="Otobüs Gecikmesi Esnekliği (+10 Dakika Ek Süre)",
    description=(
        "Kampüse/kütüphaneye yolda olan öğrenciye `PENDING_CHECKIN` durumundayken **tek seferlik** "
        "`+10 dakika` ek giriş (check-in) süresi tanımlar (toplam giriş toleransı 15 dakikadan 25 dakikaya çıkar)."
    ),
    responses={
        200: {"description": "+10 dakika gecikme esnekliği tanımlandı."},
        400: {"description": "Gecikme hakkı zaten kullanılmış veya giriş süresi dolmuş."},
        404: {"description": "Rezervasyon bulunamadı."},
    },
)
async def delay_checkin_endpoint(
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await apply_bus_delay(db, current_user, reservation_id)


@router.post(
    "/{id}/break",
    response_model=ReservationResponse,
    summary="45 Dakikalık Akıllı Mola Başlat",
    description=(
        "Aktif (`ACTIVE`) oturumu olan öğrencinin masasını kaybetmeden yemeğe/kahveye çıkabilmesi için "
        "**45 dakikalık** mola başlatır (`ON_BREAK`). Süre dolmadan masadaki QR tekrar okutulmalıdır."
    ),
    responses={
        200: {"description": "45 dakikalık mola başlatıldı."},
        400: {"description": "Oturum aktif değil."},
        404: {"description": "Rezervasyon bulunamadı."},
    },
)
@router.post("/{id}/break/start", response_model=ReservationResponse, include_in_schema=False)
async def start_break_endpoint(
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await start_smart_break(db, current_user, reservation_id)


@router.post(
    "/{id}/break/extend",
    response_model=ReservationResponse,
    summary="Akıllı Mola Süresini Uzat (+15 Dakika Tek Seferlik Hak)",
    description=(
        "Aktif molada (`ON_BREAK`) olan öğrenciye mola süresi dolmadan önce **tek seferlik** "
        "`+15 dakika` ek mola hakkı tanır (toplam mola süresi 45 dakikadan 60 dakikaya çıkar)."
    ),
    responses={
        200: {"description": "Mola süresi +15 dakika uzatıldı."},
        400: {"description": "Uzatma hakkı zaten kullanılmış, oturum molada değil veya süre dolmuş."},
        404: {"description": "Rezervasyon bulunamadı."},
    },
)
async def extend_break_endpoint(
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await extend_smart_break(db, current_user, reservation_id)


@router.post(
    "/{id}/break/end",
    response_model=ReservationResponse,
    summary="QR Okutarak Moladan Dön",
    description="Masa üzerindeki QR kodu doğrulayarak aktif molayı sonlandırır ve oturumu tekrar `ACTIVE` yapar.",
)
async def end_break_endpoint(
    payload: QRCheckInRequest,
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await checkin_with_qr(db, current_user, reservation_id, payload.qr_token)


@router.post(
    "/{id}/checkout",
    response_model=ReservationResponse,
    summary="Erken Çıkış / Check-out (Masayı Boşa Çıkar)",
    description=(
        "Oturumu sonlandırarak (`COMPLETED`) masayı anında diğer öğrencilerin kullanımına (`AVAILABLE`) açar. "
        "QR check-in yapmış öğrencilere kurallara uygun çıkış ödülü olarak **+2 SpotRozet puanı** (maks. 100) kazandırır."
    ),
    responses={
        200: {"description": "Çıkış yapıldı ve masa boşa çıkarıldı."},
        400: {"description": "Rezervasyon zaten tamamlanmış veya iptal edilmiş."},
        404: {"description": "Rezervasyon bulunamadı."},
    },
)
async def checkout_endpoint(
    reservation_id: uuid.UUID = Path(..., alias="id", description="Rezervasyon UUID kimliği"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReservationResponse:
    return await checkout_reservation(db, current_user, reservation_id)
