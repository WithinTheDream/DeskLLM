"""Generate synthetic Indonesian academic documents (PDF, DOCX, TXT) for Phase 2 POC testing.

NOTE: These files are synthetic test fixtures for verifying parsing, chunking, FAISS indexing,
and citation traceability during Phase 2 development. They are NOT the final thesis benchmark corpus.
"""

from __future__ import annotations

from pathlib import Path

import docx
import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = REPO_ROOT / "data" / "sample_docs"


def create_sample_pdf(out_path: Path) -> None:
    doc = pymupdf.open()

    page1_text = (
        "PERATURAN AKADEMIK PROGRAM SARJANA INFORMATIKA (DOKUMEN CONTOH FASE 2)\n"
        "Universitas Contoh Nusantara — Tahun Akademik 2026/2027\n\n"
        "BAB I: BEBAN STUDI DAN MASA STUDI\n"
        "Pasal 1: Beban studi minimal untuk menyelesaikan Program Sarjana (S1) Informatika "
        "adalah 144 Satuan Kredit Semester (SKS), yang terdiri atas 118 SKS mata kuliah wajib, "
        "20 SKS mata kuliah pilihan, dan 6 SKS Tugas Akhir (Skripsi).\n\n"
        "Pasal 2: Masa studi normal Program Sarjana adalah 8 semester (4 tahun), dan batas "
        "maksimal masa studi adalah 14 semester (7 tahun) termasuk cuti akademik resmi.\n\n"
        "Pasal 3: Indeks Prestasi Kumulatif (IPK) minimal untuk dinyatakan lulus Program Sarjana "
        "adalah 2,75 dengan nilai minimal C pada seluruh mata kuliah wajib inti."
    )
    page2_text = (
        "BAB II: PENGAJUAN DAN SYARAT TUGAS AKHIR (SKRIPSI)\n"
        "Pasal 4: Mahasiswa dapat mendaftar mata kuliah Skripsi apabila telah menempuh minimal "
        "110 SKS lulus, memiliki IPK sementara sekurang-kurangnya 2,75, dan telah lulus mata kuliah "
        "Metodologi Penelitian dengan nilai minimal B.\n\n"
        "Pasal 5: Pengajuan proposal Skripsi dilakukan melalui Sistem Informasi Akademik paling "
        "lambat minggu ke-4 pada semester berjalan. Mahasiswa wajib melaksanakan minimal 8 kali "
        "bimbingan tercatat dengan dosen pembimbing utama sebelum mendaftar sidang pendadaran.\n\n"
        "Pasal 6: Predikat kelulusan Dengan Pujian (Cum Laude) diberikan kepada lulusan dengan "
        "IPK minimal 3,51, masa studi maksimal 9 semester, tidak pernah mengulang mata kuliah, "
        "dan tanpa nilai C."
    )

    for text in (page1_text, page2_text):
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 790), text, fontsize=11, fontname="helv")

    doc.save(str(out_path))
    doc.close()


def create_sample_docx(out_path: Path) -> None:
    document = docx.Document()
    document.add_heading("Panduan Prosedur Cuti Akademik dan Herregistrasi (Contoh Fase 2)", level=1)

    document.add_heading("Prosedur Pengajuan Cuti Akademik", level=2)
    document.add_paragraph(
        "Mahasiswa aktif yang telah menyelesaikan minimal 2 semester dapat mengajukan cuti akademik "
        "paling lama 2 semester berturut-turut atau maksimal 4 semester secara kumulatif selama masa studi."
    )
    document.add_paragraph(
        "Permohonan cuti akademik harus diajukan maksimal 14 hari kalender sebelum perkuliahan "
        "semester baru dimulai, dengan melampirkan persetujuan Dosen Pembimbing Akademik (DPA) "
        "dan surat bebas tanggungan perpustakaan."
    )

    document.add_heading("Ketentuan Biaya Administrasi Cuti", level=2)
    table = document.add_table(rows=3, cols=3)
    headers = ["Status Mahasiswa", "Biaya Herregistrasi", "Keterangan"]
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = h
    rows = [
        ["Cuti Resmi", "Rp 250.000 per semester", "Wajib lapor sebelum batas waktu"],
        ["Mangkir (Tanpa Izin)", "100% UKT semester berjalan", "Tetap dihitung dalam masa studi"],
    ]
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row):
            table.rows[r_idx].cells[c_idx].text = val

    document.save(str(out_path))


def create_sample_txt(out_path: Path) -> None:
    content = (
        "# Panduan Sidang Pendadaran dan Yudisium (Contoh Fase 2)\n\n"
        "## Syarat Pendaftaran Sidang Pendadaran\n"
        "Untuk mendaftar sidang pendadaran Skripsi, mahasiswa wajib menyerahkan naskah akhir "
        "yang telah disetujui dosen pembimbing, sertifikat kemampuan bahasa Inggris setara TOEFL "
        "minimal skor 475, serta bukti hasil uji kemiripan (turnitin/plagiarisme) maksimal 20 persen.\n\n"
        "## Jadwal dan Revisi Pasca Sidang\n"
        "Batas waktu penyerahan revisi naskah Skripsi pasca sidang pendadaran adalah 30 hari "
        "kalender terhitung sejak tanggal pelaksanaan sidang. Apabila melebihi batas tersebut tanpa "
        "persetujuan Ketua Program Studi, nilai sidang dapat dibatalkan dan mahasiswa wajib mengulang sidang.\n"
    )
    out_path.write_text(content, encoding="utf-8")


def main() -> int:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = SAMPLE_DIR / "peraturan_akademik_informatika_contoh.pdf"
    docx_path = SAMPLE_DIR / "prosedur_cuti_akademik_contoh.docx"
    txt_path = SAMPLE_DIR / "panduan_sidang_pendadaran_contoh.txt"

    create_sample_pdf(pdf_path)
    create_sample_docx(docx_path)
    create_sample_txt(txt_path)

    print("Created Phase 2 synthetic Indonesian academic fixtures:")
    for p in (pdf_path, docx_path, txt_path):
        print(f" - {p} ({p.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
