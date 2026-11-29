from dataclasses import dataclass
from datetime import datetime
from email.utils import parseaddr
from html import unescape
import re
import unicodedata
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.confirmation_links import _decoded, extract_confirmation_link
from app.mail_scanners.languages import EU_CONFIRMATIONS, LANGUAGES, applied_date, has_update_signals, lifecycle, normalized
from app.mail_scanners.models import ConfirmationDetails, ScanResult


@dataclass
class MailContent:
    html: str
    text: str
    soup: BeautifulSoup
    headers: dict
    posting: dict

    @classmethod
    def parse(cls, content, headers=None, text=None):
        soup = BeautifulSoup(_decoded(content), 'html.parser')
        for quoted in soup.select('blockquote, .gmail_quote, .gmail_extra, .yahoo_quoted, script, style'):
            quoted.decompose()
        html = str(soup)
        raw = soup.get_text(' ') if text is None else unescape(text)
        value = re.sub(r'\s+', ' ', ''.join(c for c in raw if unicodedata.category(c) != 'Cf')).strip()
        return cls(html, value, soup, {key.lower(): value for key, value in (headers or {}).items()},
                   extract_confirmation_link(html or 'Unrecognized email').model_dump())

    def sender_is(self, *domains):
        host = parseaddr(self.headers.get('from', ''))[1].rpartition('@')[2].lower().rstrip('.')
        return any(host == domain or host.endswith('.' + domain) for domain in domains)

    def links_to(self, domain):
        return any((urlsplit(str(a['href'])).hostname or '').lower().rstrip('.') in (domain, 'www.' + domain)
                   for a in self.soup.find_all('a', href=True))

    def is_job_alert(self):
        # A board can send both real confirmations and recommendations. Use
        # each digest's specific template markers, never the board alone.
        if not self.sender_is('bebee.com', 'linkedin.com', 'match.indeed.com', 'hellowork.com',
                              'efinancialcareers.fr', 'efinancialcareers.com', 'free-work.com'):
            return False
        subject = normalized(self.headers.get('subject'))
        text = normalized(self.text)
        return (
            self.sender_is('bebee.com') and 'votre alerte' in text and 'offres correspondent a votre profil' in text
            or self.sender_is('linkedin.com') and (
                subject.endswith(' are hiring') and 'hiring trends for' in text
                or subject.startswith(('job alert ', 'alerte emploi ')) and 'view jobs' in text
                or text.startswith(('jobs that match your profile based on your title and location',
                                    'expand your search recommendations based on your activity'))
                or 'your saved job at' in text and 'is still available' in text
                or 'read this article on linkedin to join the conversation' in text)
            or self.sender_is('match.indeed.com') and (
                bool(re.search(r'\band \d+ more new jobs\b', subject)) or 'please submit a quick application' in text)
            or self.sender_is('hellowork.com') and (
                'newsletter hellowork' in text or 'de nouvelles offres d emploi qui pourraient vous interesser' in text)
            or self.sender_is('efinancialcareers.fr', 'efinancialcareers.com') and (
                subject.startswith('les dernieres opportunites correspondant a votre profil')
                or 'latest opportunities matching your profile' in text
                or 'offres d emploi similaires a votre derniere activite' in text)
            or self.sender_is('free-work.com') and 'dernieres offres de mission et d emploi' in text
        )


class MailScanner:
    name = 'generic'
    source = None

    def matches(self, content):
        return True

    def result(self, content, *, title=None, company=None, intermediary=None, kind='UNRECOGNIZED', matched=None,
               language=None, reason='No unambiguous role/employer confirmation pattern found; review the message body',
               posting=None, application_date=None):
        decision, decision_language = lifecycle(content.text)
        if kind == 'APPLICATION_CONFIRMATION' and has_update_signals(content.text):
            kind = 'APPLICATION_UPDATE'
        if title and len(title) > 300:
            title = None
        if company and (len(company) > 300 or company.casefold() in {"notre entreprise", "our company", "l'entreprise", "l’entreprise"}):
            company = None
        if company and company.casefold() in {'iscod', "l'iscod", 'l’iscod', 'iscod, la formation en alternance'}:
            company, intermediary = None, 'ISCOD'
            reason = 'ISCOD is the intermediary; this confirmation does not disclose the partner employer'
        posting = posting or content.posting
        if not posting.get('source') and kind != 'UNRECOGNIZED' and self.source:
            posting = {**posting, 'source': self.source}
        details = ConfirmationDetails(title, company, intermediary, kind, matched,
                                      application_date or applied_date(content.text), posting, reason)
        return ScanResult(details, decision, self.name, language or decision_language)


class GenericScanner(MailScanner):
    """Explicit evidence only; never infer an employer from the sender brand."""
    name = 'generic'

    def receipt_details(self, content):
        subject = content.headers.get('subject', '').strip()
        display, _ = parseaddr(content.headers.get('from', ''))
        if content.sender_is('myworkday.com'):
            company = re.fullmatch(r'(.{2,120}?)\s+[-–—]\s+Thank you for applying\s*!?', subject, re.I)
            role = re.search(r'\bcomplete your application for (?:our|the) (.{2,240}?) role[.!]', content.text, re.I)
            if company and role and re.search(r'\byour application will now be reviewed\b', content.text, re.I):
                return company[1], role[1], 'en'

        if content.sender_is('teamtailor-mail.com'):
            confirmation = re.search(r'\bconfirmer votre candidature au poste (?:de )?(.{2,240}?)[.!](?=\s|$)', content.text, re.I)
            if confirmation and (employer := re.search(r'\s[-–—]\s(.{2,120})$', display)):
                return employer[1], confirmation[1], 'fr'
            confirmation = re.search(r'\bthank you for your application and for your interest in joining (.{2,120}?)[.!]\s+'
                                     r'we will review your application for (.{2,240}?) (?:shortly|soon)\b', content.text, re.I)
            if confirmation:
                return confirmation[1], confirmation[2], 'en'

        if content.sender_is('icims.eu', 'icims.com') and re.search(r'enregistrement de votre candidature', subject, re.I):
            role = re.search(r'\bVous venez de postuler à notre offre (.{2,240}?) et nous vous remercions\b', content.text, re.I)
            if role:
                return display or None, role[1], 'fr'

        received = re.search(r'\bNous (?:avons bien reçu votre candidature pour le poste suivant\s*:\s*'
                             r'|vous remercions pour votre candidature au poste de\s+)(.{2,240}?)'
                             r'(?:[.!](?=\s|$)|\s+Si vous souhaitez\b|$)', content.text, re.I)
        if received:
            employer = re.fullmatch(r'(?:Équipe (?:de recrutement|RH) de )(.{2,120})', display, re.I)
            return employer[1] if employer else None, received[1], 'fr'

        received = re.search(r"\bVotre réponse à notre annonce pour l[’']offre (.{2,240}?) nous est bien parvenue\b", content.text, re.I)
        if received:
            return None, received[1], 'fr'
        return None

    def split_confirmation(self, content):
        # Some recruiting systems name the employer in the subject and put the
        # role in the body. Both pieces must come from explicit confirmation text.
        subject = content.headers.get('subject', '').strip()
        named = re.fullmatch(r'Your application at (.{2,180}?) to (.{2,240})', subject, re.I)
        if named and re.search(r'\backnowledge receipt of your application\b', content.text, re.I):
            if f' {normalized(named[2])} ' in f' {normalized(content.text)} ':
                return named[1], named[2], 'en'

        role = re.fullmatch(r'(?:[^,]{1,80},\s*)?candidature bien reçue pour (.{2,240})', subject, re.I)
        if role and content.sender_is('candidates.welcomekit.co'):
            display_name, _ = parseaddr(content.headers['from'])
            employer = re.fullmatch(r'Équipe RH de (.{2,180})', display_name, re.I)
            if employer and re.search(r'\bnous avons bien reçu votre candidature\b', content.text, re.I):
                if f' {normalized(role[1])} ' in f' {normalized(content.text)} ':
                    return employer[1], role[1], 'fr'

        subject_prefix = (
            ('en', r'(?:thank you for (?:your application|applying) at|we have received your application at)'),
            ('fr', r'(?:merci pour|suite à) votre candidature chez'),
        )
        role_patterns = {
            'en': (
                r'\breceived your application for the position of (.{2,240}?)(?:[.!](?=\s|$)|$)',
                r'\b(?:for taking the time to apply for (?:the )?|for applying to our )(.{2,240}?) position\b',
            ),
            'fr': (
                r"\b(?:bonne réception de votre candidature au poste de|merci pour votre candidature pour le poste de(?:/d['’])?)\s+(.{2,240}?)(?:[.!](?=\s|$)|$)",
            ),
        }
        receipt_signals = {
            'en': r'\b(?:received your application|will review your application|currently reviewing (?:your|all) applications)\b',
            'fr': r'\b(?:bonne réception de votre candidature|accusons réception de votre|allons étudier votre candidature)\b',
        }
        for language, prefix in subject_prefix:
            employer = re.fullmatch(r'(?:[^,]{1,80},\s*)?' + prefix + r' (.{2,180})', subject, re.I)
            if not employer or not (re.search(receipt_signals[language], content.text, re.I)
                                    or re.search(r'\bwe have received your application at\b', subject, re.I)):
                continue
            for pattern in role_patterns[language]:
                if found := re.search(pattern, content.text, re.I):
                    return employer[1].rstrip(' .!🎉🎯'), found[1].strip(' "“”'), language
        return None

    def scan(self, content):
        forwarding = re.search(r"votre CV a été envoyé à l[’']entreprise (.+?) qui recherche", content.text, re.I)
        if forwarding and re.search(r'\bISCOD\b', content.text, re.I):
            company = re.sub(r'\s*-\s*IT$', '', forwarding[1]).strip()
            title = None
            if content.posting.get('job_url'):
                labels = {a.get_text(' ', strip=True) for a in content.soup.find_all('a', href=True)
                          if str(a['href']).rstrip('/') == content.posting['job_url'].rstrip('/')}
                labels = {label for label in labels if 5 <= len(label) <= 300 and not re.match(
                    r'^(?:voir|consulter|ouvrir|en savoir|clique[rz]|view|open|read|learn|apply|postuler|candidater)\b', normalized(label))}
                if len(labels) == 1:
                    title = labels.pop()
            return self.result(content, title=title, company=company, intermediary='ISCOD', kind='CV_FORWARDED',
                               matched=forwarding[0], language='fr', reason='ISCOD forwarded the CV to the named partner employer; no offer or interview is implied')
        for pack in LANGUAGES:
            for pattern in pack.confirmations:
                found = re.search(pattern, content.text, re.I)
                if found:
                    return self.result(content, title=found[1].strip(), company=found[2].strip(),
                                       kind='APPLICATION_CONFIRMATION', matched=found[0], language=pack.code,
                                       reason='Role and employer extracted from the confirmation body, not the sender')
        for language, pattern in EU_CONFIRMATIONS.items():
            found = re.search(r'\b' + pattern + r'(.{2,180}?)(?:[.!](?=\s|$)|$)', content.text, re.I)
            if found:
                return self.result(content, title=found[1].strip(), company=found[2].strip(),
                                   kind='APPLICATION_CONFIRMATION', matched=found[0], language=language,
                                   reason='Role and employer extracted from the confirmation body')
        if details := self.split_confirmation(content) or self.receipt_details(content):
            company, title, language = details
            return self.result(content, title=title, company=company, kind='APPLICATION_CONFIRMATION',
                               language=language, reason='The subject and body identify a submitted application')
        return self.result(content)


class IndeedScanner(MailScanner):
    name = 'indeed'
    source = 'INDEED'

    def matches(self, content):
        return content.sender_is('indeed.com', 'indeed.fr', 'indeed.co.uk', 'indeed.de') or content.posting.get('source') == 'INDEED' or any(
            re.search(pack.sent_to, content.text, re.I) for pack in LANGUAGES)

    def scan(self, content):
        for pack in LANGUAGES:
            advertiser = re.search(pack.sent_to, content.text, re.I)
            if not advertiser:
                continue
            company = advertiser[1].strip()
            role = re.search(pack.sent_prefix + r' (.+?)\s+' + re.escape(company) +
                             r'\s+-\s+.+?\s+(?:' + pack.sent_to + ')', content.text, re.I)
            if role:
                return self.result(content, title=role[1].strip(), company=company, kind='APPLICATION_CONFIRMATION',
                                   matched=role[0], language=pack.code, reason='Indeed confirmation names the role and advertiser')
        return self.result(content)


class LinkedInScanner(MailScanner):
    name = 'linkedin'
    source = 'LINKEDIN'

    def matches(self, content):
        return content.sender_is('linkedin.com') or content.posting.get('source') == 'LINKEDIN' or any(
            re.search(pack.linkedin_prefix, content.text, re.I) for pack in LANGUAGES)

    def scan(self, content):
        for pack in LANGUAGES:
            # Preview text can repeat the heading; use the final application card.
            cards = re.split(pack.linkedin_prefix, content.text, flags=re.I)
            if len(cards) < 2:
                continue
            found = re.search(r'^(.+?)\s+(.+?)\s+\1\s*·', cards[-1], re.I)
            if not found:
                continue
            company, title = found[1].strip(), found[2].strip()
            job_id = re.search(r'/jobs/view/(\d+)', content.posting.get('job_url') or '')
            if job_id:
                labels = [a.get_text(' ', strip=True) for a in content.soup.find_all('a', href=True)
                          if re.search(r'/jobs/view/(?:[^/]*-)?' + job_id[1] + r'(?:/|[?#]|$)', str(a['href']))]
                labels = [label for label in labels if label and '·' not in label]
                if labels:
                    title = min(labels, key=len)
                    heading = next((h.get_text(' ', strip=True) for h in content.soup.find_all(('h1', 'h2'))
                                    if re.match(pack.linkedin_prefix, h.get_text(' ', strip=True), re.I)), None)
                    if heading:
                        company = re.sub('^' + pack.linkedin_prefix, '', heading, flags=re.I).strip()
            return self.result(content, title=title, company=company, kind='APPLICATION_CONFIRMATION',
                               matched=found[0], language=pack.code, reason='LinkedIn application card names the employer and role')
        return self.result(content)


class FreeWorkScanner(MailScanner):
    name = 'freework'
    source = 'FREEWORK'

    def matches(self, content):
        return content.sender_is('free-work.com') or content.links_to('free-work.com')

    def confirmation(self, content, title, company, matched, language, *, application_date=None):
        company = re.sub(r'\[([^\]]+)\]\(https?://[^)]+\)', r'\1', company)
        posting = content.posting
        links = {str(a['href']) for a in content.soup.find_all('a', href=True)
                 if (urlsplit(str(a['href'])).hostname or '').lower() in ('free-work.com', 'www.free-work.com')
                 and re.search(r'/(?:job-mission|offre)/[^/]+', urlsplit(str(a['href'])).path)}
        if len(links) == 1:
            url = links.pop()
            posting = {'job_url': url, 'source': 'FREEWORK', 'confirmation_url': url,
                       'reason': 'Free-Work confirmation links a specific vacancy'}
        return self.result(content, title=title.strip(), company=company.strip(), kind='APPLICATION_CONFIRMATION',
                           matched=matched, language=language, posting=posting, application_date=application_date,
                           reason='Free-Work explicitly confirms the submitted application')

    def scan(self, content):
        role = re.fullmatch(r'Confirmation de votre candidature\s+(.{2,240})', content.headers.get('subject', '').strip(), re.I)
        submission = re.search(r'\bVotre candidature a bien été transmise à (.{2,180}?) le (\d{2}/\d{2}/\d{4})\b', content.text, re.I)
        if role and submission:
            try:
                application_date = datetime.strptime(submission[2], '%d/%m/%Y').date().isoformat()
            except ValueError:
                application_date = None
            return self.confirmation(content, role[1], submission[1], submission[0], 'fr',
                                     application_date=application_date)
        for pack in LANGUAGES:
            for pattern in pack.freework:
                found = re.search(pattern, content.text, re.I)
                if found:
                    return self.confirmation(content, found[1], found[2], found[0], pack.code)
        return self.result(content)
