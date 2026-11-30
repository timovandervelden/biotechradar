"""Gevolgde ontwikkelingen (baseline): overzicht, voorstel uit signalen, validatie en geschiedenis.

Besluit productontwerper, 28 september 2026: de pagina Ontwikkelingen toont de ontwikkelingen die we
volgen, met de signalen eronder. Zij werkt net als Te beoordelen en leest alleen:

- de versies van de ontwikkelingen (baseline_development_versions);
- de actuele plaatsing per signaal (signal_placements);
- de kaarten van de geplaatste signalen.

Zij rekent geen kandidaatdossiers uit de oude route door. Daardoor blijft zij snel, hoeveel
ontwikkelingscycli er ook zijn gedraaid.

Een baseline ontstaat uit signalen, via het codeboek (29 september 2026, contract 04b):

1. AI leest alle relevante signalen die nog niet onder een gevolgde ontwikkeling staan en schrijft
   eerst definities: object, verandering, typen, ankers en grenzen. Het model leest de hele periode in
   één aanroep, zodat het verbanden over de maanden heen vindt; alleen als dat niet binnen de
   invoergrens past, leest het in groepen en voegt de definities daarna samen.
2. Daarna toetst de AI ieder signaal tegen alle definities. Een signaal hoort alleen bij een
   ontwikkeling als het een anker laat zien, met een letterlijke bronpassage.
3. Een voorgestelde ontwikkeling blijft alleen staan met minstens vier meldingen uit twee bronnen
   (besluit productontwerper, 29 september 2026: de baseline beslaat twaalf maanden; twee meldingen is dan te weinig).

Een mens valideert iedere voorgestelde ontwikkeling. Iedere wijziging is een nieuwe versie met
tijdstip; niets wordt overschreven.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any, Callable, Collection

from .herkomst import door_mens
from ..kaart_context import huidige_kaartenset
from ..ontdubbelen import signal_relations
from ..taalmodel import TaalmodelFout
from .bakscore import bak_questions, bepaal_bakscore, menselijke_bakscore
from .beleid_jev import bepaal_beleid, toets_nodig as beleid_toets_nodig, versie as beleid_versie
from .briefing_jev import bepaal_briefing, toets_nodig as briefing_toets_nodig
from .baseline import card_summary
from .beschrijving import menselijke_beschrijving, schrijf_beschrijving
from .duiding_tekst import schrijf_duiding
from .definitie import DEFINITION_EDIT_KEYS, definition_of, edited_definition, zelfde_definitie
from .dossier import dossier
from .fase_voorstel import EERDER_DAGEN
from .feiten import feiten_voor_model
from .levensloop import STOPPEN, OntwikkelingStatus
from .kern import kaart, kaart_view, normalise_kern, normalise_knelpunt, oordeel_opgave
from .opgaven_jev import bepaal_opgaven, met_voorstel, toets_nodig
from .richting import deelopgave_overzicht
from .teksten import beschrijving_nodig
from . import innovatie
from .plaatsing import (BASELINE_ORIGIN, IN_DE_BAK, RELEVANT_OUTCOME, SignaalPlek, SignalPlacementService, candidate_block_reason, is_target,
                        signaal_plek)
from .plaatsing_jev import ROLLEN
from .weergave import BASELINE_MIN_SIGNALS, BASELINE_MIN_SOURCES, HERKOMST, Signaalbeeld, bouw_weergave, drempel_voor


BASELINE_MAX_SIGNALS = 600
BASELINE_MAX = 20
BASELINE_TASK = (
    "Stel de baseline op: de belangrijkste ontwikkelingen in biotech voor voedsel, landbouw en biobased die deze signalen laten zien. "
    f"De signalen komen uit twaalf maanden. Na de toets houdt een ontwikkeling alleen stand met minstens {BASELINE_MIN_SIGNALS} "
    f"afzonderlijke meldingen uit {BASELINE_MIN_SOURCES} bronnen. Kies daarom veranderingen die over langere tijd terugkomen, "
    "geen eenmalige gebeurtenis."
)


def history_entries(versions: list[dict[str, Any]], events: list[dict[str, Any]], titles: dict[str, str],
                    signal_titles: dict[str, str]) -> list[dict[str, Any]]:
    """Leesbare geschiedenis: wat is er met een ontwikkeling gebeurd, en wanneer. Nieuwste eerst."""
    entries = []
    previous: dict[str, dict[str, Any]] = {}
    for version in versions:
        before = previous.get(version["baseline_id"])
        if before is None:
            what = {"proposed": "Voorgesteld", "accepted": "Aangemaakt en gevolgd"}.get(version["status"], "Aangemaakt")
        elif before["status"] != version["status"]:
            what = {"accepted": "Gevalideerd: we volgen deze ontwikkeling", "rejected": "Afgewezen",
                    "retired": "Ingetrokken", "proposed": "Teruggezet naar voorstel"}.get(version["status"], "Status gewijzigd")
        elif (before["title"], before["change_sentence"]) != (version["title"], version["change_sentence"]):
            what = "Titel of veranderingszin aangepast"
        else:
            what = "Nieuwe versie"
        entries.append({"at": version["created_at"], "baseline_id": version["baseline_id"], "kind": "ontwikkeling",
                        "text": what, "detail": version.get("reason") or "", "version_number": version["version_number"],
                        "title": version["title"]})
        previous[version["baseline_id"]] = version
    for event in events:
        signal = signal_titles.get(event["signal_card_id"]) or event["signal_card_id"]
        now_on, before_on = event.get("baseline_id"), event.get("previous_baseline_id")
        if now_on and event["status"] in {"voorstel", "akkoord"}:
            if before_on == now_on and event.get("previous_status") == "voorstel" and event["status"] == "akkoord":
                text = "Signaal geaccordeerd"
            elif before_on == now_on:
                continue
            else:
                text = "Signaal voorgesteld" if event["status"] == "voorstel" else "Signaal geplaatst"
            entries.append({"at": event["created_at"], "baseline_id": now_on, "kind": "signaal", "text": text,
                            "detail": signal, "signal_card_id": event["signal_card_id"], "title": titles.get(now_on)})
        if before_on and before_on != now_on and event.get("previous_status") in {"voorstel", "akkoord"}:
            entries.append({"at": event["created_at"], "baseline_id": before_on, "kind": "signaal",
                            "text": "Signaal weggehaald", "detail": signal, "signal_card_id": event["signal_card_id"],
                            "title": titles.get(before_on)})
    return sorted(entries, key=lambda e: str(e["at"]), reverse=True)


def jev_vragen() -> dict[str, Any]:
    """De vragen die Jev krijgt, zodat de lezer in het dossier ziet wat er wordt getoetst. Zelfde tekst als in de aanroep."""
    k = kaart()
    tekst = k["toets"]["opgaven"]
    return {
        "opgaven": {"raakt": {"type": "noul", "instructions": tekst["vraag"], "criteria": {"true": tekst["ja_als"], "false": tekst["nee_als"]}},
                    "richting": {"type": "choice", "instructions": tekst["richting"], "criteria": {w["id"]: w["tekst"] for w in k["richtingen"]}}},
        "bakscore": bak_questions(k),
        "plaatsing": {"rol": {"type": "choice", "instructions": "Welke rol heeft het signaal voor deze ontwikkeling?", "criteria": ROLLEN},
                      "anker": {"type": "noul", "instructions": "Laat het signaal dit anker van de ontwikkeling letterlijk zien? Per anker één kans."}},
    }


def _innovatie_reden(waarde: innovatie.Waarde | None) -> str:
    if not waarde:
        return "Innovatie weggehaald."
    if not waarde["ids"]:
        return "Bewust geen vaste innovatie: beleid of regels die meer innovaties raken."
    hoofd, *ook = waarde["ids"]
    return f"Innovatie bevestigd: {hoofd}" + (f"; raakt ook {', '.join(ook)}." if ook else ".")


def opgave_reden(raw: dict[str, Any]) -> str:
    naam = kaart()["deelopgaven"][str(raw["deelopgave"]).strip().upper()]["naam"]
    if raw.get("geraakt") is False:
        return f"Opgave {naam} weggehaald door medewerker: de ontwikkeling raakt haar niet."
    delen = [f"richting {raw['richting']}" if raw.get("richting") else "",
             (f"fase {raw['fase']}" if raw["fase"] else "fase weggehaald") if "fase" in raw else ""]
    return f"Opgave {naam} bevestigd door medewerker" + "".join(f", {d}" for d in delen if d) + "."


class FollowedDevelopments:
    """De pagina Ontwikkelingen: gevolgde ontwikkelingen, baselinevoorstel en geschiedenis."""

    def __init__(self, store: Any, placements: SignalPlacementService, transport: Any = None, fallback_profile: Any = None,
                 *, require_managed: bool = False, jev_transport: Any = None,
                 duiding_invoer: Callable[[dict[str, Any], dict[str, dict[str, Any]]], dict[str, Any]] | None = None,
                 beleid_dossiers: Callable[[list[dict[str, Any]]], dict[str, dict[str, Any]]] | None = None):
        self.store = store
        self.placements = placements
        self.transport = transport
        self.fallback_profile = fallback_profile
        self.require_managed = require_managed
        self.jev_transport = jev_transport
        # Bouwt de duidingsblokken (ontwikkeling, blokken, verwijzingen) voor de duidingstekst; de briefing-code levert hem.
        self.duiding_invoer = duiding_invoer
        # Per knelpunt het dossier van de pagina Beleid, uit alle gevolgde ontwikkelingen (de markt); de pagina Beleid levert hem.
        self.beleid_dossiers = beleid_dossiers

    # ------------------------------------------------------------ lezen
    def overview(self, since: date | None = None) -> dict[str, Any]:
        baselines = self.store.list_baselines()
        placements = self.store.current_placements()
        placed = {c for c, p in placements.items() if p["status"] in {"voorstel", "akkoord"}}
        cards = self.store.cards_by_id(sorted(placed))
        # Dezelfde bron (uitgever) als bij valideren en in de signalenlijst.
        rows = {r["signal_card_id"]: r for r in self.store.all_signal_feed_rows()} if placed else {}
        # Hetzelfde nieuws uit meer bronnen geeft één stem voor de plek op de X-curve (`ontdubbelen`).
        paren = [p for p in self.store.signal_card_relations(sorted(placed))["pairs"] if p[2] != "mogelijk_zelfde_event"] if placed else []
        relaties = signal_relations([rows[c] for c in sorted(placed) if c in rows], paren)
        titles = {b["baseline_id"]: (b.get("content") or {}).get("title") for b in baselines}
        # Triage per geplaatst signaal: de basis voor het kernvoorstel en de plek op de X-curve (deelopgaven en fase). Geen modelaanroep.
        triage = self.store.triage_state_for_cards(sorted(placed)) if placed else {}
        eerder = date.today() - timedelta(days=EERDER_DAGEN)
        signal_titles = {c: card_summary(c, cards.get(c) or {})["title"] for c in placed}
        entries = history_entries(self.store.baseline_versions(), self.store.placement_events(), titles, signal_titles)
        per_baseline: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            per_baseline.setdefault(entry["baseline_id"], []).append(entry)
        beeld = Signaalbeeld(placements=placements, cards=cards, rows=rows, relaties=relaties, triage=triage, eerder=eerder,
                             geschiedenis=per_baseline, gegroepeerd=self.placements._grouped)
        followed = [bouw_weergave(b, beeld, since) for b in baselines if b["status"] == "accepted"]
        followed.sort(key=lambda d: (d["demo"], -d["counts"]["akkoord"], str(d["title"] or "")))
        kaarten, vandaag = huidige_kaartenset(), date.today()
        inname = Counter(str(r.get("published_at") or "")[:7] for r in rows.values() if r.get("published_at"))
        for d in followed:
            d["dossier"] = dossier(d, kaarten, vandaag, inname)
        # Het dossier van de pagina Beleid hangt aan alle gevolgde ontwikkelingen; daarom pas na alle dossiers.
        beleid = self.beleid_dossiers(followed) if self.beleid_dossiers else {}
        for d in followed:
            d["dossier"]["beleid"]["dossiers"] = [beleid[kp["id"]] for kp in d["dossier"]["stokt"]["knelpunten"] if kp["id"] in beleid]
        # Eén wachtrij: voorstellen uit de baseline en uit patronen in de bak, met hun herkomst erbij.
        proposals = [bouw_weergave(b, beeld, since) for b in baselines if b["status"] == "proposed" and b.get("origin") in HERKOMST]
        proposals.sort(key=lambda d: (bool(d["blocked_reason"]), -d["counts"]["akkoord"] - d["counts"]["voorstel"], str(d["title"] or "")))
        new_signals = {c for d in followed for c in d["period"]["new_signal_ids"]}
        kaart = kaart_view()
        beleid_tegen = beleid_versie()
        return {
            "status": "ready", "since": since.isoformat() if since else None,
            "followed": followed, "proposals": proposals,
            "deelopgaven": deelopgave_overzicht(followed, kaart["deelopgaven"]),
            "history": entries[:200],
            "counts": {"followed": len(followed), "demo": sum(1 for d in followed if d["demo"]), "proposals": len(proposals),
                       "signals_accepted": sum(d["counts"]["akkoord"] for d in followed),
                       "signals_proposed": sum(d["counts"]["voorstel"] for d in followed),
                       "wacht": len(proposals) + sum(d["counts"]["voorstel"] for d in followed),
                       "new_since": len(new_signals),
                       "without_definition": sum(1 for d in followed + proposals if not d["definitie"] and not d["demo"]),
                       "opgaven_te_toetsen": sum(1 for d in followed if toets_nodig(d)),
                       "opgaven_onbevestigd": sum(1 for d in followed if any(not door_mens(o) for o in d["opgaven"])),
                       "beleid_te_toetsen": sum(1 for d in followed if beleid_toets_nodig(d, beleid_tegen)),
                       "briefing_te_vragen": sum(1 for d in followed if briefing_toets_nodig(d)),
                       "teksten_te_schrijven": sum(1 for d in followed if not d["demo"] and beschrijving_nodig(d)),
                       "retired": sum(1 for b in baselines if b["status"] in {"retired", "rejected"})},
            "kaart": kaart,
            "jev_vragen": jev_vragen(),
            "configured": self.transport is not None,
            "jev_configured": self.jev_transport is not None,
            "model_calls": 0,
        }

    def _view(self, baseline_id: str) -> dict[str, Any]:
        """De weergave van één ontwikkeling, zoals het overzicht haar toont."""
        overzicht = self.overview()
        view = next((d for d in overzicht["followed"] + overzicht["proposals"] if d["baseline_id"] == baseline_id), None)
        if view is None:
            raise ValueError("Deze ontwikkeling bestaat niet of wordt niet gevolgd.")
        return view

    # ------------------------------------------------------------ beschrijving en score per bak (AI stelt voor, mens bevestigt)
    def beschrijf(self, baseline_id: str) -> dict[str, Any]:
        """Knop "Schrijf beschrijving (AI)": enkele zinnen met noten naar de signalen met akkoord, als nieuwe versie."""
        view = self._view(baseline_id)
        ids = [p["signal_card_id"] for p in view["signals"] if p["placement_status"] == "akkoord"]
        rows = {r["signal_card_id"]: r for r in self.store.all_signal_feed_rows()} if ids else {}
        samenvattingen = {c: str((rows.get(c) or {}).get("summary") or "")[:600] for c in ids}
        beschrijving = schrijf_beschrijving(self.store, self.transport, self.placements._profile(), view, samenvattingen, feiten_voor_model(view["feiten"]))
        saved = self.store.vul_baseline_aan(baseline_id, lambda _: {"beschrijving": beschrijving},
                                            f"Beschrijving geschreven door AI uit {len(beschrijving['bronnen'])} signalen.")
        return {"status": "stored", "baseline": saved, "beschrijving": beschrijving, "model_calls": 1, "cost_eur": beschrijving.get("kosten_eur")}

    def duid(self, baseline_id: str) -> dict[str, Any]:
        """De duidingstekst (voor de opgave, voor RVO) uit de duidingsblokken van de ontwikkelkaart, als nieuwe versie.
        De briefing kopieert deze tekst."""
        if self.duiding_invoer is None:
            raise TaalmodelFout("Geen invoerbouwer voor de duiding ingesteld.")
        view = self._view(baseline_id)
        cards = self.store.cards_by_id([p["signal_card_id"] for p in view["signals"]])
        duiding = schrijf_duiding(self.store, self.transport, self.placements._profile(), view, self.duiding_invoer(view, cards))
        saved = self.store.vul_baseline_aan(baseline_id, lambda _: {"duiding": duiding}, "Duiding geschreven door AI uit de blokken van de ontwikkelkaart.")
        return {"status": "stored", "baseline": saved, "duiding": duiding, "model_calls": 1, "cost_eur": duiding.get("kosten_eur")}

    def bepaal_opgaven(self, baseline_id: str | None = None, progress: Callable[..., None] | None = None,
                       alleen: Collection[str] | None = None) -> dict[str, Any]:
        """Knop "Bepaal opgaven (Jev)": welke deelopgaven raakt de ontwikkeling, en in welke richting. Eén Jev-aanroep per ontwikkeling.

        Zonder `baseline_id`: de gevolgde ontwikkelingen die nog nooit zijn getoetst of sindsdien veel signalen kregen
        (`toets_nodig`), met `alleen` beperkt tot die ontwikkelingen. Met `baseline_id`: alleen die ontwikkeling. De opgaven
        van Jev zijn een voorstel; de mens beslist.
        """
        if self.jev_transport is None:
            raise ValueError("Jev is niet ingesteld; de opgaven kunnen niet worden bepaald.")
        overzicht = self.overview()
        if baseline_id is None:
            views = [d for d in overzicht["followed"] if toets_nodig(d) and (alleen is None or d["baseline_id"] in alleen)]
        else:
            views = [d for d in overzicht["followed"] + overzicht["proposals"] if d["baseline_id"] == baseline_id]
            if not views:
                raise ValueError("Deze ontwikkeling bestaat niet.")
        uit: dict[str, Any] = {"status": "succeeded", "getoetst": [], "geen_kandidaten": [], "model_calls": 0}
        for n, view in enumerate(views):
            if progress:
                progress(n, len(views), 0)
            geraakt = self._toets_opgaven(view)
            if geraakt is None:
                uit["geen_kandidaten"].append({"baseline_id": view["baseline_id"], "title": view["title"]})
                continue
            uit["model_calls"] += 1
            uit["getoetst"].append({"baseline_id": view["baseline_id"], "title": view["title"], "geraakt": geraakt})
        return uit

    def _toets_opgaven(self, view: dict[str, Any]) -> list[str] | None:
        """Eén Jev-aanroep en een nieuwe versie. Geeft de deelopgaven die Jev geraakt vindt, of None zonder kandidaten."""
        uitkomst = bepaal_opgaven(self.jev_transport, self.store, view)
        if uitkomst is None:
            return None
        geraakt = [o["deelopgave"] for o in uitkomst["voorstel"]]
        self.store.vul_baseline_aan(view["baseline_id"], lambda inhoud: met_voorstel(inhoud, uitkomst), (
            f"Opgaven getoetst door Jev: {', '.join(geraakt) or 'geen'} geraakt van {len(uitkomst['opgaven_jev']['kandidaten'])} kandidaten. "
            "Nog niet bevestigd."))
        return geraakt

    def bepaal_beleid(self, progress: Callable[..., None] | None = None, alleen: Collection[str] | None = None) -> dict[str, Any]:
        """Knop "Toets beleid (Jev)": per kernpunt uit de beleidsankers of de ontwikkeling in lijn loopt met het beleid.
        Eén Jev-aanroep per gevolgde ontwikkeling die nog niet is getoetst, of sindsdien veel signalen of nieuwe ankers kreeg."""
        tegen = beleid_versie()

        def toets(view: dict[str, Any]) -> tuple[dict[str, Any], str]:
            inhoud = bepaal_beleid(self.jev_transport, self.store, view)
            oordelen = [k["oordeel"] for k in inhoud["beleid_jev"]["kernpunten"].values()]
            return inhoud, (f"Beleid getoetst door Jev: {oordelen.count('in_lijn')} in lijn en {oordelen.count('spanning')} spanning "
                            f"van {len(oordelen)} kernpunten. Nog niet bevestigd.")
        return self._jev_reeks(lambda d: beleid_toets_nodig(d, tegen), toets, "het beleid kan niet worden getoetst", progress, alleen)

    def bereid_briefing(self, progress: Callable[..., None] | None = None, alleen: Collection[str] | None = None) -> dict[str, Any]:
        """Knop "Bereid briefing voor (Jev)": Jev beantwoordt de gesloten vragen voor de briefing (bijdrage, wat nodig is,
        regeling). Eén Jev-aanroep per gevolgde ontwikkeling die nog niet is gevraagd, of sindsdien veranderde."""
        def toets(view: dict[str, Any]) -> tuple[dict[str, Any], str]:
            cards = self.store.cards_by_id([p["signal_card_id"] for p in view["signals"]])
            inhoud = bepaal_briefing(self.jev_transport, self.store, view, cards)
            return inhoud, "Vragen voor de briefing beantwoord door Jev. Nog niet bevestigd."
        return self._jev_reeks(briefing_toets_nodig, toets, "de vragen voor de briefing kunnen niet worden beantwoord", progress, alleen)

    def bereid_voor(self, alleen: Collection[str]) -> dict[str, Any]:
        """De Jev-stappen die een briefing leest, alleen voor deze ontwikkelingen en alleen waar het nodig is: opgaven,
        beleid en de vragen voor de briefing. Zonder Jev gebeurt niets; de briefing leest dan wat er al is."""
        if self.jev_transport is None:
            return {"model_calls": 0, "jev": False}
        stappen = {"opgaven": self.bepaal_opgaven(alleen=alleen), "beleid": self.bepaal_beleid(alleen=alleen),
                   "briefing": self.bereid_briefing(alleen=alleen)}
        return {"model_calls": sum(s["model_calls"] for s in stappen.values()), "jev": True,
                **{stap: len(s["getoetst"]) for stap, s in stappen.items()}}

    def _jev_reeks(self, nodig: Callable[[dict[str, Any]], bool], toets: Callable[[dict[str, Any]], tuple[dict[str, Any], str]],
                   zonder_jev: str, progress: Callable[..., None] | None, alleen: Collection[str] | None = None) -> dict[str, Any]:
        """Eén Jev-stap over de gevolgde ontwikkelingen die haar nodig hebben, met `alleen` beperkt tot die ontwikkelingen;
        iedere uitkomst wordt een nieuwe versie."""
        if self.jev_transport is None:
            raise ValueError(f"Jev is niet ingesteld; {zonder_jev}.")
        views = [d for d in self.overview()["followed"] if nodig(d) and (alleen is None or d["baseline_id"] in alleen)]
        uit: dict[str, Any] = {"status": "succeeded", "getoetst": [], "model_calls": 0}
        for n, view in enumerate(views):
            if progress:
                progress(n, len(views), 0)
            inhoud, reden = toets(view)
            # Een Jev-aanroep duurt lang; wie intussen de ontwikkeling stopte, krijgt haar niet terug.
            if self._baseline(view["baseline_id"])["status"] != view["status"]:
                continue
            self.store.vul_baseline_aan(view["baseline_id"], lambda _, inhoud=inhoud: inhoud, reden)
            uit["model_calls"] += 1
            uit["getoetst"].append({"baseline_id": view["baseline_id"], "title": view["title"]})
        return uit

    def bakscore_bepalen(self, baseline_id: str) -> dict[str, Any]:
        """Knop "Bepaal score per bak (Jev)": helpt of remt de ontwikkeling per bak, als AI-hypothese met kans."""
        view = self._view(baseline_id)
        bakscore = bepaal_bakscore(self.jev_transport, self.store, view)
        saved = self.store.vul_baseline_aan(baseline_id, lambda _: {"bakscore": bakscore}, "Score per bak bepaald door Jev; nog niet bevestigd.")
        return {"status": "stored", "baseline": saved, "bakscore": bakscore, "model_calls": 1}

    # ------------------------------------------------------------ baseline uit signalen (AI, codeboek)
    def propose(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Stel ontwikkelingen voor uit alle relevante signalen die nog niet onder een gevolgde ontwikkeling staan.

        Eerst definities (ontdekken), dan alle signalen indelen tegen het codeboek, dan de drempel van vier meldingen.
        """
        rows = {r["signal_card_id"]: r for r in self.placements._relevant_rows()}
        placements = self.store.current_placements()
        baselines = self.store.list_baselines()
        # Signalen onder een gevolgde of voorgestelde ontwikkeling blijven daar. Demo-ontwikkelingen tellen niet mee.
        targets = [b for b in baselines if is_target(b) and not (b.get("content") or {}).get("demo")]
        keep = {b["baseline_id"] for b in targets}
        live = {b["baseline_id"] for b in baselines if is_target(b)}

        def available(card_id: str) -> bool:
            p = placements.get(card_id)
            if p is None:
                return rows[card_id]["triage"]["outcome"] == RELEVANT_OUTCOME
            return signaal_plek(p, keep) in IN_DE_BAK
        pool = sorted((c for c in rows if available(c)), key=lambda c: str(rows[c].get("published_at") or ""))[-BASELINE_MAX_SIGNALS:]
        if len(pool) < BASELINE_MIN_SIGNALS:
            return {"status": "nothing_to_do", "message": "Te weinig relevante signalen voor een baseline.", "proposals": [], "model_calls": 0}
        # Een signaal onder een demo-ontwikkeling gaat alleen naar een nieuw voorstel, niet naar de bak.
        protect = {c for c in pool if signaal_plek(placements.get(c), live) is SignaalPlek.ONDER_ONTWIKKELING}
        result = self.placements.codebook_round(pool, rows, placements, targets=targets, task=BASELINE_TASK,
                                                min_signals=BASELINE_MIN_SIGNALS, min_sources=BASELINE_MIN_SOURCES, limit=BASELINE_MAX,
                                                origin=BASELINE_ORIGIN, protect=protect, progress=progress)
        return {"status": "succeeded" if result["status"] in {"succeeded", "nothing_found"} else result["status"],
                "message": result.get("message"), "proposals": result["proposals"], "al_bekend": result.get("al_bekend", []),
                "signals_considered": len(pool),
                "definitions_found": result["definitions_found"], "route": result.get("route"), "placed": result["placed"], "bin": result["bin"],
                "no_development": result["no_development"], "not_checked": result["not_checked"],
                "model_calls": result["model_calls"], "cost_eur": result["cost_eur"], "run_ids": result["run_ids"]}

    def define_missing(self, progress: Callable[..., None] | None = None) -> dict[str, Any]:
        """Knop "Maak ontbrekende definities (AI)": object, ankers en grenzen voor ontwikkelingen zonder definitie."""
        return self.placements.define_missing(progress)

    # ------------------------------------------------------------ menselijke besluiten
    def _baseline(self, baseline_id: str) -> dict[str, Any]:
        baseline = next((b for b in self.store.list_baselines() if b["baseline_id"] == baseline_id), None)
        if baseline is None:
            raise ValueError("Deze ontwikkeling bestaat niet.")
        return baseline

    def _move_signals(self, baseline_id: str, status: str, reason: str) -> int:
        placements = self.store.current_placements()
        items = []
        for card_id, p in placements.items():
            if p.get("baseline_id") != baseline_id or p["status"] not in {"voorstel", "akkoord"}:
                continue
            if status == "akkoord":
                items.append({"signal_card_id": card_id, "status": "akkoord", "baseline_id": baseline_id, "role": p.get("role") or "supporting",
                              "rationale": p.get("rationale"), "passage": p.get("passage"), "confidence": p.get("confidence"),
                              "origin": "mens", "reason": reason})
            else:
                items.append({"signal_card_id": card_id, "status": "bak", "origin": "mens", "reason": reason})
        return len(self.store.save_placements(items))

    def validate(self, baseline_id: str, payload: Any) -> dict[str, Any]:
        """De gebruiker valideert een voorgestelde baseline-ontwikkeling: we gaan haar volgen."""
        payload = payload if isinstance(payload, dict) else {}
        if set(payload) - {"title", "change_sentence", "reason"}:
            raise ValueError("Stuur alleen titel, veranderingszin en reden.")
        baseline = self._baseline(baseline_id)
        if baseline["status"] != "proposed" or baseline.get("origin") not in HERKOMST:
            raise ValueError("Alleen een voorgestelde ontwikkeling uit signalen kan hier worden gevalideerd.")
        rows = {r["signal_card_id"]: r for r in self.placements._relevant_rows()}
        current = [c for c, p in self.store.current_placements().items() if p.get("baseline_id") == baseline_id and p["status"] in {"voorstel", "akkoord"}]
        blocked = candidate_block_reason(self.placements._grouped(current, rows), *drempel_voor(baseline))
        if blocked:
            raise ValueError(blocked)
        content = {k: str(payload[k]).strip() for k in ("title", "change_sentence") if str(payload.get(k) or "").strip()}
        saved = self.store.decide_baseline(baseline_id, {"status": "accepted", "content": content,
                                                         "reason": str(payload.get("reason") or "Gevalideerd als baseline-ontwikkeling.")[:800]})
        accepted = self.placements.akkoord_bij_volgen(baseline_id, wie="opgavespecialist", reden="Akkoord bij validatie: zelfde innovatie als de ontwikkeling.")
        return {"status": "stored", "baseline": saved, "accepted_signals": accepted, **self._opgaven_na_validatie(baseline_id)}

    def _opgaven_na_validatie(self, baseline_id: str) -> dict[str, Any]:
        """Na valideren toetst Jev de opgaven. Lukt dat niet, dan blijft de validatie staan; de knop kan het later opnieuw."""
        if self.jev_transport is None:
            return {"model_calls": 0, "opgaven_toets": "Jev is niet ingesteld. De opgaven zijn niet getoetst."}
        try:
            geraakt = self._toets_opgaven(self._view(baseline_id))
        except (RuntimeError, ValueError) as error:
            return {"model_calls": 0, "opgaven_toets": f"Opgaven niet getoetst: {str(error)[:200]}"}
        if geraakt is None:
            return {"model_calls": 0, "opgaven_toets": "Geen kandidaat-opgaven uit de triage. De opgaven zijn niet getoetst."}
        return {"model_calls": 1, "opgaven_toets": "Opgaven getoetst door Jev."}

    def voeg_samen(self, baseline_id: str, payload: Any) -> dict[str, Any]:
        """Voeg een voorstel samen met een bekende ontwikkeling: de signalen gaan als voorstel onder die ontwikkeling,
        het voorstel sluit als afgewezen met een verwijzing. Geen signaal raakt kwijt; de mens bevestigt de signalen daarna in strook 2."""
        payload = payload if isinstance(payload, dict) else {}
        if set(payload) - {"target_baseline_id", "reason"}:
            raise ValueError("Stuur de doelontwikkeling en een reden.")
        baseline = self._baseline(baseline_id)
        if baseline["status"] != "proposed":
            raise ValueError("Alleen een voorstel kan worden samengevoegd.")
        target_id = str(payload.get("target_baseline_id") or "").strip()
        target = self._baseline(target_id) if target_id else None
        if target is None or target["status"] != "accepted" or target_id == baseline_id:
            raise ValueError("Kies een gevolgde ontwikkeling om mee samen te voegen.")
        target_title = (target.get("content") or {}).get("title") or target_id
        placements = self.store.current_placements()
        items = [{"signal_card_id": c, "status": "voorstel", "baseline_id": target_id, "role": p.get("role") or "supporting",
                  "rationale": p.get("rationale"), "passage": p.get("passage"), "confidence": p.get("confidence"),
                  "origin": "mens", "reason": f"Samengevoegd uit voorstel: {(baseline.get('content') or {}).get('title') or baseline_id}"}
                 for c, p in placements.items() if p.get("baseline_id") == baseline_id and p["status"] in {"voorstel", "akkoord"}]
        moved = len(self.store.save_placements(items))
        reason = str(payload.get("reason") or "").strip()
        saved = self.store.decide_baseline(baseline_id, {"status": "rejected", "content": {"samengevoegd_met": target_id},
                                                         "reason": (f"Samengevoegd met {target_title}." + (f" {reason}" if reason else ""))[:800]})
        return {"status": "stored", "baseline": saved, "target_baseline_id": target_id, "moved_signals": moved, "model_calls": 0}

    def edit(self, baseline_id: str, payload: Any) -> dict[str, Any]:
        """Pas titel, veranderingszin, definitie (object, ankers, grenzen), kern, een opgave, knelpunt, beschrijving of score per bak
        aan. De vorige versie blijft bewaard.

        - `kern`: deelopgave en pad uit de transitiekaart; de mens bevestigt (herkomst mens). De deelopgave wordt
          de hoofdopgave.
        - `opgave`: het oordeel over één deelopgave: geraakt of niet, en de richting (zie `oordeel_opgave`).
        - `knelpunt`: id uit de knelpuntenkaart of een eigen naam; `null` haalt het weg. Alleen de specialist zet dit.
        - `innovatie`: lijst id's uit de lijst van het domein, de hoofdinnovatie eerst, bijvoorbeeld ["TF-07"]; `null` of []
          haalt haar weg. De mens bevestigt; de plaatsing kiest daarna op de hoofdinnovatie (innovatie.py).
        - `beschrijving`: tekst (één zin per regel) of {"zinnen": [...]}; herkomst mens. `null` haalt haar weg.
        - `bakscore`: {"ecologisch": 2, "sociaal": 1, "economisch": 0}; herkomst mens. `null` haalt haar weg.
        """
        allowed = {"title", "change_sentence", "reason", "kern", "opgave", "knelpunt", "innovatie", "beschrijving", "bakscore",
                   *DEFINITION_EDIT_KEYS}
        if not isinstance(payload, dict) or set(payload) - allowed:
            raise ValueError("Stuur titel, veranderingszin, de definitie (object, verandering, ankers, grenzen), de kern, een opgave, "
                             "het knelpunt, de innovatie, de beschrijving of de score per bak. De fase bevestigt u per opgave.")
        if "kern" in payload and "opgave" in payload:
            raise ValueError("Stuur de kern of een opgave, niet allebei.")
        baseline = self._baseline(baseline_id)
        content: dict[str, Any] = {k: str(payload[k]).strip()[:600] for k in ("title", "change_sentence") if str(payload.get(k) or "").strip()}
        old = baseline.get("content") or {}
        definition = edited_definition(definition_of(baseline), payload, default_change=str(old.get("change_sentence") or ""))
        if definition is not None:
            content["definitie"] = definition
        if "kern" in payload:
            content["kern"] = normalise_kern(payload["kern"], origin="mens")
            content.update(oordeel_opgave(baseline, {"deelopgave": content["kern"]["deelopgave"], "geraakt": True}, hoofd=True,
                                          onderdeel=content["kern"]["onderdeel"]))
        if "opgave" in payload:
            content.update(oordeel_opgave(baseline, payload["opgave"]))
        if "knelpunt" in payload:
            content["knelpunt"] = normalise_knelpunt(payload["knelpunt"])
        if "innovatie" in payload:
            content["innovatie"] = innovatie.normaliseer(payload["innovatie"])
        if "beschrijving" in payload:
            bekend = {c for c, p in self.store.current_placements().items() if p.get("baseline_id") == baseline_id and p["status"] == "akkoord"}
            content["beschrijving"] = menselijke_beschrijving(payload["beschrijving"], bekend)
        if "bakscore" in payload:
            content["bakscore"] = menselijke_bakscore(payload["bakscore"])
        if not content:
            raise ValueError("Titel of veranderingszin mag niet leeg zijn.")
        old_definition = old.get("definitie") or {}
        same_definition = definition is None or zelfde_definitie(old_definition, definition)
        # Een AI-definitie ongewijzigd opslaan is een menselijke bevestiging: een nieuwe versie met herkomst mens.
        confirmed = definition is not None and same_definition and not door_mens(old_definition)
        if all(old.get(k) == v for k, v in content.items() if k != "definitie") and same_definition and not confirmed:
            return {"status": "unchanged", "baseline": baseline, "model_calls": 0}
        default = ("Kern bevestigd: deelopgave, onderdeel en pad." if "kern" in content else
                   opgave_reden(payload["opgave"]) if "opgave" in payload else
                   ("Beschrijving aangepast door medewerker." if content.get("beschrijving") else "Beschrijving weggehaald.") if "beschrijving" in content else
                   ("Score per bak bevestigd door medewerker." if content.get("bakscore") else "Score per bak weggehaald.") if "bakscore" in content else
                   _innovatie_reden(content["innovatie"])
                   if "innovatie" in content else
                   ("Knelpunt gekoppeld door specialist." if content.get("knelpunt") else "Knelpunt weggehaald.") if "knelpunt" in content else
                   "Definitie bevestigd door medewerker." if confirmed else "Definitie aangepast." if definition else "Tekst aangepast.")
        saved = self.store.decide_baseline(baseline_id, {"status": baseline["status"], "content": content,
                                                         "reason": str(payload.get("reason") or default)[:800]})
        return {"status": "stored", "baseline": saved, "model_calls": 0}

    def retire(self, baseline_id: str, payload: Any) -> dict[str, Any]:
        """Stop met volgen (of wijs een voorstel af). De signalen gaan terug naar Past nergens en worden opnieuw getoetst."""
        payload = payload if isinstance(payload, dict) else {}
        baseline = self._baseline(baseline_id)
        status = STOPPEN.get(baseline["status"])
        if status is None:
            raise ValueError("Deze ontwikkeling is al ingetrokken of afgewezen.")
        reason = str(payload.get("reason") or ("Niet meer gevolgd." if status is OntwikkelingStatus.INGETROKKEN else "Voorstel afgewezen."))[:800]
        saved = self.store.decide_baseline(baseline_id, {"status": status, "reason": reason})
        returned = self._move_signals(baseline_id, "bak", f"Ontwikkeling {'ingetrokken' if status is OntwikkelingStatus.INGETROKKEN else 'afgewezen'}: {reason}")
        return {"status": "stored", "baseline": saved, "returned_to_bin": returned, "model_calls": 0}

    def retire_demo(self) -> dict[str, Any]:
        """Trek alle demo-ontwikkelingen in: die zijn op trefwoord gevormd, niet uit signalen."""
        demo = [b for b in self.store.list_baselines() if b["status"] == "accepted" and (b.get("content") or {}).get("demo")]
        returned = sum(self.retire(b["baseline_id"], {"reason": "Demo-ontwikkeling vervangen door een baseline uit signalen."})["returned_to_bin"] for b in demo)
        return {"status": "stored", "retired": len(demo), "returned_to_bin": returned, "model_calls": 0}
