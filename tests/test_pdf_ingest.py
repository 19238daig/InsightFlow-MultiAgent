"""PDF ingestion regression tests using a hand-built, text-layer PDF."""

from pathlib import Path

from src.pdf_ingest import PdfIngestError, blocks_to_chunks, extract_pdf
from src.kb_chunking import Chunking


def _pdf_bytes(pages: list[list[str]]) -> bytes:
    def esc(value: str) -> str:
        return value.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')

    objects: list[bytes] = []
    objects.append(b'<< /Type /Catalog /Pages 2 0 R >>')
    page_numbers = []
    content_numbers = []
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


def test_extract_pdf_keeps_page_addressability(tmp_path: Path):
    path = tmp_path / 'policy.pdf'
    path.write_bytes(_pdf_bytes([
        ['Refund window is 7 days.', 'Version 2026-A.'],
        ['Approval threshold is 500 yuan.'],
    ]))
    blocks, warnings = extract_pdf(path)
    assert not warnings
    text_blocks = [block for block in blocks if block.kind == 'text']
    assert [block.page for block in text_blocks] == [1, 2]
    assert '7 days' in text_blocks[0].text
    assert '500 yuan' in text_blocks[1].text


def test_pdf_chunks_include_page_locations(tmp_path: Path):
    path = tmp_path / 'policy.pdf'
    path.write_bytes(_pdf_bytes([['Refund window is 7 days.'], ['Approval threshold is 500 yuan.']]))
    blocks, _ = extract_pdf(path)
    chunks = blocks_to_chunks(blocks, Chunking(strategy='fixed', chunk_size=200, overlap=0),
                              file_id='f1', name='policy.pdf', digest='d1')
    assert chunks
    assert all(chunk['location'].startswith('page ') for chunk in chunks)
    assert chunks[0]['file_id'] == 'f1'
    assert chunks[0]['name'] == 'policy.pdf'


def test_repeated_margin_cleanup_handles_mixed_empty_pages(tmp_path: Path):
    path = tmp_path / 'mixed.pdf'
    path.write_bytes(_pdf_bytes([
        ['Header', 'Page one body.'],
        [''],
        ['Header', 'Page three body.'],
    ]))
    blocks, warnings = extract_pdf(path)
    assert not any(block.page == 2 for block in blocks)
    assert any('Page one body.' in block.text for block in blocks)
    assert not warnings


def test_pdf_without_text_layer_is_reported_not_faked(tmp_path: Path):
    path = tmp_path / 'blank.pdf'
    path.write_bytes(_pdf_bytes([[''], ['']]))
    blocks, warnings = extract_pdf(path)
    assert blocks == []
    assert any('pdf_no_text_layer' in warning for warning in warnings)


def test_corrupt_pdf_is_rejected(tmp_path: Path):
    path = tmp_path / 'broken.pdf'
    path.write_bytes(b'%PDF-1.4\nnot a real pdf\n')
    try:
        extract_pdf(path)
    except PdfIngestError as exc:
        assert exc.code == 'pdf_invalid'
    else:  # pragma: no cover
        raise AssertionError('corrupt PDF must not be accepted')


def test_storage_advertises_pdf_type():
    from src.storage import FILE_TYPES, KB_TYPES
    assert '.pdf' in FILE_TYPES
    assert '.pdf' in KB_TYPES


def test_broken_pdf_does_not_break_knowledge_retrieval(tmp_path: Path):
    from src.backends import KnowledgeService
    from src.config import Settings
    from src.storage import Store

    (tmp_path / 'KB').mkdir()
    path = tmp_path / 'KB' / 'broken.pdf'
    path.write_bytes(b'%PDF-1.4\nnot a real pdf\n')
    store = Store(Settings(workspace=tmp_path))
    session = store.new_session()
    store.register_file(path, 'broken.pdf', None, source='kb')
    service = KnowledgeService(store)
    assert service.snippets(session['session_id']) == []
    assert service.chunk_stats['pdf_errors']


def test_pdf_flows_through_data_and_knowledge_services(tmp_path: Path):
    from src.backends import KnowledgeService
    from src.config import Settings
    from src.data import DataService
    from src.storage import Store

    (tmp_path / 'KB').mkdir()
    path = tmp_path / 'KB' / 'policy.pdf'
    path.write_bytes(_pdf_bytes([['Refund window is 7 days.'], ['Approval threshold is 500 yuan.']]))
    store = Store(Settings(workspace=tmp_path))
    session = store.new_session()
    item = store.register_file(path, 'policy.pdf', None, source='kb')

    text = DataService(store).read_text(item['file_id'], session['session_id'], 1000)
    assert '7 days' in text['text'] and '500 yuan' in text['text']

    chunks = KnowledgeService(store).snippets(session['session_id'])
    locations = [chunk['location'] for chunk in chunks]
    assert any(location.startswith('page 1') for location in locations)
    assert any(location.startswith('page 2') for location in locations)

def test_pdf_recursive_chunks_keep_page_metadata(tmp_path: Path):
    path = tmp_path / 'policy.pdf'
    path.write_bytes(_pdf_bytes([
        ['Refund window is 7 days.'],
        ['Approval threshold is 500 yuan.'],
    ]))
    blocks, _ = extract_pdf(path)
    chunks = blocks_to_chunks(blocks, Chunking(strategy='recursive', chunk_size=20, overlap=5),
                              file_id='f1', name='policy.pdf', digest='d1')
    assert chunks
    assert all(chunk['location'].startswith('page ') for chunk in chunks)
    assert all(chunk['text'] for chunk in chunks)
    assert all(chunk['source_end'] > chunk['source_start'] for chunk in chunks)
