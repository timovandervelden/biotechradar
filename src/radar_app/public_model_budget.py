"""Extra vaste bovengrens voor betaalde calls vanuit het openbare prototype.

Elke poging verbruikt vooraf de maximale profielkosten. Geen automatische
terugbetaling bij fouten of herstart: onbekend verbruik blijft gereserveerd.
Dit is een proeflimiet, geen vervanging van de bestaande runboekhouding.
"""
from contextvars import ContextVar
from contextlib import closing
from decimal import Decimal, ROUND_UP
from pathlib import Path
import sqlite3

from .model_execution import reservation_for_profile, ModelExecutionPreparationError
from .storage_core import StorageBudgetError

PUBLIC_REQUEST = ContextVar('radar_public_request', default=False)


class PublicModelBudget:
    def __init__(self, transport, path: Path, limit: Decimal = Decimal('1')):
        if not limit.is_finite() or limit <= 0:
            raise ValueError('Het openbare proefbudget moet positief en eindig zijn.')
        self.transport, self.path = transport, Path(path)
        self.limit = int(limit * 1_000_000)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS public_model_charges '
                       '(id INTEGER PRIMARY KEY, amount INTEGER NOT NULL, '
                       'created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')

    def __getattr__(self, name):
        return getattr(self.transport, name)

    def __call__(self, frozen):
        if PUBLIC_REQUEST.get():
            try:
                maximum = reservation_for_profile(frozen.get('model'))
            except ModelExecutionPreparationError as error:
                raise StorageBudgetError('Geen controleerbare kostengrens voor deze openbare modelaanvraag.') from error
            amount = int((maximum * 1_000_000).to_integral_value(rounding=ROUND_UP))
            if amount <= 0:
                raise StorageBudgetError('Geen positieve kostenraming voor deze openbare modelaanvraag.')
            with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                used = db.execute('SELECT COALESCE(SUM(amount), 0) FROM public_model_charges').fetchone()[0]
                if used + amount > self.limit:
                    raise StorageBudgetError('Het openbare AI-proefbudget is bereikt. Opgeslagen resultaten blijven beschikbaar.')
                db.execute('INSERT INTO public_model_charges(amount) VALUES (?)', (amount,))
        return self.transport(frozen)
