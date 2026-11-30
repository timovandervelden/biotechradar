"""Vaste schrijfregels voor alle tekst die een model voor de lezer schrijft.

De transportlaag zet dit blok in iedere systeemprompt. De versie gaat mee in de
bevroren invoer van elke stap, zodat een wijziging een nieuwe run vraagt en een
oud resultaat herkenbaar blijft.
"""

from __future__ import annotations

WRITING_RULES_VERSION = "schrijfregels-v1"

WRITING_RULES = (
    "Schrijfregels voor alle tekst die je zelf schrijft:\n"
    "- De lezer is een opgavespecialist of manager bij RVO. Die heeft geen diepe biotechkennis.\n"
    "- Schrijf in gewoon Nederlands. Gebruik korte zinnen: hoogstens 20 woorden, één boodschap per zin.\n"
    "- Gebruik de actieve vorm. Noem wie iets doet.\n"
    "- Begin met de kern. Houd een antwoord kort: meestal 2 tot 4 zinnen. Herhaal niets en gebruik geen opvulzinnen.\n"
    "- Vermijd vakjargon en afkortingen. Is een vakterm nodig? Leg hem bij eerste gebruik in een paar woorden uit.\n"
    "- Gebruik geen technische veldnamen of interne ID's (zoals versie- of passage-ID's) in je tekst. "
    "Codes uit kaarten, zoals BIO-M01 of INST-WBSO, mag je wel noemen.\n"
    "- Ontbreekt informatie in de invoer? Volg het schema: gebruik UNKNOWN, een lege lijst of de gevraagde status. "
    "Schrijf in vrije tekst: \"De bron geeft hierover geen informatie.\" Vul niets aan uit eigen kennis.\n"
    "- Schrijf \"mogelijk\" bij een hypothese. Een aankondiging is geen realisatie.\n"
    "- Broncitaten en bronpassages blijven letterlijk. Deze regels gelden niet voor citaten."
)
