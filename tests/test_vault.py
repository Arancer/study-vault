import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from vault import compute, draw, empty_state, load_events, read_note, rebuild, record, validate, weight, write_note


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.note = self.root / 'vault/knowledge/chemistry/K-1.md'
        write_note(self.note, dict(id='K-1', type='knowledge', title='test', subject='chemistry',
                                  status='active', priority=3, revision=1), '# Test\n')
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


if __name__ == '__main__':
    unittest.main()
