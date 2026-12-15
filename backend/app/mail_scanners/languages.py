"""Message language packs, independent of the future UI translation locale.

Add a pack and provider fixtures to support another message language. Unsupported
templates remain for review rather than guessing from a generic thank-you.
"""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata


def normalized(value):
    value = ''.join(' ' if unicodedata.category(char).startswith('P') else char for char in (value or ''))
    value = unicodedata.normalize('NFKC', value).casefold()
    value = ''.join(''.join(part for part in unicodedata.normalize('NFKD', char)
                            if not unicodedata.combining(part))
                    if 'LATIN' in unicodedata.name(char, '') else char for char in value)
    return re.sub(r'[\W_]+', ' ', value.translate(str.maketrans('łøđ', 'lod'))).strip()


@dataclass(frozen=True)
class LanguagePack:
    code: str
    sent_prefix: str
    sent_to: str
    linkedin_prefix: str
    confirmations: tuple[str, ...]
    freework: tuple[str, ...]
    rejections: tuple[str, ...]
    interviews: tuple[str, ...]
    update_markers: tuple[str, ...]
    applied_date: str
    months: tuple[str, ...]
    search: tuple[str, ...]


LANGUAGES = (
    LanguagePack(
        code='en', sent_prefix=r'Application submitted',
        sent_to=r'The following items were sent to (.+?)\. Good luck',
        linkedin_prefix=r'Your application was sent to ',
        confirmations=(r"(?:thank(?:s| you)(?: very much)? for applying|thank you for your application) (?:for|to)(?: the (?:position|role) of)?\s+(.+?)\s+(?:at|with)\s+(.+?)(?:[.!](?=\s|Unfortunately|$)|$)",),
        freework=(r'Your application for (?:the (?:position|role)(?: of)? )?(.+?) (?:at|with) (.+?) (?:has been|was) (?:successfully )?(?:sent|submitted|received)\b',),
        rejections=(
            r'\b(?:decided not to|will not) (?:proceed|move forward|be moving forward) with your application\b',
            r'\byour application (?:did not meet (?:the|our) requirements|(?:has been|was) unsuccessful|(?:was not|has not been) selected)\b',
            r'\b(?:you have not been selected|we have decided to (?:pursue|proceed with) other candidates)\b',
            r'\bwe regret to inform you .{0,100}(?:not selected|unsuccessful)\b',
            r'\b(?:unfortunately this position|the position you applied for) (?:is no longer available|has been filled)\b',
        ),
        interviews=(r'\b(?:invite you to (?:an? )?(?:interview|technical interview)|we would like to schedule (?:an? )?interview)\b',),
        update_markers=(r'\b(?:unfortunately|not (?:been )?selected)\b',),
        applied_date=r'Applied on (?P<month>[A-Za-z]+) (?P<day>\d{1,2}),? (?P<year>\d{4})',
        months=('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'),
        search=('application', 'applications', 'apply', 'applying', 'applied', 'interview'),
    ),
    LanguagePack(
        code='fr', sent_prefix=r'Candidature envoyée',
        sent_to=r'Les éléments suivants ont été envoyés à (.+?)\. Bonne chance',
        linkedin_prefix=r'Votre candidature a été (?:envoyée|transmise) à ',
        confirmations=(r"(?:merci (?:d['’]avoir postulé|pour votre candidature)|nous vous remercions (?:d['’]avoir postulé|pour votre candidature)) (?:pour|au)(?: (?:le )?poste(?: de)?)?\s+(.+?)\s+(?:chez|au sein de)\s+(.+?)(?:[.!](?=\s|Malheureusement|$)|$)",),
        freework=(r"Votre candidature (?:pour|au) (?:le )?(?:poste (?:de )?)?(.+?) (?:chez|au sein de) (.+?) a (?:bien )?été (?:envoyée|transmise|reçue)\b",),
        rejections=(
            r'\b(?:candidature n a pas ete retenue|votre candidature n est pas retenue|nous n avons pas retenu votre candidature)\b',
            r'\b(?:ne donnerons pas (?:une )?suite (?:favorable )?a votre candidature|nous ne pouvons pas donner une suite favorable a votre candidature)\b',
            r'\bnous (?:avons decide de poursuivre le processus de recrutement avec d autres candidats|ne pourrons pas donner suite a (?:celle ci|votre candidature|votre demande))\b',
            r'\b(?:celle ci ne correspond malheureusement pas au profil recherche|notre choix s est aujourd hui porte sur un candidat|le poste vient d etre pourvu|l opportunite n est desormais plus a pourvoir)\b',
            r'\bnous (?:ne sommes (?:malheureusement )?pas en mesure (?:de lui donner une suite favorable|d y repondre favorablement)|regrettons de ne pouvoir y donner une suite favorable|ne pouvons pas y reserver une suite favorable)\b',
            r'\b(?:le|ce) poste (?:a ete|est)(?: desormais| maintenant| deja)? pourvu\b',
            r'\b(?:le|ce) poste n est (?:desormais |malheureusement )?plus disponible\b',
            r'\b(?:le recrutement (?:pour ce poste )?|l offre )(?:est|a ete) (?:desormais |maintenant )?(?:cloture|cloturee|clos|close)\b',
            r'\bje ne peux (?:donc )?pas donner suite a votre candidature\b',
        ),
        interviews=(r'\b(?:nous vous invitons a (?:un |une )?(?:entretien|rencontre)|nous souhaitons vous rencontrer (?:pour|lors d) un entretien|seriez vous disponible pour passer un entretien)\b',
                    r'\b(?:nous avons le plaisir de vous confirmer|nous (?:vous )?confirmons) (?:un|votre|l) entretien\b',
                    r'\bvotre entretien (?:est (?:bien )?confirme|aura lieu)\b'),
        update_markers=(r'\bmalheureusement\b',),
        applied_date=r'(?:Candidature (?:envoyée|transmise)|Postulé) le (?P<day>\d{1,2}) (?P<month>[\wéû]+) (?P<year>\d{4})',
        months=('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'),
        search=('candidature', 'candidatures', 'postuler', 'postulé', 'candidater', '"CV a été envoyé"', 'entretien'),
    ),
)

# These terms retrieve candidates for review. Lifecycle and import decisions
# still require explicit evidence from a supported scanner.
ADDITIONAL_SEARCH = {
    'es': ('candidatura', 'postulación', 'postular', '"solicitud de empleo"'),
    'de': ('Bewerbung', 'Bewerbungen', 'bewerben', 'beworben', 'Vorstellungsgespräch'),
    'it': ('candidatura', 'candidarsi', 'candidato', '"colloquio di lavoro"'),
    'pt': ('candidatura', 'candidatar', '"inscrição para a vaga"', '"entrevista de emprego"'),
    'nl': ('sollicitatie', 'solliciteren', 'gesolliciteerd', 'sollicitatiegesprek'),
    'pl': ('"twoja aplikacja"', '"zgłoszenie rekrutacyjne"', 'aplikować', '"rozmowa kwalifikacyjna"'),
}

# Use stronger wording when explicitly checking low-priority publicity.
# These confirmation patterns capture a role and an employer, in that order.
EU_CONFIRMATIONS = {
    'de': r'(?:Vielen Dank für Ihre Bewerbung|Wir haben Ihre Bewerbung erhalten) (?:als|für die Stelle als) (.+?) bei ',
    'es': r'(?:Hemos recibido (?:tu|su) candidatura|Gracias por (?:tu|su) candidatura) (?:para (?:el puesto de )?|como )(.+?) en ',
    'it': r'(?:Abbiamo ricevuto la tua candidatura|Grazie per la tua candidatura) (?:per (?:la posizione di )?|come )(.+?) (?:presso|in) ',
    'pt': r'(?:Recebemos (?:a )?sua candidatura|Obrigad[oa] pela sua candidatura) (?:para (?:a vaga de )?|como )(.+?) (?:na|no|em) ',
    'nl': r'(?:We hebben je sollicitatie ontvangen|Wij hebben uw sollicitatie ontvangen|Bedankt voor (?:je|uw) sollicitatie) (?:voor (?:de functie van )?|als )(.+?) bij ',
    'pl': r'(?:Otrzymaliśmy twoje zgłoszenie|Otrzymaliśmy twoją aplikację|Dziękujemy za (?:twoją )?aplikację) na stanowisko (.+?) w ',
}
EU_DECISIONS = {
    'de': (r'ihre bewerbung (?:leider )?nicht (?:weiter )?berucksichtigen|uns fur andere bewerbende entschieden',
           r'wir (?:mochten sie|laden sie) zu einem vorstellungsgesprach (?:einladen|ein)'),
    'es': (r'(?:no continuaremos|no seguiremos adelante) con (?:tu|su) (?:candidatura|solicitud)|(?:tu|su) candidatura no ha sido seleccionada',
           r'(?:te|le) invitamos a (?:una |la )?entrevista'),
    'it': (r'non (?:proseguiremo|procederemo) con la tua candidatura|la tua candidatura non e stata selezionata',
           r'(?:ti invitiamo|vorremmo invitarti) a (?:un |il )?colloquio'),
    'pt': (r'nao (?:vamos |iremos )?(?:prosseguir|avancar) com a sua candidatura|a sua candidatura nao foi selecionada',
           r'(?:gostariamos de convida lo|convidamos voce) para (?:uma |a )?entrevista'),
    'nl': (r'(?:we|wij) gaan niet verder met (?:je|uw) sollicitatie|(?:je|uw) sollicitatie is niet geselecteerd',
           r'(?:we|wij) nodigen (?:je|u) uit voor (?:een )?sollicitatiegesprek'),
    'pl': (r'(?:twoja|pana|pani) aplikacja nie zostala wybrana|nie bedziemy kontynuowac (?:twojej |pana |pani )?kandydatury',
           r'zapraszamy (?:cie |pana |pania )?na rozmowe kwalifikacyjna'),
}

PUBLICITY_SEARCH = (
    '"your application"', '"thank you for applying"', '"application received"', '"application submitted"',
    '"votre candidature"', '"merci d’avoir postulé"', '"candidature reçue"',
    '"tu candidatura"', '"tu postulación"', '"Ihre Bewerbung"', '"deine Bewerbung"',
    '"la tua candidatura"', '"sua candidatura"', '"je sollicitatie"', '"uw sollicitatie"', '"twoja aplikacja"',
)


def decision_clauses(text):
    # Receipt templates often describe future interviews and conditional
    # rejections. Those clauses provide no evidence of a current decision.
    for clause in re.split(r'[.!?;](?=\s|$)', text):
        clause = normalized(clause)
        if re.search(r'\b(?:sans nouvelles|dans le cas contraire)\b', clause):
            continue
        if not re.match(r'(?:(?:however|please note that|veuillez noter que) )*(?:if|unless|si|falls|sofern|se|als|jesli|jezeli)\b', clause):
            yield clause


def decision_signals(clauses):
    rejected = [p.code for p in LANGUAGES if any(re.search(pattern, part) for part in clauses for pattern in p.rejections)]
    invited = [p.code for p in LANGUAGES if any(re.search(pattern, part) for part in clauses for pattern in p.interviews)]
    for language, (reject, invite) in EU_DECISIONS.items():
        if any(re.search(r'\b(?:' + reject + r')\b', part) for part in clauses):
            rejected.append(language)
        if any(re.search(r'\b(?:' + invite + r')\b', part) for part in clauses):
            invited.append(language)
    return rejected, invited


def lifecycle(text):
    rejected, invited = decision_signals(tuple(decision_clauses(text)))
    # Contradictory current-body statements must remain a human decision.
    if rejected and invited:
        return {}, None
    if rejected:
        return {'status': 'CLOSED', 'outcome': 'UNSUCCESSFUL'}, rejected[0]
    if invited:
        return {'status': 'INTERVIEW'}, invited[0]
    return {}, None


def applied_date(text):
    for pack in LANGUAGES:
        found = re.search(pack.applied_date, text, re.I)
        if not found:
            continue
        month = normalized(found['month'])
        candidates = [i + 1 for i, name in enumerate(pack.months)
                      if normalized(name) == month or normalized(name)[:3] == month]
        if len(candidates) == 1:
            try:
                return date(int(found['year']), candidates[0], int(found['day'])).isoformat()
            except ValueError:
                pass
    return None


def has_update_signals(text):
    clauses = tuple(decision_clauses(text))
    return any(decision_signals(clauses)) or any(
        re.search(pattern, part) for part in clauses for pack in LANGUAGES for pattern in pack.update_markers)


def search_terms():
    """Expand retrieval vocabulary independently of the app's UI language."""
    terms = [term for pack in LANGUAGES for term in pack.search]
    terms.extend(term for words in ADDITIONAL_SEARCH.values() for term in words)
    terms.extend(('"application status"', '"interview invitation"', '"entretien de recrutement"',
                  '"reçu votre candidature"', 'Bewerbungseingang', '"entrevista de trabajo"',
                  '"invito a un colloquio"', '"otrzymaliśmy twoje zgłoszenie"'))
    return tuple(dict.fromkeys(terms))
