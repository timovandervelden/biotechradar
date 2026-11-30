"""Het feitenblad van een signaalkaart: iedere vraag één regel.

De extractie (gebeurtenissen, partijen, technologie, fase, omvang, uitspraken) en de inhoud (`signaal_inhoud`) zeggen
deels hetzelfde. Deze module maakt daar één blad van, met de regels, koppen en volgorde uit de kaart `inhoud`
(sectie `feitenblad`). Waar beide iets zeggen, staat de inhoud bovenaan en vult de extractie aan met namen, land, TRL en
status. Zonder inhoud (oudere kaarten) blijft alleen de extractie over.

Iedere regel heeft items met een tekst en het bewijs (passage p1 of alinea a1). De opgeslagen kaart verandert niet;
`inhoud_op_kaart.met_inhoud` zet het blad op de kaart, zodat ieder scherm en iedere lezer hetzelfde blad krijgt.
"""

from __future__ import annotations

from typing import Any, Callable

import yaml

from .kaartenset import pad

BLAD = yaml.safe_load(pad("inhoud").read_text(encoding="utf-8"))["feitenblad"]
KOP, LABELS = BLAD["koppen"], BLAD["labels"]
Item = dict[str, Any]


def _tekst(field: Any) -> str | None:
    """De waarde van een veld als tekst; leeg of onbekend wordt None."""
    if isinstance(field, dict):
        value = field.get("value")
        if value is None and field.get("availability") == "not_applicable":
            value = "Niet van toepassing"
    else:
        value = field
    if value is None or isinstance(value, (dict, list)) or str(value).strip() in {"", "UNKNOWN", "unknown"}:
        return None
    return str(value).strip()


def _refs(*fields: Any) -> list[str]:
    return list(dict.fromkeys(str(ref) for field in fields if isinstance(field, dict) for ref in field.get("evidence_refs") or []))


def _label(soort: str, field: Any) -> str | None:
    text = _tekst(field)
    return LABELS[soort].get(text, text.replace("_", " ")) if text else None


def _kort(text: str, lengte: int) -> str:
    return f"{text[:lengte].strip()}…" if len(text) > lengte else text


def _uniek(items: list[Any], naam: Callable[[Any], str | None]) -> list[tuple[str, Any]]:
    gezien: dict[str, tuple[str, Any]] = {}
    for item in items:
        if (tekst := naam(item)) and tekst.lower() not in gezien:
            gezien[tekst.lower()] = (tekst, item)
    return list(gezien.values())


def _namen(namen: list[str], maximum: int = 4) -> str:
    return f"{', '.join(namen[:maximum])} en {len(namen) - maximum} andere" if len(namen) > maximum else ", ".join(namen)


def _item(tekst: str | None, bewijs: list[str] | None = None, **extra: Any) -> Item | None:
    return {"tekst": tekst, "bewijs": list(bewijs or []), **{k: v for k, v in extra.items() if v}} if tekst else None


def _inhoud_items(waarde: Any, **extra: Any) -> list[Item]:
    """Items uit een inhoudsveld (tekst, keuze of lijst), ieder met het bewijs uit de alinea's."""
    lijst = waarde if isinstance(waarde, list) else [waarde] if isinstance(waarde, dict) else []
    return [i for i in (_item(item.get("tekst") or (item.get("keuze") or "").replace("_", " "), item.get("bewijs"), **extra)
                        for item in lijst if isinstance(item, dict)) if i]


def _claims(card: dict[str, Any], *soorten: str) -> list[tuple[str, Any]]:
    claims = [c for c in card.get("claims") or [] if isinstance(c, dict) and c.get("claim_type") in soorten]
    return _uniek(claims, lambda c: _tekst(c.get("text") or c.get("value")))


def _nederland(actor: dict[str, Any]) -> str | None:
    waarde = actor.get("dutch_involvement")
    waarde = waarde.get("value") if isinstance(waarde, dict) else waarde
    if waarde is True or str(waarde).lower() in {"ja", "yes", "true"}:
        return KOP["nederland"]
    return None if waarde in (None, False) or str(waarde).lower() in {"nee", "no", "false", "unknown"} else str(waarde)


def _rol(actor: dict[str, Any]) -> str | None:
    return _label("rol", actor.get("role")) if _tekst(actor.get("role")) not in {None, "unknown"} else None


def _wat(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    def regel(event: dict) -> Item | None:
        status = _tekst(event.get("statement_status"))
        return _item(_tekst(event.get("change")) or "beschrijving onbekend", _refs(event.get("change")),
                     tag=_label("gebeurtenis", event.get("event_type")) if _tekst(event.get("event_type")) != "other" else None,
                     sub=_label("status", status) if status not in {None, "realized", "reported"} else None)
    return [i for i in map(regel, events) if i]


def _technologieen(events: list[dict]) -> list[tuple[str, Any]]:
    return _uniek([t for e in events for t in e.get("technologies") or [] if isinstance(t, dict)],
                  lambda t: _tekst(t.get("term") or t.get("name") or t.get("original_term")))


def _innovatie(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    techs = _technologieen(events)
    producten = _uniek([p for e in events for p in e.get("products") or [] if isinstance(p, dict)], lambda p: _tekst(p.get("name")))
    toepassingen = [naam for naam, _ in _uniek([a for e in events for a in e.get("applications") or [] if isinstance(a, dict)],
                                                lambda a: _tekst(a.get("use")))]
    items = _inhoud_items(inhoud.get("innovatie"))
    items += [_item(naam, _refs(t.get("term"), t.get("name"), t.get("explanation"), t), nadruk=True,
                    sub=_kort(_tekst(t.get("explanation")) or "", 160)) for naam, t in techs[:2]]
    items.append(_item(_namen([naam for naam, _ in techs[2:]], 3), kop=KOP["ook"]))
    items.append(_item(_namen([naam for naam, _ in producten]), _refs(*(p.get("name") for _, p in producten)),
                       kop=KOP["product" if len(producten) == 1 else "producten"]))
    items.append(_item(_namen(toepassingen), kop=KOP["toepassing"]))
    return [i for i in items if i]


def _probleem(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    return _inhoud_items(inhoud.get("probleem_en_waarde"))


def _partijen(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    orgs = _uniek([o for e in events for o in e.get("organizations") or [] if isinstance(o, dict)],
                  lambda o: _tekst(o.get("name") or o.get("original_name")))
    hoofd = (next((o for o in orgs if _nederland(o[1])), None)
             or next((o for o in orgs if _tekst(o[1].get("role")) in {"recipient", "owner", "producer"}), None)
             or (orgs[0] if orgs else None))

    def bewijs(actor: dict) -> list[str]:
        return [*_refs(actor, actor.get("name"), actor.get("original_name"), actor.get("dutch_involvement")), *map(str, actor.get("role_evidence_refs") or [])]

    def met_rol(naam: str, actor: dict) -> str:
        return f"{naam} ({rol})" if (rol := _rol(actor)) else naam
    partijen = [p for p in inhoud.get("partij_soort") or [] if isinstance(p, dict) and p.get("tekst")]
    if partijen:
        # De inhoud beschrijft de partijen; de extractie geeft land en Nederlandse betrokkenheid bij dezelfde naam.
        items, gekoppeld = [], set()
        for partij in partijen:
            # De partij is de naam die het eerst in de tekst staat: "Food Pioneers: incubator van Flevo Campus" is Food Pioneers.
            genoemd = [(partij["tekst"].lower().find(o[0].lower()), -len(o[0]), i) for i, o in enumerate(orgs) if o[0].lower() in partij["tekst"].lower()]
            org = orgs[min(genoemd)[2]] if genoemd else None
            if org:
                gekoppeld.add(org[0])
            actor = org[1] if org else {}
            items.append(_item(partij["tekst"], partij.get("bewijs"), nadruk=org is not None and org == hoofd,
                               sub=_tekst(actor.get("actor_jurisdiction")), badge=_nederland(actor)))
        items.append(_item(_namen([met_rol(naam, o) for naam, o in orgs if naam not in gekoppeld]), kop=KOP["ook"]))
    else:
        items = []
        if hoofd:
            naam, actor = hoofd
            items.append(_item(naam, bewijs(actor), nadruk=True, badge=_nederland(actor),
                               sub=" · ".join(filter(None, [_rol(actor), _tekst(actor.get("actor_jurisdiction"))]))))
        items.append(_item(_namen([met_rol(naam, o) for naam, o in orgs if not hoofd or naam != hoofd[0]]), kop=KOP["met"]))
    items += _inhoud_items(inhoud.get("samenwerking"), kop=KOP["samenwerking"])
    return [i for i in items if i]


def _fase(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    def feiten(veld: str) -> str:
        return _namen([naam for naam, _ in _uniek([e.get(veld) for e in events], _tekst)], 2)
    groepen = list(dict.fromkeys(LABELS["groep_van_gebeurtenis"][soort] for e in events
                                 if (soort := _tekst(e.get("event_type"))) in LABELS["groep_van_gebeurtenis"]))
    techs = [t for _, t in _technologieen(events)]
    trls = [naam.removeprefix("TRL").strip() for naam, _ in _uniek([t.get("trl") for t in techs], _tekst)]
    bewijs = _refs(*(t.get("trl") for t in techs), *(e.get(v) for e in events for v in ("technical_stage", "production_status", "market_status", "authorization_status")))
    items = [{"stijl": "chips", "chips": [{"id": g, "tekst": LABELS["groep"][g]} for g in groepen]} if groepen else None]
    items += _inhoud_items(inhoud.get("innovatiefase"), kop=KOP["innovatiefase"])
    items += [_item(", ".join(trls), bewijs, kop=KOP["trl"]),
              _item(feiten("technical_stage"), [] if trls else bewijs, kop=KOP["technische_fase"]),
              _item(feiten("production_status"), kop=KOP["productie"]),
              _item(feiten("market_status"), kop=KOP["markt"]),
              _item(feiten("authorization_status"), kop=KOP["toelating"])]
    return [i for i in items if i]


def _omvang(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    items = []
    for m in (m for e in events for m in e.get("magnitudes") or [] if isinstance(m, dict)):
        bedrag = " ".join(filter(None, (_tekst(m.get(k)) for k in ("currency", "value", "unit"))))
        noot = " · ".join(filter(None, [_tekst(m.get("kind")), _label("omvang", m.get("nature")), _tekst(m.get("period"))]))
        items.append(_item(bedrag, _refs(m), nadruk=True, sub=noot))
    return [item for _, item in _uniek([i for i in items if i], lambda i: f"{i['tekst']} {i.get('sub', '')}")][:3]


def _nodig(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    oorzaken = [m for e in events for m in e.get("mechanism") or [] if isinstance(m, dict) and _tekst(m.get("kind")) not in {None, "unknown", "not_applicable"}]
    barrieres = _claims(card, "barrier")
    items = _inhoud_items(inhoud.get("zoekt_of_nodig"))
    items += [_item(_kort(naam, 220), _refs(c)) for naam, c in barrieres[:2]]
    if not barrieres and oorzaken:
        items.append(_item(_kort(next((t for m in oorzaken if (t := _tekst(m.get("cause")))), ""), 220), _refs(*oorzaken)))
    items.append(_item(", ".join(naam for naam, _ in _uniek(oorzaken, lambda m: _label("oorzaak", m.get("kind")))), kop=KOP["oorzaak"]))
    items += [_item(_kort(naam, 180), _refs(c), kop=KOP["voorwaarde"]) for naam, c in _claims(card, "condition")[:1]]
    return [i for i in items if i]


def _instrument(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    # Met inhoud leidt de lijst met namen uit de instrumentindex; zonder inhoud de uitspraak uit de extractie.
    genoemd = [{**i, "tekst": i["keuze"]} if i.get("keuze") and i["keuze"] != "anders" else i
               for i in inhoud.get("genoemde_instrumenten") or [] if isinstance(i, dict)]
    items = _inhoud_items(genoemd) if inhoud else [_item(_kort(naam, 200), _refs(c)) for naam, c in _claims(card, "named_instrument")[:3]]
    items += [_item(_kort(_tekst(e.get("change")) or "", 200), _refs(e.get("change"))) for e in events if _tekst(e.get("event_type")) == "regulatory"][:2]
    return [i for i in items if i]


def _vooruitzicht(card: dict[str, Any], events: list[dict], inhoud: dict) -> list[Item]:
    # Tegengeluid blijft altijd zichtbaar: tegenbewijs gaat niet verloren.
    items = _inhoud_items(inhoud.get("volgende_stap")) if inhoud else [
        _item(_kort(naam, 200), _refs(c)) for naam, c in _claims(card, "expectation")[:2]]
    items += [_item(_kort(naam, 200), _refs(c), kop=KOP["tegengeluid"], stijl="tegen")
              for naam, c in _claims(card, "counterargument", "counterevidence")[:2]]
    return [i for i in items if i]


REGELS: dict[str, Callable[[dict[str, Any], list[dict], dict], list[Item]]] = {
    "wat": _wat, "innovatie": _innovatie, "probleem": _probleem, "partijen": _partijen, "fase": _fase,
    "omvang": _omvang, "nodig": _nodig, "instrument": _instrument, "vooruitzicht": _vooruitzicht,
}
if set(REGELS) != {regel["id"] for regel in BLAD["regels"]}:
    raise ValueError("De kaart inhoud (feitenblad) en feitenblad.py noemen niet dezelfde regels.")


def feitenblad(card: dict[str, Any]) -> dict[str, Any]:
    """De regels van het feitenblad, in de volgorde van de kaart. Een lege regel komt bij 'niet genoemd'."""
    events = [e for e in card.get("event_mentions") or [] if isinstance(e, dict)]
    inhoud = card.get("inhoud") if isinstance(card.get("inhoud"), dict) else {}
    regels, leeg = [], []
    for regel in BLAD["regels"]:
        if regel["bron"] == "inhoud" and not inhoud:
            continue
        items = REGELS[regel["id"]](card, events, inhoud)
        if items:
            regels.append({"id": regel["id"], "label": regel["label"], "items": items, **({"max_zichtbaar": regel["max_zichtbaar"]} if regel.get("max_zichtbaar") else {})})
        elif regel.get("leeg_tonen", True):
            leeg.append({"label": regel["label"]})
    return {"regels": regels, "niet_genoemd": {"tekst": BLAD["niet_genoemd"], "regels": leeg}}
