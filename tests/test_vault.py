import sys
import hashlib
import json
import subprocess
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from vault import compute, draw, empty_state, ingest, load_events, read_note, rebuild, record, validate, weight, write_note


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'fixture.bin'
        self.source.write_bytes(b'Synthetic test evidence\r\n\x00\xff')
        self.source_ref = ingest(self.root, self.source, 'fixture')
        self.note = self.root / 'vault/knowledge/chemistry/K-1.md'
        write_note(self.note, dict(id='K-1', type='knowledge', title='test', subject='chemistry',
                                  status='active', priority=3, revision=1,
                                  provenance='sourced', source_refs=[self.source_ref]), '# Test\n')
        (self.root / 'vault/Home.md').write_text('# Home\n')

    def event(self, event):
        return record(self.root, event, '# Actual evidence\n')

    def question(self, number, at, variant=None):
        q = dict(id=f'Q-{number}', type='question', at=at, session_id='S-test',
                 knowledge_id='K-1', knowledge_revision=1, variant_id=variant or f'v-{number}')
        self.event(q)
        return q

    def answer(self, number, at, result='correct', review_id=None):
        r = dict(id=review_id or f'R-{number}', type='review', at=at,
                 question_id=f'Q-{number}', result=result)
        self.event(r)
        return r

    def state(self):
        return compute(self.root)[1]['K-1']

    def test_unanswered_and_draw_have_no_fake_success(self):
        before = self.state()
        self.assertEqual(len(draw(self.root, 5, date(2026, 10, 1), seed=1)), 1)
        self.assertEqual(before, self.state())
        self.question(1, '2026-10-01T12:00:00+09:00')
        self.assertEqual(self.state()['correct_count'], 0)
        self.assertEqual(self.state()['pending_count'], 1)
        self.assertEqual(draw(self.root, 5, date(2026, 10, 1)), [])

    def test_idempotent_retry_and_conflicting_event(self):
        q = self.question(1, '2026-10-01T12:00:00+09:00')
        self.assertIn('unchanged', self.event(q))
        self.assertEqual(self.state()['asked_count'], 1)
        with self.assertRaises(ValueError):
            self.event(dict(q, variant_id='different'))

    def test_same_day_correct_does_not_inflate_stage(self):
        for i in range(3):
            self.question(i, f'2026-10-01T{12+i}:00:00+09:00')
            self.answer(i, f'2026-10-01T{12+i}:10:00+09:00')
        self.assertEqual(self.state()['correct_count'], 3)
        self.assertEqual(self.state()['stage'], 1)
        self.assertEqual(self.state()['qualified_count'], 1)

    def test_spacing_due_and_variant_all_required(self):
        self.question(1, '2026-10-01T12:00:00+09:00', 'same')
        self.answer(1, '2026-10-01T12:10:00+09:00')
        self.question(2, '2026-10-02T12:00:00+09:00', 'same')
        self.answer(2, '2026-10-02T12:20:00+09:00')
        self.assertEqual(self.state()['stage'], 1)
        self.question(3, '2026-10-02T13:00:00+09:00')
        self.answer(3, '2026-10-02T13:10:00+09:00')
        self.assertEqual(self.state()['next_review'], '2026-10-05')
        self.question(4, '2026-10-03T14:00:00+09:00')
        self.answer(4, '2026-10-03T14:10:00+09:00')
        self.assertEqual(self.state()['stage'], 2)

    def test_wrong_reset_and_assisted_not_success(self):
        self.question(1, '2026-10-01T12:00:00+09:00')
        self.answer(1, '2026-10-01T12:10:00+09:00')
        self.question(2, '2026-10-02T13:00:00+09:00')
        self.answer(2, '2026-10-02T13:10:00+09:00', 'assisted')
        self.assertEqual(self.state()['correct_count'], 1)
        self.assertEqual(self.state()['stage'], 0)
        self.question(3, '2026-10-03T14:00:00+09:00')
        self.answer(3, '2026-10-03T14:10:00+09:00', 'wrong')
        self.assertEqual(self.state()['next_review'], '2026-10-03')
        self.assertEqual(self.state()['wrong_count'], 1)

    def test_duplicate_grade_rejected_and_void_replays(self):
        self.question(1, '2026-10-01T12:00:00+09:00')
        self.answer(1, '2026-10-01T12:10:00+09:00', 'wrong')
        with self.assertRaises(ValueError):
            self.answer(1, '2026-10-01T12:20:00+09:00', review_id='R-conflict')
        self.assertFalse((self.root / 'vault/practice/events/R-conflict.md').exists())
        self.event(dict(id='V-1', type='void', at='2026-10-01T12:30:00+09:00',
                        target_id='R-1', reason='Misread original answer'))
        self.answer(1, '2026-10-01T12:10:00+09:00', review_id='R-corrected')
        self.assertEqual(self.state()['wrong_count'], 0)
        self.assertEqual(self.state()['correct_count'], 1)

    def test_invalid_order_unknown_id_and_no_timezone(self):
        self.question(1, '2026-10-01T12:00:00+09:00')
        with self.assertRaises(ValueError):
            self.answer(1, '2026-10-01T11:00:00+09:00')
        with self.assertRaises(ValueError):
            self.answer(9, '2026-10-01T13:00:00+09:00')
        with self.assertRaises(ValueError):
            self.question(2, '2026-10-01T12:00:00')

    def test_skipped_and_draft_exclusion(self):
        self.question(1, '2026-10-01T12:00:00+09:00')
        self.answer(1, '2026-10-01T12:10:00+09:00', 'skipped')
        self.assertEqual(self.state()['answered_count'], 0)
        self.assertEqual(self.state()['pending_count'], 0)
        meta, body = read_note(self.note)
        meta['status'] = 'draft'
        write_note(self.note, meta, body)
        self.assertEqual(draw(self.root, 5, date(2026, 10, 1)), [])

    def test_weight_mastery_reduces_and_overdue_restores(self):
        meta = {'priority': 3}
        fresh = empty_state()
        learned = dict(empty_state(), stage=4, next_review='2026-10-10')
        self.assertLess(weight(meta, learned, date(2026, 10, 1)), weight(meta, fresh, date(2026, 10, 1)))
        self.assertGreater(weight(meta, learned, date(2026, 10, 20)), weight(meta, learned, date(2026, 10, 1)))

    def test_rebuild_flat_fields_and_validation(self):
        rebuild(self.root)
        self.assertEqual(validate(self.root), 1)
        meta, body = read_note(self.note)
        meta['review_correct_count'] = 999
        write_note(self.note, meta, body)
        with self.assertRaises(ValueError):
            validate(self.root)
        rebuild(self.root)
        self.assertEqual(validate(self.root), 1)
        (self.root / 'bad.md').write_text('[missing](missing.md)')
        with self.assertRaises(ValueError):
            validate(self.root)

    def test_ingest_preserves_bytes_and_metadata(self):
        payload = bytes(range(256)) + b'\r\nunchanged\r\n'
        original = self.root / 'binary.bin'
        original.write_bytes(payload)
        cli = Path(__file__).resolve().parents[1] / 'tools/vault.py'
        result = subprocess.run(
            [sys.executable, str(cli), '--root', str(self.root), 'ingest',
             '--file', str(original), '--slug', 'binary', '--url', 'https://example.invalid/source',
             '--author', 'Test fixture', '--published', '2026-01-02', '--license', 'test-only'],
            check=True, text=True, capture_output=True)
        reference = result.stdout.strip()
        archived = self.root / 'vault' / reference
        self.assertEqual((archived / 'source.bin').read_bytes(), payload)
        self.assertEqual(original.read_bytes(), payload)
        before = (archived / 'meta.json').read_bytes()
        meta = json.loads(before)
        self.assertEqual(set(meta), {'url', 'author', 'published', 'fetched_at',
                                     'sha256', 'license', 'origin', 'note'})
        digest = hashlib.sha256(payload).hexdigest()
        self.assertEqual(meta['sha256'], digest)
        when = datetime.fromisoformat(meta['fetched_at'])
        self.assertEqual(when.utcoffset().total_seconds(), 9 * 3600)
        self.assertEqual(reference, f"raw/{when:%Y/%m/%d}-binary-{digest[:8]}")
        self.assertEqual(meta['url'], 'https://example.invalid/source')
        self.assertEqual(meta['author'], 'Test fixture')
        self.assertEqual(meta['published'], '2026-01-02')
        self.assertEqual(meta['license'], 'test-only')
        self.assertEqual(meta['origin'], 'local-file')
        self.assertIn('binary.bin', meta['note'])
        self.assertEqual(ingest(self.root, original, 'binary'), reference)
        self.assertEqual((archived / 'meta.json').read_bytes(), before)
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            ingest(self.root, original, 'binary', author='Conflicting fixture')
        self.assertEqual((archived / 'meta.json').read_bytes(), before)
        with self.assertRaises(ValueError):
            ingest(self.root, original, '../escape')
        with tempfile.TemporaryDirectory() as inputs:
            markdown = Path(inputs) / 'reference.md'
            markdown.write_bytes(b'[original relative link](not-in-vault.md)\r\n')
            ref = ingest(self.root, markdown, 'markdown')
            self.assertEqual((self.root / 'vault' / ref / 'source.md').read_bytes(), markdown.read_bytes())
            raw_meta = json.loads((self.root / 'vault' / ref / 'meta.json').read_text())
            for field in ('url', 'author', 'published', 'license'):
                self.assertIsNone(raw_meta[field])
        rebuild(self.root)
        self.assertEqual(validate(self.root), 1)

    def test_raw_sha256_mismatch(self):
        archived = self.root / 'vault' / self.source_ref
        source = archived / 'source.bin'
        meta_path = archived / 'meta.json'
        original_bytes, original_meta = source.read_bytes(), meta_path.read_bytes()
        for target in ('source', 'meta'):
            with self.subTest(target=target):
                source.write_bytes(original_bytes)
                meta_path.write_bytes(original_meta)
                if target == 'source':
                    source.write_bytes(b'Tampered synthetic fixture')
                else:
                    meta = json.loads(original_meta)
                    meta['sha256'] = '0' * 64
                    meta_path.write_text(json.dumps(meta))
                rebuild(self.root)
                with self.assertRaisesRegex(ValueError, 'SHA256'):
                    validate(self.root)

    def test_source_refs_missing_and_provenance_rules(self):
        original, body = read_note(self.note)
        cases = [
            dict(source_refs=['raw/2026/11/12-missing-deadbeef']),
            dict(source_refs=['../outside']),
            dict(source_refs=self.source_ref),
            dict(source_refs=[], provenance='sourced'),
            dict(source_refs=[], provenance='verified'),
            dict(source_refs=[], provenance='drafted', provenance_note='AI 整理起始卡'),
            dict(provenance='invalid'),
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                write_note(self.note, dict(original, **changes), body)
                rebuild(self.root)
                with self.assertRaises(ValueError):
                    validate(self.root)
        write_note(self.note, original, body)
        meta_path = self.root / 'vault' / self.source_ref / 'meta.json'
        source_meta = json.loads(meta_path.read_text())
        source_meta.update(voided=True, reason='Synthetic source withdrawn')
        meta_path.write_text(json.dumps(source_meta))
        rebuild(self.root)
        with self.assertRaisesRegex(ValueError, 'non-voided'):
            validate(self.root)
        with self.assertRaisesRegex(ValueError, 'voided'):
            ingest(self.root, self.source, 'fixture')
        draft = dict(original, status='draft')
        draft.pop('provenance')
        draft.pop('source_refs')
        write_note(self.note, draft, body)
        rebuild(self.root)
        self.assertEqual(validate(self.root), 1)
        # Only the four migrated IDs can remain active without raw evidence.
        self.note.unlink()
        for count, key in enumerate(('CHEM-MOL-001', 'CHEM-DENSITY-001', 'BIO-NA-001', 'BIO-DNA-002'), 1):
            subject = 'chemistry' if key.startswith('CHEM-') else 'biology'
            path = self.root / f'vault/knowledge/{subject}/{key}.md'
            legacy = dict(draft, id=key, subject=subject, status='active', provenance='drafted',
                          source_refs=[], provenance_note='AI 整理起始卡；待补证据')
            write_note(path, legacy, '# Synthetic legacy fixture\n')
            rebuild(self.root)
            self.assertEqual(validate(self.root), count)

    def test_raw_missing_meta_or_source(self):
        for missing in ('meta.json', 'source.bin'):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / 'input.bin'
                source.write_bytes(b'Synthetic missing-file fixture')
                ref = ingest(root, source, 'missing')
                (root / 'vault' / ref / missing).unlink()
                with self.assertRaisesRegex(ValueError, 'meta.json' if missing == 'meta.json' else 'source file'):
                    validate(root)


if __name__ == '__main__':
    unittest.main()
