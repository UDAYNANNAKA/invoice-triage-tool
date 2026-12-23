"""Run end-to-end rendering, extraction, and verification across all sample invoices."""

import os
from pathlib import Path
import tempfile

from src.database import compute_file_hash, seed_demo_history
from src.extractor import extract_invoice_demo, extract_invoice_with_openai
from src.pdf_utils import render_file_to_images
from src.verifier import verify_invoice

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "sample_invoices"


def main() -> None:
    use_live = bool(os.getenv("OPENAI_API_KEY"))
    mode_label = "LIVE OpenAI Vision" if use_live else "Offline Demo Fixtures"
    print(f"Running verification suite ({mode_label})...\n")

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "verify.db")
        seed_demo_history(db_path)

        for sample in sorted(SAMPLES_DIR.iterdir()):
            raw = sample.read_bytes()
            fhash = compute_file_hash(raw)
            pages, text = render_file_to_images(raw, sample.name)
            if use_live:
                extracted = extract_invoice_with_openai(pages, text)
            else:
                extracted = extract_invoice_demo(sample.name)

            report = verify_invoice(extracted, db_path=db_path, file_hash=fhash)
            print(f"File: {sample.name} ({len(pages)} page(s))")
            print(f"  Triage : {report.triage_status}")
            print(f"  Summary: {report.summary_reason}")
            for chk in report.checks:
                if chk.status != "PASS":
                    print(f"    [{chk.status}] {chk.name}: {chk.message}")
                    if chk.details:
                        print(f"           Details: {chk.details}")
            print()


if __name__ == "__main__":
    main()
