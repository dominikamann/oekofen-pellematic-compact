"""What a boiler message means and what the owner can check.

The boiler reports a message as text plus a number, e.g. "PE 1 Pellets Warnung
[5054]". The text depends on the language set on the Touch, the number does
not. This module maps the number to a short explanation in English, German and
French.

Source: Ökofen's own fault list for the Pelletronic Touch (document PE781,
"Störungsmeldungen", edition valid from 10/2026, published in German, English
and French) and the installer manual of the Touch (E1650, FA_V4.02b). Only what
the list tells the *operator* to check is repeated here; where the list names
nothing an owner can do, the text says what kind of part is affected.

Number blocks of the list:
  1001-1020  sensor at the heating circuit controller, open circuit
  2001-2020  the same sensors, short circuit
  3001-3020  the same inputs, input on the controller defective
  4005-4025  bus and radio
  5000-5073  boiler controller
The heat pump (GreenFOX) has a list of its own (44, 1000-1097, 1708, 1709)
whose numbers 1001-1020 collide with the sensor block. A sensor message carries
the abbreviation for an open circuit (FB in German, BS in English, OUV in
French) and is explained as such. Every other message with a number from
1001 to 1020 stays unexplained: the text follows the language of the Touch, no
real message of that block has been seen yet, and a sensor fault explained as a
heat pump fault would mislead. Heat pump numbers outside that block are only
used on installations that have a heat pump.

Messages of a Stirling engine (seen: 6424 "ST Rücklauf zu warm", 6425 "ST
Rücklauf zu kalt" on a Pellematic Condens_e) are not in that list and stay
unexplained; their own text is all there is.

Plain Python, no Home Assistant imports.
"""

from __future__ import annotations

import re
from typing import Optional

# Abbreviation for "open circuit" in a sensor message.
_OPEN_CIRCUIT_RE = re.compile(r"\b(FB|BS|OUV)\b")

SENSOR = "sensor"
CONTROLLER_INPUT = "controller_input"
BUS = "bus"
RADIO = "radio"
EXTERNAL_FAULT = "external_fault"
PRESSURE_SENSOR = "pressure_sensor"
ANALOG_INPUT = "analog_input"
MOTOR = "motor"
ROOM_DISCHARGE = "room_discharge"
BALL_VALVE = "ball_valve"
NO_PELLETS_AT_BURNER = "no_pellets_at_burner"
EMERGENCY_STOP = "emergency_stop"
SAFETY_LIMITER = "safety_limiter"
IGNITION = "ignition"
FLAME = "flame"
FIRE_DAMPER = "fire_damper"
NEGATIVE_PRESSURE = "negative_pressure"
SUCTION = "suction"
ASH = "ash"
EXTERNAL_DEVICE = "external_device"
BURNER_PLATE = "burner_plate"
HOPPER_LID = "hopper_lid"
PELLETS_LOW = "pellets_low"
OUTPUT = "output"
WATER_PRESSURE = "water_pressure"
ASH_CHANNEL_HOT = "ash_channel_hot"
CLEANING_JAMMED = "cleaning_jammed"
NO_FLUSHING = "no_flushing"
HP_HIGH_PRESSURE = "hp_high_pressure"
HP_LOW_PRESSURE = "hp_low_pressure"
HP_WATER_FLOW = "hp_water_flow"
HP_RETURN_COLD = "hp_return_cold"
HP_BLOCKED = "hp_blocked"
HP_DEFROST = "hp_defrost"
HP_NO_HEAT = "hp_no_heat"
HP_HEAT_METER = "hp_heat_meter"
HP_OTHER = "hp_other"


def _codes(topic: str, *numbers) -> dict[int, str]:
    """{code: topic} for single numbers and (first, last) ranges."""
    found: dict[int, str] = {}
    for number in numbers:
        first, last = number if isinstance(number, tuple) else (number, number)
        for code in range(first, last + 1):
            found[code] = topic
    return found


# Boiler and controller. The drives 5018-5030 leave out 5026 (room discharge).
# Left out on purpose, the list gives too little to explain them: 4024, 5048.
CODE_TOPICS: dict[int, str] = {
    **_codes(SENSOR, (2001, 2020), (5000, 5011)),
    **_codes(CONTROLLER_INPUT, (3001, 3020)),
    **_codes(BUS, (4005, 4007), 4015, 4016),
    **_codes(RADIO, 4021, 4023, 4025),
    **_codes(EXTERNAL_FAULT, 4022),
    **_codes(PRESSURE_SENSOR, 5012, 5013),
    **_codes(ANALOG_INPUT, 5014, 5016),
    **_codes(MOTOR, (5018, 5025), (5027, 5030)),
    **_codes(ROOM_DISCHARGE, 5026),
    **_codes(BALL_VALVE, 5031),
    **_codes(NO_PELLETS_AT_BURNER, 5045),
    **_codes(EMERGENCY_STOP, 5032),
    **_codes(SAFETY_LIMITER, 5033),
    **_codes(IGNITION, 5034, 5035),
    **_codes(FLAME, 5036, 5037),
    **_codes(FIRE_DAMPER, (5038, 5040)),
    **_codes(NEGATIVE_PRESSURE, 5041, 5042),
    **_codes(SUCTION, 5043),
    **_codes(ASH, 5044, 5047, 5050, 5053),
    **_codes(EXTERNAL_DEVICE, 5046),
    **_codes(BURNER_PLATE, 5051),
    **_codes(HOPPER_LID, 5052),
    **_codes(PELLETS_LOW, 5054),
    **_codes(OUTPUT, (5055, 5069)),
    **_codes(WATER_PRESSURE, 5070),
    **_codes(ASH_CHANNEL_HOT, 5071),
    **_codes(CLEANING_JAMMED, 5072),
    **_codes(NO_FLUSHING, 5073),
}

# Heat pump, without 1001-1020 (see above).
HEAT_PUMP_CODE_TOPICS: dict[int, str] = {
    **_codes(HP_OTHER, 44, 1000, 1025, 1029, 1032, (1048, 1050), 1097, 1708, 1709),
    **_codes(HP_HIGH_PRESSURE, 1044),
    **_codes(HP_LOW_PRESSURE, 1043),
    **_codes(HP_WATER_FLOW, 1037),
    **_codes(HP_RETURN_COLD, 1023),
    **_codes(HP_BLOCKED, 1028),
    **_codes(HP_DEFROST, 1030, 1031),
    **_codes(HP_NO_HEAT, 1047),
    **_codes(HP_HEAT_METER, 1052),
}

ADVICE: dict[str, dict[str, str]] = {
    "en": {
        SENSOR: "A temperature sensor reports an open or a short circuit; the message names it. "
        "Check its plug and cable, otherwise the sensor is defective.",
        CONTROLLER_INPUT: "The sensor input on the controller itself is defective. "
        "That is a job for the service technician.",
        BUS: "The devices no longer talk to each other: wiring, power supply or "
        "different software versions. If it stays, call the service technician.",
        RADIO: "The radio remote control is not received: battery empty, out of range, "
        "or the receiver is not connected.",
        EXTERNAL_FAULT: "An external device connected to the controller reports a fault.",
        PRESSURE_SENSOR: "The sensor for the negative pressure in the boiler gives no valid signal. "
        "That is a job for the service technician.",
        ANALOG_INPUT: "An analog input gets a wrong signal, for example a weighing "
        "system that is switched on but not connected.",
        MOTOR: "A drive or electrical part of the boiler (motor, pump, fan, igniter, valve) is "
        "defective or draws too much current; the message names it. That is a job for "
        "the service technician.",
        ROOM_DISCHARGE: "The motor that takes the pellets out of the store stopped: "
        "overheated (let it cool down), jammed by pellets or dust, or no pellets arrive.",
        BALL_VALVE: "The ball valve that lets the pellets into the burner did not reach its end "
        "position. That is a job for the service technician.",
        NO_PELLETS_AT_BURNER: "No pellets arrive at the burner. Check whether there are "
        "pellets in the store; otherwise pellets or dust block the hopper on the boiler.",
        EMERGENCY_STOP: "The emergency stop switch is pressed, usually at the door of "
        "the boiler room.",
        SAFETY_LIMITER: "The safety temperature limiter tripped. Ökofen: reset it only "
        "after talking to the service technician. A defective output raises this message too.",
        IGNITION: "The pellets did not catch fire in three attempts. Check whether there "
        "are pellets in the store, and clean the ignition tube and the burner plate. "
        "After cleaning, the flame sensor must sit in its place again.",
        FLAME: "The combustion chamber fell below 120 °C while burning and did not "
        "recover. Check whether there are pellets in the store; otherwise pellets bridge "
        "in the hopper on the boiler.",
        FIRE_DAMPER: "The fire damper between store and burner did not reach its end "
        "position. That is a job for the service technician.",
        NEGATIVE_PRESSURE: "The boiler did not reach its negative pressure in three "
        "attempts. Is the boiler door fully closed? Is the boiler due for cleaning? "
        "Does the boiler room get enough fresh air?",
        SUCTION: "The hopper on the boiler was not full after three suction runs of "
        "14 minutes. Check whether there are pellets in the store; otherwise the "
        "discharge is blocked, pellets bridge, or a suction hose is loose or damaged.",
        ASH: "The ash box is full or nearly full. Empty it, check that the ash outlet "
        "on the boiler is free, and close and latch the box properly.",
        EXTERNAL_DEVICE: "A connected device reports a fault, on condensing boilers "
        "usually the condensate pump. Check and clean it.",
        BURNER_PLATE: "The burner plate does not move as expected. Check, clean and "
        "adjust it.",
        HOPPER_LID: "The lid of the pellet hopper is open.",
        PELLETS_LOW: "The pellet store fell below the level you set as a warning. "
        "Time to order pellets.",
        OUTPUT: "An electrical output of the boiler controller is defective. One "
        "defective output raises several of these messages at once. That is a job for "
        "the service technician.",
        WATER_PRESSURE: "The water pressure of the heating system fell below 1 bar. "
        "Check the pressure, top up and look for leaks.",
        ASH_CHANNEL_HOT: "The ash auger repeatedly got hotter than 80 °C; after the third time the "
        "boiler switches off. Ökofen names a combustion that is not right as the cause; "
        "the burner plate has to be cleaned.",
        CLEANING_JAMMED: "The cleaning of the heat exchanger is jammed. The boiler keeps running. "
        "Have it checked.",
        NO_FLUSHING: "The flushing of the condensing heat exchanger gets no water. The "
        "boiler keeps running. Check the water supply and the pipe.",
        HP_HIGH_PRESSURE: "The pressure in the refrigerant circuit of the heat pump got too high. "
        "Ökofen: call the service technician if it occurs often.",
        HP_LOW_PRESSURE: "The pressure in the refrigerant circuit of the heat pump got too low. "
        "Ökofen: call the service technician if it occurs often.",
        HP_WATER_FLOW: "Too little water flows through the heat pump. Vent the system; the pump "
        "and the diverter valve have to be checked.",
        HP_RETURN_COLD: "The return is colder than the heat pump needs (20 °C). The "
        "system has to be warmed up first, for example by the electric heater.",
        HP_BLOCKED: "The heat pump is blocked from outside, for example by the grid "
        "operator. It continues by itself.",
        HP_DEFROST: "Defrosting the heat pump took longer than allowed. If this happens several "
        "times the heat pump stops and has to be checked.",
        HP_NO_HEAT: "The compressor runs but flow and return stay almost equal: the heat pump "
        "delivers no heat. Ökofen: call the service technician if it occurs often.",
        HP_HEAT_METER: "The heat meter of the heat pump failed. Heating continues, "
        "only the metering stops.",
        HP_OTHER: "Fault in the heat pump. Ökofen: call the service technician if it "
        "occurs often.",
    },
    "de": {
        SENSOR: "Ein Temperaturfühler meldet Bruch oder Kurzschluss; die Meldung nennt "
        "ihn. Stecker und Kabel prüfen, sonst ist der Fühler defekt.",
        CONTROLLER_INPUT: "Der Fühlereingang am Regler selbst ist defekt. Das ist ein "
        "Fall für den Kundendienst.",
        BUS: "Die Geräte erreichen sich nicht mehr: Verkabelung, Stromversorgung oder "
        "unterschiedliche Softwarestände. Bleibt es dabei, Kundendienst rufen.",
        RADIO: "Die Funk-Fernbedienung wird nicht empfangen: Batterie leer, außer "
        "Reichweite oder Empfänger nicht angeschlossen.",
        EXTERNAL_FAULT: "Ein am Regler angeschlossenes Fremdgerät meldet einen Fehler.",
        PRESSURE_SENSOR: "Der Fühler für den Unterdruck im Kessel liefert kein gültiges "
        "Signal. Das ist ein Fall für den Kundendienst.",
        ANALOG_INPUT: "Ein Analogeingang bekommt ein falsches Signal, etwa ein "
        "eingeschaltetes, aber nicht angeschlossenes Wiegesystem.",
        MOTOR: "Ein Antrieb oder elektrisches Teil des Kessels (Motor, Pumpe, Gebläse, Zünder, "
        "Ventil) ist defekt oder zieht zu viel Strom; die Meldung nennt das Teil. Das "
        "ist ein Fall für den Kundendienst.",
        ROOM_DISCHARGE: "Der Motor der Raumaustragung steht: überhitzt (abkühlen "
        "lassen), durch Pellets oder Staub blockiert, oder es kommen keine Pellets an.",
        BALL_VALVE: "Die Kugelschleuse, die die Pellets zum Brenner lässt, hat ihre Endlage nicht "
        "erreicht. Das ist ein Fall für den Kundendienst.",
        NO_PELLETS_AT_BURNER: "Am Brenner kommen keine Pellets an. Prüfen, ob Pellets im "
        "Lager sind; sonst blockieren Pellets oder Staub den Zwischenbehälter.",
        EMERGENCY_STOP: "Der Not-Aus-Schalter ist gedrückt, meist an der Tür zum "
        "Heizraum.",
        SAFETY_LIMITER: "Der Sicherheitstemperaturbegrenzer hat ausgelöst. Ökofen: erst "
        "nach Rücksprache mit dem Kundendienst zurücksetzen. Auch ein defekter Ausgang "
        "löst diese Meldung aus.",
        IGNITION: "Die Pellets haben in drei Versuchen nicht gezündet. Prüfen, ob "
        "Pellets im Lager sind, und Zündrohr und Brennerteller reinigen. Nach dem "
        "Reinigen muss der Flammraumfühler wieder richtig sitzen.",
        FLAME: "Der Feuerraum ist im Betrieb unter 120 °C gefallen und hat sich nicht "
        "erholt. Prüfen, ob Pellets im Lager sind; sonst bilden die Pellets im "
        "Zwischenbehälter eine Brücke.",
        FIRE_DAMPER: "Die Brandschutzklappe zwischen Lager und Brenner hat ihre "
        "Endlage nicht erreicht. Das ist ein Fall für den Kundendienst.",
        NEGATIVE_PRESSURE: "Der Kessel hat seinen Unterdruck in drei Versuchen nicht "
        "erreicht. Ist die Kesseltür ganz zu? Ist der Kessel zu reinigen? Bekommt der "
        "Heizraum genug Frischluft?",
        SUCTION: "Der Zwischenbehälter war nach drei Saugläufen von 14 Minuten nicht "
        "voll. Prüfen, ob Pellets im Lager sind; sonst ist die Austragung blockiert, "
        "die Pellets bilden eine Brücke, oder ein Saugschlauch ist lose oder defekt.",
        ASH: "Die Aschebox ist voll oder fast voll. Leeren, den Ascheauslass am Kessel "
        "auf Verstopfung prüfen und die Box richtig schließen und verriegeln.",
        EXTERNAL_DEVICE: "Ein angeschlossenes Gerät meldet einen Fehler, bei "
        "Brennwertkesseln meist die Kondensatpumpe. Prüfen und reinigen.",
        BURNER_PLATE: "Der Brennerteller bewegt sich nicht wie erwartet. Prüfen, reinigen "
        "und einstellen.",
        HOPPER_LID: "Der Deckel des Pelletbehälters ist offen.",
        PELLETS_LOW: "Das Pelletlager ist unter die eingestellte Warnmenge gefallen. "
        "Zeit, Pellets zu bestellen.",
        OUTPUT: "Ein elektrischer Ausgang des Kesselreglers ist defekt. Ein defekter "
        "Ausgang löst mehrere dieser Meldungen zugleich aus. Das ist ein Fall für den "
        "Kundendienst.",
        WATER_PRESSURE: "Der Wasserdruck der Heizungsanlage ist unter 1 bar gefallen. "
        "Druck prüfen, nachfüllen und nach Undichtigkeiten suchen.",
        ASH_CHANNEL_HOT: "Die Ascheschnecke wurde wiederholt heißer als 80 °C; nach dem dritten Mal "
        "schaltet der Kessel ab. Ökofen nennt als Ursache eine Verbrennung, die nicht "
        "stimmt; der Brennerteller ist zu reinigen.",
        CLEANING_JAMMED: "Die Reinigung des Wärmetauschers klemmt. Der Kessel läuft weiter. Prüfen "
        "lassen.",
        NO_FLUSHING: "Die Spülung des Brennwert-Wärmetauschers bekommt kein Wasser. Der "
        "Kessel läuft weiter. Wasserzufuhr und Leitung prüfen.",
        HP_HIGH_PRESSURE: "Der Druck im Kältekreis der Wärmepumpe wurde zu hoch. "
        "Ökofen: Kundendienst rufen, wenn es häufig auftritt.",
        HP_LOW_PRESSURE: "Der Druck im Kältekreis der Wärmepumpe wurde zu niedrig. "
        "Ökofen: Kundendienst rufen, wenn es häufig auftritt.",
        HP_WATER_FLOW: "Durch die Wärmepumpe fließt zu wenig Wasser. Anlage entlüften; Pumpe und "
        "Umschaltventil sind zu prüfen.",
        HP_RETURN_COLD: "Der Rücklauf ist kälter, als die Wärmepumpe braucht (20 °C). "
        "Die Anlage muss erst aufgewärmt werden, etwa mit dem Heizstab.",
        HP_BLOCKED: "Die Wärmepumpe ist von außen gesperrt, etwa vom Netzbetreiber. Sie "
        "läuft von selbst weiter.",
        HP_DEFROST: "Das Abtauen der Wärmepumpe hat länger gedauert als erlaubt. Passiert das "
        "mehrmals, bleibt die Wärmepumpe stehen und muss geprüft werden.",
        HP_NO_HEAT: "Der Verdichter läuft, aber Vor- und Rücklauf bleiben fast gleich: Die "
        "Wärmepumpe liefert keine Wärme. Ökofen: Kundendienst rufen, wenn es häufig "
        "auftritt.",
        HP_HEAT_METER: "Der Wärmezähler der Wärmepumpe ist ausgefallen. Geheizt wird "
        "weiter, nur die Zählung steht.",
        HP_OTHER: "Störung in der Wärmepumpe. Ökofen: Kundendienst rufen, wenn sie "
        "häufig auftritt.",
    },
    "fr": {
        SENSOR: "Une sonde de température signale une coupure ou un court-circuit ; le "
        "message la nomme. Vérifier la fiche et le câble, sinon la sonde est défectueuse.",
        CONTROLLER_INPUT: "L'entrée de sonde du régulateur lui-même est défectueuse. "
        "C'est l'affaire du technicien.",
        BUS: "Les appareils ne communiquent plus : câblage, alimentation ou versions de "
        "logiciel différentes. Si cela persiste, appeler le technicien.",
        RADIO: "La télécommande radio n'est plus captée : pile usée, hors de portée ou "
        "récepteur non raccordé.",
        EXTERNAL_FAULT: "Un appareil externe raccordé au régulateur signale un défaut.",
        PRESSURE_SENSOR: "Le capteur de dépression de la chaudière ne fournit pas de signal valide. "
        "C'est l'affaire du technicien.",
        ANALOG_INPUT: "Une entrée analogique reçoit un signal erroné, par exemple un "
        "système de pesée activé mais non raccordé.",
        MOTOR: "Un entraînement ou un élément électrique de la chaudière (moteur, pompe, "
        "ventilateur, allumeur, vanne) est défectueux ou consomme trop de courant ; le "
        "message le nomme. C'est l'affaire du technicien.",
        ROOM_DISCHARGE: "Le moteur d'extraction du silo est arrêté : surchauffe (laisser "
        "refroidir), blocage par des granulés ou de la poussière, ou pas de granulés.",
        BALL_VALVE: "L'écluse qui laisse passer les granulés vers le brûleur n'a pas atteint "
        "sa position finale. C'est l'affaire du technicien.",
        NO_PELLETS_AT_BURNER: "Aucun granulé n'arrive au brûleur. Vérifier qu'il y a des "
        "granulés dans le silo ; sinon des granulés ou de la poussière bloquent la "
        "trémie de la chaudière.",
        EMERGENCY_STOP: "L'arrêt d'urgence est enclenché, en général à la porte de la "
        "chaufferie.",
        SAFETY_LIMITER: "Le limiteur de température de sécurité s'est déclenché. "
        "Ökofen : ne le réarmer qu'après avoir consulté le technicien. Une sortie "
        "défectueuse provoque aussi ce message.",
        IGNITION: "Les granulés ne se sont pas allumés en trois essais. Vérifier qu'il "
        "y a des granulés dans le silo et nettoyer le tube d'allumage et l'assiette de "
        "combustion. Après le nettoyage, la sonde de flamme doit être remise en place.",
        FLAME: "Le foyer est descendu sous 120 °C en fonctionnement et ne s'est pas "
        "rétabli. Vérifier qu'il y a des granulés dans le silo ; sinon les granulés "
        "forment une voûte dans la trémie de la chaudière.",
        FIRE_DAMPER: "Le clapet coupe-feu entre le silo et le brûleur n'a pas atteint "
        "sa position finale. C'est l'affaire du technicien.",
        NEGATIVE_PRESSURE: "La chaudière n'a pas atteint sa dépression en trois essais. "
        "La porte est-elle bien fermée ? La chaudière est-elle à nettoyer ? La "
        "chaufferie reçoit-elle assez d'air frais ?",
        SUCTION: "La trémie de la chaudière n'était pas pleine après trois aspirations "
        "de 14 minutes. Vérifier qu'il y a des granulés dans le silo ; sinon "
        "l'extraction est bloquée, les granulés forment une voûte, ou un tuyau "
        "d'aspiration est défait ou abîmé.",
        ASH: "Le cendrier est plein ou presque plein. Le vider, vérifier que la sortie "
        "des cendres de la chaudière est libre, puis bien fermer et verrouiller le cendrier.",
        EXTERNAL_DEVICE: "Un appareil raccordé signale un défaut, sur les chaudières à "
        "condensation en général la pompe à condensats. La vérifier et la nettoyer.",
        BURNER_PLATE: "L'assiette de combustion ne bouge pas comme prévu. La vérifier, "
        "la nettoyer et la régler.",
        HOPPER_LID: "Le couvercle du réservoir de granulés est ouvert.",
        PELLETS_LOW: "Le silo est passé sous le niveau d'alerte réglé. Il est temps de "
        "commander des granulés.",
        OUTPUT: "Une sortie électrique du régulateur de la chaudière est défectueuse. "
        "Une seule sortie défectueuse provoque plusieurs de ces messages à la fois. "
        "C'est l'affaire du technicien.",
        WATER_PRESSURE: "La pression d'eau de l'installation est passée sous 1 bar. "
        "Vérifier la pression, faire l'appoint et chercher une fuite.",
        ASH_CHANNEL_HOT: "La vis à cendres a dépassé plusieurs fois 80 °C ; à la troisième fois la "
        "chaudière s'arrête. Ökofen donne pour cause une mauvaise combustion ; "
        "l'assiette de combustion est à nettoyer.",
        CLEANING_JAMMED: "Le nettoyage de l'échangeur est bloqué. La chaudière continue de "
        "fonctionner. Faire vérifier.",
        NO_FLUSHING: "Le rinçage de l'échangeur à condensation ne reçoit pas d'eau. La "
        "chaudière continue de fonctionner. Vérifier l'arrivée d'eau et la conduite.",
        HP_HIGH_PRESSURE: "La pression du circuit frigorifique de la pompe à chaleur est montée trop haut. "
        "Ökofen : appeler le technicien si cela se produit souvent.",
        HP_LOW_PRESSURE: "La pression du circuit frigorifique de la pompe à chaleur est descendue trop bas. "
        "Ökofen : appeler le technicien si cela se produit souvent.",
        HP_WATER_FLOW: "Trop peu d'eau traverse la pompe à chaleur. Purger l'installation ; la "
        "pompe et la vanne d'inversion sont à vérifier.",
        HP_RETURN_COLD: "Le retour est plus froid que ce qu'il faut à la pompe à "
        "chaleur (20 °C). L'installation doit d'abord être réchauffée, par exemple "
        "par la résistance électrique.",
        HP_BLOCKED: "La pompe à chaleur est bloquée de l'extérieur, par exemple par le "
        "gestionnaire du réseau. Elle reprend seule.",
        HP_DEFROST: "Le dégivrage de la pompe à chaleur a duré plus longtemps qu'autorisé. Si "
        "cela se répète, la pompe à chaleur s'arrête et doit être vérifiée.",
        HP_NO_HEAT: "Le compresseur tourne mais départ et retour restent presque égaux : la pompe à "
        "chaleur ne fournit pas de chaleur. Ökofen : appeler le technicien si cela se "
        "produit souvent.",
        HP_HEAT_METER: "Le compteur de chaleur de la pompe à chaleur est en panne. Le "
        "chauffage continue, seul le comptage s'arrête.",
        HP_OTHER: "Défaut de la pompe à chaleur. Ökofen : appeler le technicien s'il "
        "se produit souvent.",
    },
}


def topic(code: Optional[int], text: str = "", heat_pump: bool = False) -> Optional[str]:
    """Topic of a message number, `None` where it is not known for certain.

    `heat_pump` says whether the installation has one. Without a heat pump the
    numbers of its list are never used, so a number the boiler list does not
    know stays unexplained instead of getting a heat pump text.
    """
    if not isinstance(code, int) or isinstance(code, bool):
        return None
    if 1001 <= code <= 1020:
        return SENSOR if _OPEN_CIRCUIT_RE.search(text or "") else None
    if code in CODE_TOPICS:
        return CODE_TOPICS[code]
    return HEAT_PUMP_CODE_TOPICS.get(code) if heat_pump else None


def explain(code: Optional[int], language: str, text: str = "", heat_pump: bool = False) -> Optional[str]:
    """What the message with this number means and what to check, or `None`."""
    found = topic(code, text, heat_pump)
    if found is None:
        return None
    return ADVICE.get(language, ADVICE["en"])[found]
