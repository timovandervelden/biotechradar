# 12. Begrippen

De woordenlijst staat in [`CONTEXT.md`](../../CONTEXT.md) in de root.

De belangrijkste zes:

| Begrip | Betekenis | In de code |
| --- | --- | --- |
| Signaal | Eén artikel, als signaalkaart met feiten en passages | `signal_card_*` |
| Ontwikkeling | Een groeiende hypothese over een verandering, gedragen door meer signalen. Voor de lezer ook "trend" | `baseline_*`, `ontwikkelingen/` |
| Onder de radar | De wachtrij van signalen die nog bij geen ontwikkeling passen | `BAK`, `WEES`, `groepen.py`, `vensters.py` |
| Kaart | Een YAML- of JSON-bestand met inhoud: vragen, drempels, teksten | `kaarten/` |
| Triage | De toets of een signaal een opgave raakt | `signal_triage.py`, `triage_regel.py` |
| Jev | Het beslismodel van TypeSafe; geeft per gesloten vraag een kans | `jev_client.py` |
