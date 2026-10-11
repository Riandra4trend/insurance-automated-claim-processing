"""Bilingual (Bahasa Indonesia / English) catalog for reason codes, statuses, guidance and message templates.

Every check, flag and recommendation reason carries a code + params; text is rendered here so the UI, the
narrative fallback and customer messages stay consistent. Params are formatted with format_value().
"""
from __future__ import annotations

import string
from typing import Any

from app.normalize.money import format_idr

Bi = dict[str, str]  # {"id": ..., "en": ...}


def _b(id_: str, en: str) -> Bi:
    return {"id": id_, "en": en}


# code -> (title, message template)
CODES: dict[str, tuple[Bi, Bi]] = {
    # --- completeness -------------------------------------------------------------------------
    "DOC_MISSING": (_b("Dokumen wajib belum ada", "Required document missing"), _b("{item} belum diunggah.", "{item} has not been uploaded.")),
    "DOC_OPTIONAL_MISSING": (_b("Dokumen opsional belum ada", "Optional document missing"), _b("{item} (opsional) belum diunggah.", "{item} (optional) has not been uploaded.")),
    "DOC_PRESENT": (_b("Dokumen lengkap", "Document present"), _b("{item} sudah diterima.", "{item} received.")),
    "CHECKLIST_COMPLETE": (_b("Dokumen lengkap", "All required documents received"), _b("Semua dokumen wajib sudah diterima.", "All required documents have been received.")),
    # --- quality ------------------------------------------------------------------------------
    "QUALITY_BLURRY": (_b("Foto buram", "Blurry image"), _b("{item} buram; mohon foto ulang dengan kamera stabil.", "{item} is blurry; please retake holding the camera steady.")),
    "QUALITY_GLARE": (_b("Pantulan cahaya", "Glare"), _b("Ada pantulan cahaya pada {item}; hindari lampu/kilat langsung.", "{item} has glare; avoid direct light or flash.")),
    "QUALITY_TOO_DARK": (_b("Terlalu gelap", "Too dark"), _b("{item} terlalu gelap; foto di tempat yang lebih terang.", "{item} is too dark; retake in better light.")),
    "QUALITY_OVEREXPOSED": (_b("Terlalu terang", "Overexposed"), _b("{item} terlalu terang/putih.", "{item} is washed out.")),
    "QUALITY_CROPPED": (_b("Terpotong", "Cropped"), _b("Sebagian {item} tampak terpotong; pastikan seluruh dokumen masuk bingkai.", "Part of {item} appears cut off; keep the whole document in frame.")),
    "QUALITY_LOW_RESOLUTION": (_b("Resolusi rendah", "Low resolution"), _b("Resolusi {item} terlalu rendah ({value}px).", "{item} resolution is too low ({value}px).")),
    "QUALITY_UNREADABLE": (_b("Tidak terbaca", "Unreadable"), _b("Teks pada {item} tidak dapat dibaca.", "Text on {item} cannot be read.")),
    # --- classification / duplicates -----------------------------------------------------------
    "DECLARED_TYPE_MISMATCH": (_b("Jenis dokumen berbeda", "Document type differs"), _b("Diunggah sebagai {declared} tetapi terdeteksi sebagai {detected}.", "Uploaded as {declared} but detected as {detected}.")),
    "LOW_CLASSIFICATION_CONFIDENCE": (_b("Jenis dokumen tidak pasti", "Uncertain document type"), _b("Halaman {page} sulit dikenali ({confidence}).", "Page {page} could not be classified confidently ({confidence}).")),
    "DUP_FILE_SAME_CLAIM": (_b("File ganda", "Duplicate file"), _b("{item} sudah pernah diunggah pada klaim ini.", "{item} was already uploaded to this claim.")),
    "DUP_PAGE_SAME_CLAIM": (_b("Halaman ganda", "Duplicate page"), _b("Halaman yang hampir sama muncul lebih dari sekali.", "A near-identical page appears more than once.")),
    "DOC_REUSED_OTHER_CLAIM": (_b("Dokumen dipakai di klaim lain", "Document reused from another claim"), _b("{doc_type} identik dengan dokumen pada klaim {other_claim}.", "{doc_type} matches a document in claim {other_claim}.")),
    "PHOTO_REUSED_OTHER_CLAIM": (_b("Foto dipakai di klaim lain", "Photo reused from another claim"), _b("Foto kerusakan sama dengan foto pada klaim {other_claim} (jarak hash {distance}).", "Damage photo matches a photo in claim {other_claim} (hash distance {distance}).")),
    # --- extraction -----------------------------------------------------------------------------
    "FIELD_MISSING": (_b("Data kunci tidak ditemukan", "Key field missing"), _b("{field} tidak ditemukan pada {doc_type}.", "{field} was not found on the {doc_type}.")),
    "FIELD_LOW_CONFIDENCE": (_b("Keyakinan rendah", "Low-confidence field"), _b("{field} pada {doc_type} perlu dicek ({confidence}).", "{field} on the {doc_type} needs verification ({confidence}).")),
    "NIK_INVALID": (_b("Struktur NIK tidak valid", "Invalid NIK structure"), _b("NIK tidak sesuai struktur ({errors}).", "NIK fails structural validation ({errors}).")),
    "NIK_BIRTHDATE_MISMATCH": (_b("Tanggal lahir NIK berbeda", "NIK birth date mismatch"), _b("Tanggal lahir di NIK ({nik_date}) berbeda dengan KTP ({printed_date}).", "Birth date encoded in NIK ({nik_date}) differs from the printed date ({printed_date}).")),
    "NIK_GENDER_MISMATCH": (_b("Jenis kelamin NIK berbeda", "NIK gender mismatch"), _b("Kode jenis kelamin di NIK tidak sesuai KTP.", "Gender encoded in NIK does not match the KTP.")),
    "PLATE_INVALID_FORMAT": (_b("Format pelat tidak valid", "Invalid plate format"), _b("Nomor polisi '{value}' tidak sesuai format.", "Plate '{value}' is not a valid format.")),
    "CHASSIS_INVALID_FORMAT": (_b("Format nomor rangka tidak standar", "Non-standard chassis number"), _b("Nomor rangka '{value}' tidak berformat VIN 17 karakter.", "Chassis number '{value}' is not a 17-character VIN.")),
    "DATE_INVALID": (_b("Tanggal tidak valid", "Invalid date"), _b("{field} tidak dapat dibaca sebagai tanggal.", "{field} could not be read as a date.")),
    "EXTRACTION_NEEDS_HUMAN": (_b("Ekstraksi perlu dicek", "Extraction needs a human"), _b("Hasil ekstraksi otomatis {doc_type} tidak valid; mohon diisi/dicek manual.", "Automatic extraction of the {doc_type} failed validation; please review manually.")),
    # --- arithmetic -----------------------------------------------------------------------------
    "ARITH_LINE_TOTAL_MISMATCH": (_b("Perhitungan baris salah", "Line total mismatch"), _b("{doc_type} baris {line}: {qty} x {unit_price} ≠ {total}.", "{doc_type} line {line}: {qty} x {unit_price} ≠ {total}.")),
    "ARITH_SUBTOTAL_MISMATCH": (_b("Subtotal tidak sesuai", "Subtotal mismatch"), _b("Jumlah baris {doc_type} {computed} ≠ subtotal {stated}.", "{doc_type} lines sum to {computed} but subtotal says {stated}.")),
    "ARITH_TAX_MISMATCH": (_b("PPN tidak sesuai", "Tax mismatch"), _b("PPN {stated} tidak sesuai tarif yang berlaku atas {base}.", "Tax {stated} does not match an accepted rate on {base}.")),
    "ARITH_TOTAL_MISMATCH": (_b("Total tidak sesuai", "Total mismatch"), _b("Total {doc_type} {stated} ≠ perhitungan {computed}.", "{doc_type} total {stated} ≠ computed {computed}.")),
    "ARITH_OK": (_b("Perhitungan sesuai", "Arithmetic verified"), _b("Perhitungan {doc_type} sesuai.", "{doc_type} arithmetic is consistent.")),
    "TERBILANG_MISMATCH": (_b("Terbilang tidak sesuai", "Amount in words mismatch"), _b("Terbilang ({words}) ≠ angka ({amount}).", "Amount in words ({words}) ≠ figure ({amount}).")),
    "TERBILANG_MATCH": (_b("Terbilang sesuai", "Amount in words matches"), _b("Terbilang sesuai dengan angka.", "Amount in words matches the figure.")),
    # --- consistency ----------------------------------------------------------------------------
    "NAME_MISMATCH_KTP_POLICY": (_b("Nama KTP ≠ polis", "KTP name ≠ policy"), _b("Nama KTP '{a}' tidak cocok dengan tertanggung '{b}' (skor {score}).", "KTP name '{a}' does not match insured '{b}' (score {score}).")),
    "NAME_PARTIAL_KTP_POLICY": (_b("Nama KTP mirip polis", "KTP name partially matches policy"), _b("Nama KTP '{a}' hanya mirip dengan '{b}' (skor {score}).", "KTP name '{a}' only partially matches '{b}' (score {score}).")),
    "NAME_MATCH_KTP_POLICY": (_b("Nama KTP sesuai polis", "KTP name matches policy"), _b("Nama KTP sesuai dengan tertanggung.", "KTP name matches the insured.")),
    "NAME_INSURED_COMPANY": (_b("Tertanggung perusahaan", "Insured is a company"), _b("Tertanggung adalah badan usaha; nama pengemudi bisa berbeda.", "The insured is a company; driver names may differ.")),
    "NAME_MISMATCH_SIM_DRIVER": (_b("Nama SIM ≠ pengemudi", "SIM name ≠ driver"), _b("Nama di SIM '{a}' berbeda dengan pengemudi '{b}'.", "SIM holder '{a}' differs from the stated driver '{b}'.")),
    "NAME_MATCH_SIM_DRIVER": (_b("SIM sesuai pengemudi", "SIM matches driver"), _b("Nama di SIM sesuai dengan pengemudi.", "SIM holder matches the stated driver.")),
    "BANK_HOLDER_MISMATCH": (_b("Pemilik rekening berbeda", "Bank account holder differs"), _b("Rekening atas nama '{a}', bukan penggugat '{b}'.", "Payout account belongs to '{a}', not the claimant '{b}'.")),
    "PLATE_MISMATCH_STNK_POLICY": (_b("Nopol STNK ≠ polis", "STNK plate ≠ policy"), _b("Nomor polisi STNK {a} berbeda dengan polis {b}.", "STNK plate {a} differs from policy plate {b}.")),
    "PLATE_MATCH_STNK_POLICY": (_b("Nopol sesuai polis", "Plate matches policy"), _b("Nomor polisi STNK sesuai dengan polis.", "STNK plate matches the policy.")),
    "CHASSIS_MISMATCH_STNK_POLICY": (_b("No. rangka STNK ≠ polis", "STNK chassis ≠ policy"), _b("Nomor rangka STNK {a} berbeda dengan polis {b}.", "STNK chassis {a} differs from policy {b}.")),
    "CHASSIS_NEAR_STNK_POLICY": (_b("No. rangka hampir sama", "Chassis nearly matches"), _b("Nomor rangka berbeda 1 karakter (kemungkinan salah baca): {a} / {b}.", "Chassis numbers differ by one character (likely OCR): {a} / {b}.")),
    "CHASSIS_MATCH_STNK_POLICY": (_b("No. rangka sesuai polis", "Chassis matches policy"), _b("Nomor rangka STNK sesuai dengan polis.", "STNK chassis number matches the policy.")),
    "PLATE_MISMATCH_PHOTO_STNK": (_b("Nopol di foto ≠ STNK", "Photo plate ≠ STNK"), _b("Pelat terbaca di foto {a} berbeda dengan STNK {b}.", "Plate read in photo {a} differs from STNK {b}.")),
    "PLATE_MATCH_PHOTO_STNK": (_b("Nopol di foto sesuai", "Photo plate matches"), _b("Pelat di foto sesuai dengan STNK.", "Plate in photos matches the STNK.")),
    "CHASSIS_MISMATCH_PHOTO_STNK": (_b("No. rangka foto ≠ STNK", "Photo chassis ≠ STNK"), _b("Nomor rangka di foto {a} berbeda dengan STNK {b}.", "Chassis in photo {a} differs from STNK {b}.")),
    "CHASSIS_NEAR_PHOTO_STNK": (_b("No. rangka foto hampir sama", "Photo chassis nearly matches"), _b("Nomor rangka di foto berbeda 1 karakter dengan STNK.", "Chassis in photo differs from STNK by one character.")),
    "CHASSIS_MATCH_PHOTO_STNK": (_b("No. rangka foto sesuai", "Photo chassis matches"), _b("Nomor rangka di foto sesuai dengan STNK.", "Chassis number in photo matches the STNK.")),
    "DATE_MISMATCH_FORM_POLICE": (_b("Tanggal kejadian berbeda", "Incident dates differ"), _b("Tanggal di formulir dan laporan polisi berbeda {days} hari.", "Claim form and police report dates differ by {days} days.")),
    "DATE_MISMATCH_FORM_CLAIM": (_b("Tanggal formulir berbeda", "Form date differs"), _b("Tanggal di formulir klaim berbeda dengan yang dilaporkan ({days} hari).", "Date on the claim form differs from the reported date ({days} days).")),
    "INVOICE_EXCEEDS_ESTIMATE": (_b("Invoice melebihi estimasi", "Invoice exceeds estimate"), _b("Invoice {invoice} melebihi estimasi {estimate} ({ratio}).", "Invoice {invoice} exceeds the estimate {estimate} ({ratio}).")),
    "LOCATION_MISMATCH_FORM_POLICE": (_b("Lokasi berbeda", "Location differs"), _b("Lokasi di formulir dan laporan polisi tidak cocok (skor {score}).", "Claim form and police report locations differ (score {score}).")),
    "VEHICLE_INCONSISTENT_ACROSS_PHOTOS": (_b("Kendaraan berbeda antar foto", "Different vehicles across photos"), _b("Foto-foto tampak menunjukkan kendaraan yang berbeda ({detail}).", "Photos appear to show different vehicles ({detail}).")),
    "COLOR_MISMATCH_PHOTO_STNK": (_b("Warna ≠ STNK", "Colour ≠ STNK"), _b("Warna di foto ({a}) berbeda dengan STNK ({b}).", "Colour in photos ({a}) differs from STNK ({b}).")),
    # --- coverage -------------------------------------------------------------------------------
    "COV_POLICY_NOT_FOUND": (_b("Polis tidak ditemukan", "Policy not found"), _b("Nomor polis {policy_number} tidak ditemukan di sistem inti.", "Policy {policy_number} was not found in the core system.")),
    "COV_POLICY_INACTIVE": (_b("Polis tidak aktif", "Policy not active"), _b("Status polis: {status}.", "Policy status is {status}.")),
    "COV_POLICY_FROM_CACHE": (_b("Data polis dari cache", "Policy data from cache"), _b("Sistem inti tidak tersedia; memakai data polis tersimpan ({fetched_at}).", "Core system unavailable; using cached policy data ({fetched_at}).")),
    "COV_OUTSIDE_PERIOD": (_b("Di luar periode polis", "Outside policy period"), _b("Kejadian {incident_date} di luar periode {start} s.d. {end}.", "Incident on {incident_date} is outside {start} to {end}.")),
    "COV_WITHIN_PERIOD": (_b("Dalam periode polis", "Within policy period"), _b("Kejadian berada dalam periode polis.", "Incident is within the policy period.")),
    "COV_VEHICLE_NOT_ON_POLICY": (_b("Kendaraan tidak terdaftar di polis", "Vehicle not on policy"), _b("Kendaraan pada STNK tidak tercantum di polis.", "The STNK vehicle is not listed on the policy.")),
    "COV_VEHICLE_ON_POLICY": (_b("Kendaraan terdaftar di polis", "Vehicle on policy"), _b("Kendaraan sesuai polis ({basis}).", "Vehicle matches the policy ({basis}).")),
    "COV_VEHICLE_UNVERIFIED": (_b("Kendaraan belum terverifikasi", "Vehicle not yet verified"), _b("Nomor polisi/rangka belum dapat dicocokkan dengan polis.", "Plate / chassis could not yet be matched to the policy.")),
    "COV_PARTIAL_UNDER_TLO": (_b("Kerugian sebagian pada TLO", "Partial loss under TLO"), _b("Polis TLO tidak menjamin kerusakan sebagian.", "A TLO policy does not cover partial damage.")),
    "COV_EXTENSION_MISSING": (_b("Perluasan tidak ada", "Extension missing"), _b("Risiko {peril} memerlukan perluasan {extension}.", "Peril {peril} requires the {extension} extension.")),
    "COV_PERIL_COVERED": (_b("Risiko dijamin", "Peril covered"), _b("Risiko {peril} dijamin oleh polis.", "Peril {peril} is covered by the policy.")),
    "COV_TPL_NOT_COVERED": (_b("TJH tidak dijamin", "TPL not covered"), _b("Polis tidak memiliki perluasan Tanggung Jawab Hukum Pihak Ketiga.", "The policy has no third-party liability extension.")),
    "COV_TPL_LIMIT_EXCEEDED": (_b("Melebihi limit TJH", "TPL limit exceeded"), _b("Klaim {amount} melebihi limit TJH {limit}.", "Claim {amount} exceeds the TPL limit {limit}.")),
    "COV_SIM_UNVERIFIED": (_b("SIM belum terverifikasi", "SIM not verified"), _b("Masa berlaku/golongan SIM belum dapat diverifikasi.", "Driver's licence validity / class not verified yet.")),
    "COV_SIM_EXPIRED": (_b("SIM tidak berlaku", "SIM expired"), _b("SIM berakhir {expiry}, sebelum tanggal kejadian.", "Driver's licence expired on {expiry}, before the incident.")),
    "COV_SIM_VALID": (_b("SIM berlaku", "SIM valid"), _b("SIM berlaku pada tanggal kejadian.", "Driver's licence valid on the incident date.")),
    "COV_SIM_WRONG_CLASS": (_b("Golongan SIM tidak sesuai", "Wrong SIM class"), _b("SIM golongan {sim_class} tidak sesuai untuk {category}.", "Licence class {sim_class} is not valid for a {category}.")),
    "COV_LATE_NOTIFICATION": (_b("Pelaporan terlambat", "Late notification"), _b("Dilaporkan {working_days} hari kerja setelah kejadian (batas {deadline}).", "Reported {working_days} working days after the incident (deadline {deadline}).")),
    # --- damage ---------------------------------------------------------------------------------
    "DAMAGE_MODEL_UNAVAILABLE": (_b("Model kerusakan tidak tersedia", "Damage model unavailable"), _b("Penilaian kerusakan otomatis tidak tersedia; perlu penilaian manual/surveyor.", "Automatic damage assessment unavailable; manual or surveyor assessment needed.")),
    "DAMAGE_NO_VEHICLE_DETECTED": (_b("Kendaraan tidak terdeteksi", "No vehicle detected"), _b("Tidak ada kendaraan terdeteksi pada {count} foto.", "No vehicle detected in {count} photo(s).")),
    "DAMAGE_LOW_CONFIDENCE": (_b("Penilaian kerusakan kurang yakin", "Low damage confidence"), _b("Keyakinan penilaian kerusakan {confidence}; pertimbangkan surveyor.", "Damage assessment confidence {confidence}; consider a surveyor.")),
    "DAMAGE_NONE_DETECTED": (_b("Tidak ada kerusakan terdeteksi", "No damage detected"), _b("Tidak ada kerusakan terdeteksi pada foto.", "No damage detected in the photos.")),
    "ESTIMATE_LINES_NOT_VISIBLE": (_b("Item tidak terlihat di foto", "Billed parts not visible"), _b("{doc_type} baris {lines} ({parts}) tidak tampak rusak di foto.", "{doc_type} lines {lines} ({parts}) show no visible damage in photos.")),
    "NARRATIVE_DAMAGE_MISMATCH": (_b("Kerusakan ≠ kronologi", "Damage ≠ narrative"), _b("Kronologi menyebut area {expected}, tetapi kerusakan ada di {observed}.", "Narrative implies {expected} impact but damage is on {observed}.")),
    "NARRATIVE_DAMAGE_CONSISTENT": (_b("Kerusakan sesuai kronologi", "Damage consistent with narrative"), _b("Pola kerusakan sesuai dengan kronologi.", "Damage pattern is consistent with the narrative.")),
    "TOTAL_LOSS_INDICATOR": (_b("Indikasi total loss", "Total-loss indicator"), _b("Estimasi perbaikan {cost} = {share} dari nilai kendaraan.", "Estimated repair {cost} is {share} of vehicle value.")),
    "SURVEY_RECOMMENDED": (_b("Survei disarankan", "Survey recommended"), _b("Disarankan inspeksi surveyor: {reason}.", "Surveyor inspection recommended: {reason}.")),
    "PRICE_LIST_GAP": (_b("Harga suku cadang tidak tersedia", "Price list gap"), _b("Harga {part} untuk {vehicle} tidak ada di daftar harga.", "No price list entry for {part} on {vehicle}.")),
    "ESTIMATE_ABOVE_PHOTO_RANGE": (_b("Estimasi bengkel di atas kisaran", "Workshop estimate above range"), _b("Estimasi bengkel {estimate} di atas kisaran foto {range}.", "Workshop estimate {estimate} is above the photo-based range {range}.")),
    "ESTIMATE_WITHIN_PHOTO_RANGE": (_b("Estimasi bengkel wajar", "Workshop estimate in range"), _b("Estimasi bengkel sesuai kisaran berbasis foto.", "Workshop estimate is within the photo-based range.")),
    # --- integrity / fraud flags --------------------------------------------------------------
    "META_PHOTO_PREDATES_INCIDENT": (_b("Foto sebelum kejadian", "Photo predates incident"), _b("Foto diambil {days} hari sebelum tanggal kejadian.", "A photo was taken {days} days before the incident date.")),
    "META_PHOTO_LONG_AFTER_INCIDENT": (_b("Foto jauh setelah kejadian", "Photo long after incident"), _b("Foto diambil {days} hari setelah kejadian.", "A photo was taken {days} days after the incident.")),
    "META_GPS_FAR_FROM_INCIDENT": (_b("Lokasi foto jauh", "Photo location far away"), _b("Lokasi GPS foto {km} km dari lokasi kejadian.", "Photo GPS is {km} km from the reported location.")),
    "META_EDITING_SOFTWARE": (_b("Jejak aplikasi edit", "Editing software trace"), _b("Metadata menunjukkan aplikasi edit ({tool}).", "Metadata shows editing software ({tool}).")),
    "META_MISSING": (_b("Metadata tidak ada", "No metadata"), _b("{count} foto tanpa metadata (umum untuk WhatsApp); tidak dianggap mencurigakan.", "{count} photo(s) have no metadata (common for WhatsApp); not suspicious on its own.")),
    "RF_EARLY_CLAIM_INCEPTION": (_b("Klaim dekat awal polis", "Claim soon after inception"), _b("Kejadian {days} hari setelah polis mulai.", "Incident {days} days after policy inception.")),
    "RF_EARLY_CLAIM_SI_INCREASE": (_b("Klaim setelah kenaikan HP", "Claim soon after sum-insured increase"), _b("Kejadian {days} hari setelah kenaikan harga pertanggungan.", "Incident {days} days after a sum-insured increase.")),
    "RF_FREQUENT_CLAIMS": (_b("Klaim berulang", "Frequent claims"), _b("{count} klaim dalam 12 bulan terakhir.", "{count} claims in the last 12 months.")),
    "RF_NEAR_EXPIRY": (_b("Kejadian dekat akhir polis", "Incident near expiry"), _b("Kejadian {days} hari sebelum polis berakhir.", "Incident {days} days before policy expiry.")),
    "RF_LATE_REPORTING": (_b("Pelaporan terlambat", "Late reporting"), _b("Dilaporkan {days} hari setelah kejadian.", "Reported {days} days after the incident.")),
    "RF_SHARED_BANK_ACCOUNT": (_b("Rekening dipakai penggugat lain", "Bank account shared"), _b("Rekening yang sama dipakai {count} penggugat lain yang tidak terkait.", "Same bank account used by {count} unrelated claimant(s).")),
    "RF_SHARED_PHONE": (_b("Telepon dipakai penggugat lain", "Phone shared"), _b("Nomor telepon yang sama dipakai {count} penggugat lain.", "Same phone number used by {count} unrelated claimant(s).")),
    "RF_INVALID_NIK": (_b("NIK tidak valid", "Invalid NIK"), _b("NIK pada KTP gagal validasi struktur.", "The KTP NIK fails structural validation.")),
    "ANOMALY_AMOUNT_VS_PEERS": (_b("Nilai tidak wajar", "Amount unusual vs peers"), _b("Nilai klaim jauh di atas klaim sejenis ({peer_group}, skor {score}).", "Claim amount is far above similar claims ({peer_group}, score {score}).")),
    "LINK_RING_SUSPECTED": (_b("Indikasi jaringan", "Possible ring"), _b("Terhubung ke {count} klaim lain melalui data bersama.", "Linked to {count} other claims through shared details.")),
    "MODEL_FRAUD_SCORE_HIGH": (_b("Skor model tinggi", "High model score"), _b("Model fraud memberi skor {score}.", "Fraud model score {score}.")),
    "SEMANTIC_CONTRADICTION": (_b("Kontradiksi", "Contradiction"), _b("{description}", "{description}")),
    # --- positive summary reasons ---------------------------------------------------------------
    "VEHICLE_IDS_MATCH_POLICY": (_b("Nopol & rangka sesuai polis", "Plate and chassis match policy"), _b("Nomor polisi dan nomor rangka sesuai dengan polis.", "Plate and chassis number match the policy.")),
    "NO_RED_FLAGS": (_b("Tidak ada red flag", "No red flags"), _b("Tidak ditemukan indikasi fraud.", "No fraud indicators found.")),
}

RECOMMENDATION_TITLES: dict[str, Bi] = {
    "FAST_TRACK_APPROVE": _b("Setujui jalur cepat", "Fast-track approve"),
    "REQUIRES_REVIEW": _b("Perlu ditinjau", "Requires review"),
    "REQUEST_MORE_INFO": _b("Minta informasi tambahan", "Request more info"),
    "REFER_TO_INVESTIGATION": _b("Rujuk ke investigasi", "Refer to investigation"),
    "LIKELY_NOT_COVERED": _b("Kemungkinan tidak dijamin", "Likely not covered"),
}

NEXT_STEPS: dict[str, Bi] = {
    "CONFIRM_AND_APPROVE": _b("Periksa bukti dan setujui", "Check the evidence and approve"),
    "STANDARD_REVIEW": _b("Tinjau standar (di atas limit jalur cepat)", "Standard review (above fast-track limit)"),
    "REVIEW_WARNINGS": _b("Tinjau peringatan: {detail}", "Review warnings: {detail}"),
    "RESOLVE_FAILED_CHECKS": _b("Selesaikan pemeriksaan gagal: {detail}", "Resolve failed checks: {detail}"),
    "VERIFY_LOW_CONFIDENCE_FIELDS": _b("Verifikasi data dengan keyakinan rendah", "Verify low-confidence fields"),
    "COMPLETE_KEY_FIELDS": _b("Lengkapi data kunci yang hilang: {detail}", "Fill in missing key fields: {detail}"),
    "ASSIGN_SURVEYOR": _b("Tugaskan surveyor untuk inspeksi", "Assign a surveyor for inspection"),
    "REQUEST_MISSING_DOCS": _b("Minta dokumen: {detail}", "Request documents: {detail}"),
    "REQUEST_RETAKE": _b("Minta foto/dokumen ulang: {detail}", "Request retakes: {detail}"),
    "VERIFY_POLICY_NUMBER": _b("Verifikasi nomor polis ke nasabah", "Verify the policy number with the customer"),
    "REFER_SIU": _b("Rujuk ke SIU: {detail}", "Refer to SIU: {detail}"),
    "SUPERVISOR_REVIEW_DECLINE": _b("Tinjau penolakan dengan supervisor: {detail}", "Review decline with supervisor: {detail}"),
    "VERIFY_ESTIMATE_LINES": _b("Verifikasi baris {lines} ke bengkel", "Verify lines {lines} with the workshop"),
    "REVIEW_RISK_SIGNALS": _b("Tinjau sinyal risiko: {detail}", "Review risk signals: {detail}"),
    "MANUAL_PROCESSING": _b("Proses otomatis gagal; tangani manual", "Automated processing failed; handle manually"),
}

DOC_TYPES: dict[str, Bi] = {
    "KTP": _b("KTP", "ID card (KTP)"),
    "SIM": _b("SIM pengemudi", "Driver's licence (SIM)"),
    "STNK": _b("STNK", "Vehicle registration (STNK)"),
    "POLICY_SCHEDULE": _b("Ikhtisar polis", "Policy schedule"),
    "CLAIM_FORM": _b("Formulir klaim / kronologi", "Claim form / chronology"),
    "POLICE_REPORT": _b("Laporan polisi", "Police report"),
    "REPAIR_ESTIMATE": _b("Estimasi perbaikan", "Repair estimate"),
    "INVOICE": _b("Invoice", "Invoice"),
    "KWITANSI": _b("Kwitansi", "Receipt (kwitansi)"),
    "BANK_BOOK": _b("Buku tabungan", "Bank book"),
    "DAMAGE_PHOTO": _b("Foto kerusakan", "Damage photo"),
    "SCENE_PHOTO": _b("Foto lokasi", "Scene photo"),
    "OTHER": _b("Lainnya", "Other"),
    "MEDICAL_RESUME": _b("Resume medis", "Medical summary"),
    "HOSPITAL_INVOICE": _b("Tagihan rumah sakit", "Hospital invoice"),
    "LAB_RESULT": _b("Hasil laboratorium", "Lab results"),
}

FIELD_LABELS: dict[str, Bi] = {
    "nik": _b("NIK", "NIK"), "name": _b("Nama", "Name"), "birth_place": _b("Tempat lahir", "Place of birth"),
    "birth_date": _b("Tanggal lahir", "Birth date"), "gender": _b("Jenis kelamin", "Gender"), "address": _b("Alamat", "Address"),
    "sim_number": _b("Nomor SIM", "Licence number"), "sim_class": _b("Golongan SIM", "Licence class"),
    "expiry_date": _b("Berlaku s.d.", "Valid until"), "plate": _b("Nomor polisi", "Plate"),
    "owner_name": _b("Nama pemilik", "Owner"), "make": _b("Merek", "Make"), "model": _b("Tipe/model", "Model"),
    "vehicle_kind": _b("Jenis kendaraan", "Vehicle kind"), "year": _b("Tahun pembuatan", "Year"), "cc": _b("Isi silinder", "Engine cc"),
    "chassis_number": _b("Nomor rangka", "Chassis number"), "engine_number": _b("Nomor mesin", "Engine number"),
    "color": _b("Warna", "Colour"), "valid_until": _b("Berlaku sampai", "Valid until"), "policy_number": _b("Nomor polis", "Policy number"),
    "insured_name": _b("Nama tertanggung", "Insured"), "period_start": _b("Periode mulai", "Period start"),
    "period_end": _b("Periode akhir", "Period end"), "coverage_type": _b("Jenis jaminan", "Coverage"),
    "sum_insured": _b("Harga pertanggungan", "Sum insured"), "deductible": _b("Risiko sendiri", "Deductible"),
    "extensions": _b("Perluasan", "Extensions"), "report_number": _b("Nomor laporan", "Report number"),
    "report_date": _b("Tanggal laporan", "Report date"), "incident_date": _b("Tanggal kejadian", "Incident date"),
    "incident_time": _b("Waktu kejadian", "Incident time"), "location": _b("Lokasi", "Location"),
    "narrative": _b("Kronologi", "Narrative"), "driver_name": _b("Nama pengemudi", "Driver"),
    "claimant_name": _b("Nama pelapor", "Claimant"), "document_number": _b("Nomor dokumen", "Document number"),
    "document_date": _b("Tanggal dokumen", "Document date"), "workshop_name": _b("Bengkel", "Workshop"),
    "line_items": _b("Rincian", "Line items"), "subtotal": _b("Subtotal", "Subtotal"), "discount": _b("Diskon", "Discount"),
    "tax": _b("PPN", "Tax"), "total": _b("Total", "Total"), "received_from": _b("Terima dari", "Received from"),
    "amount": _b("Jumlah", "Amount"), "amount_in_words": _b("Terbilang", "Amount in words"), "purpose": _b("Untuk pembayaran", "Purpose"),
    "bank_name": _b("Bank", "Bank"), "account_number": _b("Nomor rekening", "Account number"),
    "account_holder": _b("Nama pemilik rekening", "Account holder"), "reporter_name": _b("Pelapor", "Reporter"),
    "phone": _b("Telepon", "Phone"), "rt_rw": _b("RT/RW", "RT/RW"), "village": _b("Kelurahan/Desa", "Village"),
    "district": _b("Kecamatan", "District"), "city": _b("Kabupaten/Kota", "Regency/City"), "province": _b("Provinsi", "Province"),
    "birth_place_date": _b("Tempat/tgl lahir", "Place/date of birth"), "sim_number_label": _b("Nomor SIM", "Licence number"),
}

CLAIM_TYPE_LABELS: dict[str, Bi] = {
    "MOTOR_OD": _b("Kerusakan sendiri (sebagian)", "Own damage (partial loss)"),
    "MOTOR_TL": _b("Kerugian total / pencurian", "Total loss / theft"),
    "MOTOR_TPL": _b("Tanggung jawab pihak ketiga", "Third-party liability"),
    "HEALTH": _b("Kesehatan", "Health"),
}
PERIL_LABELS: dict[str, Bi] = {
    "COLLISION": _b("Tabrakan / benturan", "Collision"), "FLOOD": _b("Banjir", "Flood"), "RIOT": _b("Huru-hara", "Riot"),
    "EARTHQUAKE": _b("Gempa bumi", "Earthquake"), "TERRORISM": _b("Terorisme", "Terrorism"), "THEFT": _b("Pencurian", "Theft"),
    "FIRE": _b("Kebakaran", "Fire"), "FALLING_OBJECT": _b("Kejatuhan benda", "Falling object"), "OTHER": _b("Lainnya", "Other"),
}
EXTENSION_LABELS: dict[str, Bi] = {
    "FLOOD": _b("Banjir, angin topan", "Flood & windstorm"), "RSMDCC": _b("Huru-hara (RSMDCC)", "Riot (RSMDCC)"),
    "EQVET": _b("Gempa bumi, tsunami (EQVET)", "Earthquake, tsunami (EQVET)"), "TS": _b("Terorisme & sabotase", "Terrorism & sabotage"),
    "TPL": _b("Tanggung jawab hukum pihak ketiga", "Third-party liability"), "PA_DRIVER": _b("Kecelakaan diri pengemudi", "Personal accident - driver"),
    "PA_PASSENGER": _b("Kecelakaan diri penumpang", "Personal accident - passengers"), "AUTHORIZED_WORKSHOP": _b("Bengkel resmi", "Authorised workshop"),
}
DECISION_TYPE_LABELS: dict[str, Bi] = {
    "APPROVE": _b("Setujui", "Approve"), "DECLINE": _b("Tolak", "Decline"), "REQUEST_INFO": _b("Minta informasi", "Request information"),
    "REFER_TO_INVESTIGATION": _b("Rujuk ke investigasi", "Refer to investigation"), "ESCALATE": _b("Eskalasi", "Escalate"),
}

PHOTO_SLOTS: dict[str, tuple[Bi, Bi]] = {
    "FRONT_LEFT": (_b("Sudut depan kiri", "Front-left corner"), _b("Berdiri ±3 m di sudut depan kiri; seluruh kendaraan dan pelat depan terlihat.", "Stand ~3 m from the front-left corner; whole vehicle and front plate visible.")),
    "FRONT_RIGHT": (_b("Sudut depan kanan", "Front-right corner"), _b("Berdiri ±3 m di sudut depan kanan; seluruh kendaraan terlihat.", "Stand ~3 m from the front-right corner; whole vehicle visible.")),
    "REAR_LEFT": (_b("Sudut belakang kiri", "Rear-left corner"), _b("Berdiri ±3 m di sudut belakang kiri; pelat belakang terlihat.", "Stand ~3 m from the rear-left corner; rear plate visible.")),
    "REAR_RIGHT": (_b("Sudut belakang kanan", "Rear-right corner"), _b("Berdiri ±3 m di sudut belakang kanan.", "Stand ~3 m from the rear-right corner.")),
    "DAMAGE_CLOSEUP": (_b("Close-up kerusakan", "Damage close-up"), _b("Foto dekat (±1 m) setiap area rusak, tegak lurus, tanpa kilat.", "Close-up (~1 m) of each damaged area, straight on, no flash.")),
    "PLATE": (_b("Pelat nomor", "Number plate"), _b("Pelat nomor terbaca jelas, memenuhi bingkai.", "Number plate clearly readable, filling the frame.")),
    "ODOMETER": (_b("Odometer", "Odometer"), _b("Panel instrumen dengan mesin menyala; angka km terbaca.", "Instrument cluster with ignition on; mileage readable.")),
    "CHASSIS": (_b("Nomor rangka", "Chassis number"), _b("Ketukan nomor rangka (biasanya di bawah jok depan/ruang mesin) terbaca jelas.", "Stamped chassis number (under front seat / engine bay) clearly readable.")),
    "SCENE": (_b("Lokasi kejadian", "Scene"), _b("Foto lokasi kejadian bila memungkinkan.", "Photo of the incident location if possible.")),
}

DECISION_REASONS: dict[str, dict[str, Any]] = {
    # code: {types: [...], label}
    "COVERED_DAMAGE_VERIFIED": {"types": ["APPROVE"], "label": _b("Kerusakan dijamin & terverifikasi", "Covered damage verified")},
    "APPROVED_AFTER_DOC_CHECK": {"types": ["APPROVE"], "label": _b("Disetujui setelah cek dokumen", "Approved after document check")},
    "WORKSHOP_CONFIRMED": {"types": ["APPROVE"], "label": _b("Dikonfirmasi bengkel", "Confirmed with workshop")},
    "SURVEYOR_CONFIRMED": {"types": ["APPROVE", "DECLINE"], "label": _b("Dikonfirmasi surveyor", "Confirmed by surveyor")},
    "AI_FALSE_FLAG": {"types": ["APPROVE"], "label": _b("Flag AI tidak tepat", "AI flag was a false positive")},
    "POLICY_EXCEPTION_APPROVED": {"types": ["APPROVE"], "label": _b("Pengecualian disetujui", "Approved policy exception")},
    "NOT_COVERED_PERIOD": {"types": ["DECLINE"], "label": _b("Di luar periode polis", "Outside policy period")},
    "NOT_COVERED_PERIL": {"types": ["DECLINE"], "label": _b("Risiko tidak dijamin", "Peril not covered")},
    "NOT_COVERED_VEHICLE": {"types": ["DECLINE"], "label": _b("Kendaraan tidak dijamin", "Vehicle not insured")},
    "SIM_INVALID": {"types": ["DECLINE"], "label": _b("SIM tidak berlaku/tidak sesuai", "Invalid driver's licence")},
    "LATE_NOTIFICATION": {"types": ["DECLINE"], "label": _b("Pelaporan melewati batas", "Notification deadline missed")},
    "FRAUD_CONFIRMED": {"types": ["DECLINE"], "label": _b("Fraud terbukti (hasil SIU)", "Fraud confirmed by SIU")},
    "PRE_EXISTING_DAMAGE": {"types": ["DECLINE"], "label": _b("Kerusakan sudah ada sebelumnya", "Pre-existing damage")},
    "MISSING_DOCUMENTS": {"types": ["REQUEST_INFO"], "label": _b("Dokumen kurang", "Missing documents")},
    "RETAKE_NEEDED": {"types": ["REQUEST_INFO"], "label": _b("Foto/dokumen perlu diulang", "Retake needed")},
    "CLARIFICATION_NEEDED": {"types": ["REQUEST_INFO"], "label": _b("Perlu klarifikasi", "Clarification needed")},
    "SUSPICIOUS_EVIDENCE": {"types": ["REFER_TO_INVESTIGATION"], "label": _b("Bukti mencurigakan", "Suspicious evidence")},
    "RED_FLAGS": {"types": ["REFER_TO_INVESTIGATION"], "label": _b("Beberapa red flag", "Multiple red flags")},
    "ABOVE_AUTHORITY": {"types": ["ESCALATE"], "label": _b("Di atas wewenang", "Above my authority")},
    "NEED_GUIDANCE": {"types": ["ESCALATE"], "label": _b("Butuh arahan supervisor", "Need supervisor guidance")},
    "OTHER": {"types": ["APPROVE", "DECLINE", "REQUEST_INFO", "REFER_TO_INVESTIGATION", "ESCALATE"], "label": _b("Lainnya (isi catatan)", "Other (add a note)")},
}

MESSAGE_TEMPLATES: dict[str, tuple[Bi, Bi]] = {
    "MISSING_DOCUMENTS": (
        _b("Klaim {claim_number}: dokumen yang masih dibutuhkan", "Claim {claim_number}: documents still needed"),
        _b(
            "Yth. {name},\n\nTerima kasih telah mengajukan klaim {claim_number}. Agar klaim dapat kami proses, mohon unggah dokumen berikut:\n{items}\n\nAnda dapat mengunggahnya melalui halaman status klaim. Terima kasih.",
            "Dear {name},\n\nThank you for submitting claim {claim_number}. To process it we still need:\n{items}\n\nYou can upload them from your claim status page. Thank you.",
        ),
    ),
    "RETAKE_REQUEST": (
        _b("Klaim {claim_number}: mohon foto ulang", "Claim {claim_number}: please retake"),
        _b(
            "Yth. {name},\n\nBeberapa foto/dokumen tidak dapat kami baca dengan jelas:\n{items}\n\nMohon unggah ulang dengan pencahayaan cukup dan kamera stabil. Terima kasih.",
            "Dear {name},\n\nWe could not read some photos/documents clearly:\n{items}\n\nPlease upload them again in good light, holding the camera steady. Thank you.",
        ),
    ),
    "STATUS_UPDATE": (
        _b("Klaim {claim_number}: pembaruan status", "Claim {claim_number}: status update"),
        _b("Yth. {name},\n\nStatus klaim {claim_number} saat ini: {status}.\n{detail}", "Dear {name},\n\nYour claim {claim_number} is now: {status}.\n{detail}"),
    ),
    "DECLINE_EXPLANATION": (
        _b("Klaim {claim_number}: keputusan", "Claim {claim_number}: decision"),
        _b(
            "Yth. {name},\n\nSetelah peninjauan, klaim {claim_number} tidak dapat kami setujui dengan alasan berikut:\n{items}\n\nJika Anda memiliki informasi tambahan, silakan hubungi kami. Terima kasih.",
            "Dear {name},\n\nAfter review, we are unable to approve claim {claim_number} for the following reason(s):\n{items}\n\nIf you have additional information, please contact us. Thank you.",
        ),
    ),
}

CLAIM_STATUS_LABELS: dict[str, Bi] = {
    "DRAFT": _b("Draf", "Draft"),
    "SUBMITTED": _b("Diajukan", "Submitted"),
    "PROCESSING": _b("Sedang diproses", "Processing"),
    "AWAITING_DOCUMENTS": _b("Menunggu dokumen", "Waiting for documents"),
    "TRIAGED": _b("Menunggu peninjauan", "Awaiting review"),
    "IN_REVIEW": _b("Sedang ditinjau", "In review"),
    "PENDING_APPROVAL": _b("Menunggu persetujuan", "Pending approval"),
    "INFO_REQUESTED": _b("Informasi tambahan diminta", "More information requested"),
    "REFERRED_TO_SIU": _b("Sedang ditinjau", "In review"),  # customers are not told about investigations
    "APPROVED": _b("Disetujui", "Approved"),
    "DECLINED": _b("Ditolak", "Declined"),
    "WITHDRAWN": _b("Dibatalkan", "Withdrawn"),
    "CLOSED": _b("Selesai", "Closed"),
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def format_value(key: str, value: Any, locale: str) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return ("ya" if value else "tidak") if locale == "id" else ("yes" if value else "no")
    if isinstance(value, int) and key in {"amount", "invoice", "estimate", "cost", "limit", "stated", "computed", "base", "unit_price", "total"} and abs(value) >= 1000:
        return format_idr(value, locale)
    if isinstance(value, float):
        if key in {"confidence", "share", "ratio"}:
            return f"{value * 100:.0f}%" if value <= 1.5 else f"{value:.2f}"
        return f"{value:.1f}"
    if isinstance(value, list):
        return ", ".join(format_value(key, v, locale) for v in value)
    if isinstance(value, dict) and set(value) >= {"id", "en"}:
        return str(value.get(locale) or value.get("en"))
    if key in {"doc_type", "declared", "detected"} and str(value) in DOC_TYPES:
        return DOC_TYPES[str(value)][locale]
    if key == "field" and str(value) in FIELD_LABELS:
        return FIELD_LABELS[str(value)][locale]
    return str(value)


def render(template: str, params: dict[str, Any], locale: str) -> str:
    formatted = _SafeDict({k: format_value(k, v, locale) for k, v in (params or {}).items()})
    return string.Formatter().vformat(template, (), formatted)


def code_text(code: str, params: dict[str, Any] | None = None) -> dict[str, Bi]:
    """{"title": {id, en}, "message": {id, en}} for a check/flag code."""
    title, message = CODES.get(code, (_b(code, code), _b(code, code)))
    params = params or {}
    return {
        "title": title,
        "message": {loc: render(message[loc], params, loc) for loc in ("id", "en")},
    }


def bilingual(template: Bi, params: dict[str, Any] | None = None) -> Bi:
    return {loc: render(template[loc], params or {}, loc) for loc in ("id", "en")}


def doc_label(doc_type: str | None, locale: str = "en") -> str:
    return DOC_TYPES.get(doc_type or "", _b(str(doc_type), str(doc_type)))[locale]
