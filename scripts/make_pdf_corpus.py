"""Generate a small synthetic PDF policy corpus for retrieval evaluation.

The PDFs contain a real text layer and no external resources. They are
development fixtures, not business data.

Usage:
  .venv/Scripts/python.exe scripts/make_pdf_corpus.py
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DOCUMENTS = {
    'after-sales-policy.pdf': [
        ['After-sales Policy 2026-A', 'Refund requests must be filed within 7 calendar days of delivery.'],
        ['Fresh produce refunds must be filed within 48 hours of delivery.',
         'Refunds above 500 CNY require supervisor approval.'],
        ['Return freight for quality issues is paid by the merchant.',
         'Non-quality returns are paid by the customer.'],
    ],
    'finance-policy.pdf': [
        ['Finance Policy 2026-B', 'Finance reconciles accounts quarterly within 10 business days.'],
        ['Every refund action must retain an immutable audit record for 3 years.',
         'Reports must not include raw customer phone numbers.'],
    ],
    'warranty-policy.pdf': [
        ['Warranty Policy 2026-C', 'Electronic products carry a 12-month warranty from delivery.'],
        ['Size exchanges are allowed once per order within 30 days.',
         'Out-of-stock items may be substituted only with customer consent.'],
    ],
    'service-policy.pdf': [
        ['Service Policy 2026-D', 'Unresolved complaints escalate to a human agent after 2 failed attempts.'],
        ['Customer phone numbers are masked in all exported reports.',
         'Agents must cite the applicable policy version in every answer.'],
    ],
    'shipping-policy.pdf': [
        ['Shipping Policy 2026-E', 'Orders over 99 CNY ship free; remote areas are excluded.'],
        ['Delivery estimates exclude weekends and public holidays.',
         'Damaged parcels must be reported within 24 hours of delivery.'],
    ],
    'data-policy.pdf': [
        ['Data Policy 2026-F', 'Only authorized workspaces may query customer order data.'],
        ['Exports are limited to the requested period and approved columns.',
         'Access is re-checked when a file or database source changes.'],
    ],
}


def _pdf_bytes(pages: list[list[str]]) -> bytes:
    def esc(value: str) -> str:
        return value.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')

    objects: list[bytes] = [b'<< /Type /Catalog /Pages 2 0 R >>']
    page_numbers, content_numbers = [], []
    next_number = 4
    for _ in pages:
        content_numbers.append(next_number)
        page_numbers.append(next_number + 1)
        next_number += 2
    kids = ' '.join(f'{number} 0 R' for number in page_numbers)
    objects.append(f'<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>'.encode())
    objects.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    for lines, content_number, page_number in zip(pages, content_numbers, page_numbers):
        commands = ['BT', '/F1 12 Tf', '72 720 Td']
        for index, line in enumerate(lines):
            if index:
                commands.append('0 -16 Td')
            commands.append(f'({esc(line)}) Tj')
        commands.append('ET')
        stream = '\n'.join(commands).encode()
        objects.append(f'<< /Length {len(stream)} >>\nstream\n'.encode() + stream + b'\nendstream')
        objects.append(
            f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            f'/Resources << /Font << /F1 3 0 R >> >> /Contents {content_number} 0 R >>'.encode())
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f'{number} 0 obj\n'.encode() + body + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objects) + 1}\n'.encode()
    out += b'0000000000 65535 f \n'
    for offset in offsets:
        out += f'{offset:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    return bytes(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path,
                        default=ROOT / 'config/benchmarks/fixtures/pdf')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name, pages in DOCUMENTS.items():
        path = args.output / name
        path.write_bytes(_pdf_bytes(pages))
        print(f'wrote {path} ({len(pages)} pages)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())