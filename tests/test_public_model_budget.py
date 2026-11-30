"""Publieke betaalgrens: foutgevallen vastgelegd voor implementatie.

Geen kostenprofiel, gelijktijdige calls, providerfout en herstart mogen de
grens niet omzeilen. Interne verwerking blijft buiten deze extra proefgrens.
"""
import tempfile
import unittest
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from tests._job_store_fake import MemoryJobStore
from src.radar_app.public_model_budget import PUBLIC_REQUEST, PublicModelBudget
from src.radar_app.storage_core import StorageBudgetError


PROFILE = dict(max_input_tokens=1000, max_output_tokens=1000, max_reasoning_tokens=0,
               input_price_eur_per_million='10', output_price_eur_per_million='10',
               reasoning_price_eur_per_million='0', currency_rate_eur='1', surcharge_ratio='0')


class PublicModelBudgetTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'budget.sqlite3'
        self.calls = []

    def tearDown(self):
        self.temp.cleanup()

    def transport(self, frozen):
        self.calls.append(frozen)
        return {'usage': {}, 'content': '{}'}

    def public_call(self, guarded, profile=PROFILE):
        token = PUBLIC_REQUEST.set(True)
        try:
            return guarded({'model': profile})
        finally:
            PUBLIC_REQUEST.reset(token)

    def test_public_limit_survives_restart_and_internal_call_is_unchanged(self):
        guarded = PublicModelBudget(self.transport, self.path, Decimal('.02'))
        self.public_call(guarded)
        restarted = PublicModelBudget(self.transport, self.path, Decimal('.02'))
        with self.assertRaises(StorageBudgetError):
            self.public_call(restarted)
        restarted({'model': {}})
        self.assertEqual(len(self.calls), 2)

    def test_missing_costs_fail_before_provider(self):
        guarded = PublicModelBudget(self.transport, self.path, Decimal('1'))
        with self.assertRaises(StorageBudgetError):
            self.public_call(guarded, {})
        self.assertFalse(self.calls)

    def test_concurrent_calls_reserve_atomically(self):
        guarded = PublicModelBudget(self.transport, self.path, Decimal('.02'))
        def call(_):
            try:
                self.public_call(guarded)
                return True
            except StorageBudgetError:
                return False
        with ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(sum(pool.map(call, range(5))), 1)
        self.assertEqual(len(self.calls), 1)

    def test_unknown_provider_outcome_keeps_reservation(self):
        def failed(_):
            raise TimeoutError('unknown provider outcome')
        guarded = PublicModelBudget(failed, self.path, Decimal('.02'))
        with self.assertRaises(TimeoutError):
            self.public_call(guarded)
        with self.assertRaises(StorageBudgetError):
            self.public_call(guarded)

    def test_preserves_transport_preflight_method(self):
        class Transport:
            def build_preflight_payload(self, frozen):
                return frozen
            def __call__(self, frozen):
                return frozen
        guarded = PublicModelBudget(Transport(), self.path, Decimal('1'))
        self.assertEqual(guarded.build_preflight_payload({'test': 1}), {'test': 1})

    def test_background_jobs_keep_public_cost_boundary(self):
        from src.radar_app.configuration import RadarConfig
        from src.radar_app.server import RadarApplication
        config = RadarConfig('postgresql://test@localhost/test', None, '127.0.0.1', 0,
                             Path('schema.sql'), Path('.'))
        app = RadarApplication(config, store=MemoryJobStore())
        done, values = Event(), []
        def operation(progress):
            values.append(PUBLIC_REQUEST.get())
            done.set()
            return {'status': 'succeeded'}
        token = PUBLIC_REQUEST.set(True)
        try:
            app.start_job('test', operation)
        finally:
            PUBLIC_REQUEST.reset(token)
        self.assertTrue(done.wait(3))
        self.assertEqual(values, [True])


if __name__ == '__main__':
    unittest.main()
