"""Offline provider registry, independent of UI language and storage."""
from app.mail_scanners.models import ConfirmationDetails, ScanResult, UNDISCLOSED_EMPLOYER
from app.mail_scanners.providers import MailContent, LinkedInScanner, IndeedScanner, FreeWorkScanner, GenericScanner

SCANNERS = (LinkedInScanner(), IndeedScanner(), FreeWorkScanner())
FALLBACK = GenericScanner()


def scan_email(content, *, headers=None, text=None):
    message = MailContent.parse(content, headers, text)
    if message.is_job_alert():
        details = ConfirmationDetails(None, None, None, 'JOB_ALERT', None, None, {}, 'Automated job alert or newsletter.')
        return ScanResult(details, {}, FALLBACK.name, None)
    for scanner in SCANNERS:
        if scanner.matches(message):
            result = scanner.scan(message)
            if result.details.kind != 'UNRECOGNIZED':
                return result
            generic = FALLBACK.scan(message)
            return generic if generic.details.kind != 'UNRECOGNIZED' else result
    return FALLBACK.scan(message)
