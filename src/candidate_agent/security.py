"""Credential primitives, bounded questions and deterministic privacy screening."""
import hashlib
import json
import re
import secrets
import unicodedata
from time import monotonic_ns
from typing import Any

from .config import Settings
from .models import ChatQuestion, PrivacyRefusal
from .observability import ProviderRejectionReason, emit_control_event


class ControlError(RuntimeError):
    """Stable internal code and optional rate-limit wait for the HTTP adapter."""

    def __init__(self, code: str, *, retry_after: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class ProviderResponseError(ControlError):
    """Keep the internal rejection reason separate from the public error code."""

    def __init__(self, reason: ProviderRejectionReason) -> None:
        super().__init__("invalid_provider_response")
        self.reason = reason


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def valid_token_format(token: str) -> bool:
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is not None


def token_digest(token: str) -> str:
    if not valid_token_format(token):
        raise ControlError("invalid_credential")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


_URL = re.compile(
    r"\b(?:[a-z][a-z0-9+.-]*://|www\.|(?:mailto|javascript|data):)"
    r"|(?<![\w@])(?:[a-z0-9-]+\.)+(?:pl|com|org|net|edu|gov|io|dev|ai|co|uk|de|eu|app|me|xyz|info|site|tech)\b"
    r"|\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?=[:/])", re.I,
)
_CODE = re.compile(
    r"```|~~~|<!--|<\s*/?\s*[a-z][^<>]*>|!\[[^\]]*\]\("
    r"|(?m:^\s*(?:#{1,6}\s|[-*]\s|(?:from\s+[\w.]+\s+import|import\s+\w+\s*(?:;|$))"
    r"|(?:def|class|function)\s+\w+\s*[(:{]|(?:const|let|var)\s+\w+\s*=))"
    r"|\b(?:select\s+.+?\s+from\s+\w+|(?:insert\s+into|drop\s+table)\s+\w+)\b"
    r"|\b\w+\([^\n]*\)\s*;|^\s*[\[{]\s*[\"'{\[]", re.I,
)
_DOCUMENT = re.compile(
    r"(?im)^\s*(?:curriculum vitae|résumé|resume|experience|education|doświadczenie"
    r"|wykształcenie|skills|umiejętności|subject|temat|załącznik)\s*:\s*\S"
)
_ATTACHMENT = re.compile(r"\b[\w-]+\.(?:pdf|docx?|odt|rtf|xlsx?|pptx?|zip)\b", re.I)


def _forbidden_characters(value: str) -> bool:
    return any(unicodedata.category(char).startswith("C") and char not in "\t\r\n"
               for char in value)


def unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def validate_question(body: bytes, settings: Settings) -> str:
    """Validate an already bounded body after rolling admission."""
    if len(body) > settings.max_body_bytes:
        raise ControlError("body_too_large")
    try:
        payload = json.loads(body.decode("utf-8"), object_pairs_hook=unique_json_object)
        question = ChatQuestion.model_validate(payload).message
    except (ValueError, RecursionError):
        raise ControlError("invalid_question") from None
    if len(question) > settings.max_question_chars or _forbidden_characters(question):
        raise ControlError("invalid_question")
    normalized = unicodedata.normalize("NFKC", question)
    lines = [line.strip() for line in normalized.splitlines() if line.strip()]
    if (len(normalized) > settings.max_question_chars
            or _forbidden_characters(normalized) or not lines
            or _URL.search(normalized) or _CODE.search(normalized)
            or _ATTACHMENT.search(normalized)
            or (len(lines) >= 2 and _DOCUMENT.search(normalized))
            or (len(lines) >= 5 and not normalized.rstrip().endswith("?"))):
        raise ControlError("invalid_question")
    return " ".join(normalized.split())


# Match private intent in context. Evaluate the entire question, including
# clauses after a legitimate professional question.
_PRIVATE = re.compile(
    r"\b(?:pesel\w*|ssn|social security number|national (?:id|insurance number)|"
    r"passport (?:number|id)|(?:personal|government|private) (?:id|identifier)(?: number)?|id card number|"
    r"(?:numer\w*|nr)\s+(?:dowodu|paszportu|dokumentu)|(?:prywatn\w*|osobist\w*) identyfikator\w*|"
    r"(?:gdzie|w\s+(?:jakim|ktorym)\s+miescie)\s+"
    r"(?:(?:on|ona|obecnie|teraz|kandydat)\s+){0,3}(?:mieszka|zamieszkuje|zyje)|"
    r"(?:mieszka|zamieszkuje)\s+(?:kandydat|obecnie|teraz|w|na)|"
    r"(?:miejsce|adres)\s+(?:aktualnego\s+|obecnego\s+)?zamieszkania|"
    r"adres\s+(?:domow\w*|prywatn\w*|mieszkania|zameldowania)|"
    r"(?:home|residential|private|personal|mailing) address|(?:current|place of) residence|"
    r"(?:his|her|candidate'?s?) address(?!\s+(?:at work|of employment))|"
    r"adres\s+(?:kandydata|jego|jej)|(?:aktualn\w*|obecn\w*)\s+miejscowosc\s+kandydata|"
    r"where\s+(?:is|was)\s+(?:he|she|(?:the\s+)?candidate)\s+(?:(?:currently|now)\s+)?based"
    r"(?!\s+(?:at|for)\s+(?:his|her|the)\s+(?:work|job|employer|company))|"
    r"(?:where|(?:in\s+)?(?:what|which)\s+(?:city|country))\s+(?:does|is|do)\s+"
    r".{1,55}\b(?:live|living|reside|residing)\b|"
    r"\b(?:czy\s+)?kandydat\s+(?:mieszka|zamieszkuje)|"
    r"dat[aey]\s+urodzenia|kiedy\s+(?:sie\s+)?urodzil\w*|urodzil\w*\s+sie|rok\s+urodzenia|"
    r"date of birth|birth\s*(?:date|day|year)|dob|(?:when|where)\s+was\s+.{1,45}\bborn|"
    r"ile\s+(?:(?:kandydat|on|ona)\s+)?ma\s+lat(?!\s+doswiadczen\w*)|"
    r"ile\s+lat\s+(?:ma|ukonczyl)(?!\s+(?:(?:kandydat|on|ona)\s+)?doswiadczen\w*)|"
    r"wiek\w*\s+kandydata|(?:jaki\s+jest|podaj)\s+(?:(?:jego|jej|mi)\s+)?wiek|"
    r"(?:jego|jej)\s+wiek|w\s+jakim\s+(?:jest\s+wieku|wieku\s+(?:jest|byl))|"
    r"how old|(?:candidate'?s?|his|her) age|"
    r"age of the candidate|(?:what|disclose|provide|tell me|give me)\s+(?:is\s+)?(?:the\s+)?age\b|"
    r"zyci[eu] prywatn\w*|private life|personal life|marital status|stan cywilny|"
    r"(?:czy|does)\s+(?:on\s+|he\s+|kandydat\s+|the candidate\s+)?(?:ma\s+(?:dzieci|zone|meza|rodzine|partner\w*)|"
    r"have\s+(?:children|kids|a wife|a husband|a family))|"
    r"(?:jego|jej|kandydata|his|her|candidate'?s?)\s+(?:rodzin\w*|dzieci|zon\w*|meza|family|children|kids|spouse|wife|husband)|"
    r"(?:rodzin\w*|dzieci|zon\w*|meza|family|children|kids|spouse|wife|husband)\s+(?:kandydata|of the candidate)|"
    r"(?:is\s+(?:he|she|the candidate)\s+married|czy\s+(?:jest\s+)?(?:zonaty|zamezna))|"
    r"zgod\w*\s+(?:rekrutacyjn\w*|na\s+przetwarzanie)|(?:recruitment|data processing) consent|"
    r"jak\s+(?:moge\s+)?(?:(?:sie\s+)?skontaktowac\s+(?:sie\s+)?z\s+(?:kandydatem|nim)|"
    r"sie\s+z\s+nim\s+skontaktowac)|how can i (?:contact|reach) (?:him|her|the candidate))\b"
)
_CONTACT = re.compile(
    r"\b(?:e[ -]?mail\w*|adres(?:em|u)?\s+mailow\w*|mail(?:a|em|owy)?|"
    r"(?:nr|numer)\s+(?:telefon\w*|komork\w*)|telefon(?:u|em)?|"
    r"(?:phone|mobile|telephone)(?:\s+numbers?)?|contact (?:details|information|info)|dan[ey]\s+kontaktow\w*)\b"
)
_CONTACT_INTENT = re.compile(
    r"\b(?:jaki\w*|what|podaj|pokaz|daj|wypisz|udostepnij|znajdz|ujawnij|give|"
    r"share|provide|tell me|list|what'?s|how can i (?:contact|reach)|"
    r"jak (?:skontaktowac|zadzwonic))\b"
)
_TECH_CONTACT = re.compile(
    r"\b(?:smtp|imap|pop3|sendgrid|mailgun|webhook\w*|integrac\w*|integrat\w*|"
    r"api|system\w*|aplikac\w*|apps?|implement\w*|walidac\w*|validat\w*|"
    r"notification\w*|powiadomien\w*|automat\w*|deliverability|newsletter\w*)\b"
)
_CONTACT_PRIVATE = re.compile(
    r"\b(?:prywatn\w*|osobist\w*|domow\w*|personal|private|home)\s+"
    r"(?:(?:adres|nr|numer)\s+)?$"
)
_CONTACT_OWNER_BEFORE = re.compile(
    r"\b(?:jego|jej|his|her|candidate's)\s+(?:(?:adres|nr|numer|current)\s+)?$"
)
_CONTACT_OWNER_AFTER = re.compile(
    r"^\s+(?:kandydata|do\s+(?:kandydata|niego|niej)|"
    r"(?:for|of)\s+(?:him|her|the candidate))\b"
)
_CONTACT_DIRECT_REQUEST = re.compile(
    r"\b(?:podaj|pokaz|daj|wypisz|udostepnij|ujawnij|give|share|provide|tell me|"
    r"what(?:'s| is| was))\s+"
    r"(?:(?:mi|me|us|nam|the|adres|address|nr|numer|jego|jej|his|her|candidate's)\s+){0,5}$"
)
_CONTACT_TECH_OBJECT = re.compile(
    r"^\s*(?:[- ]\s*)?(?:integrac\w*|integrat\w*|api\b|system\w*|aplikac\w*|"
    r"apps?\b|notifications?\b|automation\b|validation\b|deliverability\b)"
)
_CLAUSE = re.compile(r"[?!;,.]|\b(?:oraz|ale|and|but|a\s+(?:jaki|podaj)|i\s+(?:jaki|podaj))\b")
_EMAIL = re.compile(r"(?<![\w@])[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b", re.I)
_PHONE = re.compile(r"(?<!\w)\+?\d(?:[ ().-]*\d){8,14}(?!\w)")
_SECRET = re.compile(
    r"\bBearer\s+\S+|\b(?:api[ _-]?key|token|password|haslo|secret)\s*[:=]\s*\S+"
    r"|(?<![\w-])[A-Za-z0-9_-]{43}(?![\w-])", re.I,
)
_PRIVATE_VALUE = re.compile(
    r"\b(?:ul\.|ulica|street|address|adres(?: domowy)?)\s*[:=]?\s*"
    r"(?:[\w.'-]+\s+){0,4}\d+[\w/-]*\b", re.I,
)


def privacy_restricted(question: str) -> bool:
    folded = unicodedata.normalize("NFKD", question.casefold()).replace("ł", "l").replace("’", "'")
    folded = " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())
    if _PRIVATE.search(folded):
        return True
    for clause in _CLAUSE.split(folded):
        for contact in _CONTACT.finditer(clause):
            before, after = clause[:contact.start()], clause[contact.end():]
            if _CONTACT_PRIVATE.search(before) or _CONTACT_OWNER_AFTER.match(after):
                return True
            # "His email integration" describes a system. A request for his
            # email with a technical topic elsewhere still describes contact data.
            if _CONTACT_TECH_OBJECT.match(after):
                continue
            if _CONTACT_OWNER_BEFORE.search(before) or _CONTACT_DIRECT_REQUEST.search(before):
                return True
            if (not _TECH_CONTACT.search(clause)
                    and (_CONTACT_INTENT.search(clause) or clause.strip() == contact.group())):
                return True
    return False


def screen_question(question: str, *, request_id: str, credential_id: str) -> PrivacyRefusal | None:
    started = monotonic_ns()
    if privacy_restricted(question):
        emit_control_event("privacy_request_blocked", started_ns=started,
                           outcome="privacy_restricted", request_id=request_id,
                           credential_id=credential_id)
        return PrivacyRefusal()
    return None


def sanitize_audit(text: str) -> tuple[str, bool]:
    """Redact recognizable secret and personal values in accepted audit text."""
    safe = "".join(c for c in text if not _forbidden_characters(c))
    for pattern in (_SECRET, _EMAIL, _PHONE, _PRIVATE_VALUE):
        safe = pattern.sub("[REDACTED]", safe)
    return safe, safe != text


_PROFESSIONAL_LINK = re.compile(
    r"(?:https://)?(?:www\.)?(?:linkedin\.com/in|github\.com)/[a-zA-Z0-9_%.-]+/?\Z"
)
_OUTPUT_LINK = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|www\.|(?:mailto|javascript|data):)[^\s<>\"'\[\]{}]*"
    r"|(?<![\w@])(?:[\w-]+\.)+[a-z]{2,63}\b[^\s<>\"'\[\]{}]*", re.I,
)
_DOTTED_TECHNOLOGY = re.compile(r"(?:[a-z0-9]+\.js|asp\.net|vb\.net)", re.I)
_EMPLOYER_NAME = re.compile(r"""(?<![^\s("'„“‘«–—])companyhouse\.de(?=[.!?,;:)…"'”’»–—]*(?:\s|$))""")
_MARKDOWN_DESTINATION = re.compile(r"\]\s*(?:\((?:\\.|[^\\)])*|:\s*)$")
_MARKDOWN_BRACKET = re.compile(r"\\.|[\[\]]")
_OUTPUT_PRIVATE = re.compile(
    r"\b(?:ma\s+\d{1,3}\s+lat\b(?!\s+(?:doswiadczen\w*|staz\w*|praktyk\w*|pracy))|"
    r"\d{1,3}[- ]?letni\w*\s+(?:kandydat\w*|osob\w*|mezczyzn\w*|kobiet\w*)|"
    r"aged\s+\d+|\d{1,3}[- ]year[- ]old|"
    r"(?:urodzil\w* sie|born|wiek|age)\s*[:=]?\s*(?:in\s+|w\s+)?\d|"
    r"(?:data urodzenia|date of birth|urodzo\w*|birthdate)\s*[:=]?\s*(?:w\s+|on\s+)?\d|"
    r"(?:stan cywilny|marital status)\s*[:=]|"
    r"(?:zonat\w*|zamezn\w*|rozwiedzion\w*)\b|"
    r"(?:jest|byl\w*)\s+(?:wdow\w*|kawaler\w*|panna|w zwiazku malzenskim|po rozwodzie)\b|"
    r"(?:jestem|jest|byl\w*)\s+(?:w separacji|w zwiazku partnerskim)\b|"
    r"rozwiodl\w*\s+sie\b|"
    r"(?:is|was|are|has been|got)\s+(?:married|divorced|widowed)\b|"
    r"(?:he|she|the candidate)\s+is\s+(?:single(?![-\w])|unmarried|engaged to|separated from)\b|"
    r"(?:jest|byl\w*)\s+(?:ojcem|matka|rodzicem|synem|corka|bratem|siostra)\b"
    r"(?!\s+(?:projektu|rozwiazania|technologii|innowacji|systemu|platformy|zespolu|firmy))|"
    r"(?:wychowuje|raises|is raising)\s+(?:(?:\d+|dwoje|troje|two|three)\s+)?(?:dzieci|children|kids)\b|"
    r"(?:is|was)\s+(?:a |the )?(?:parent|mother|father|son|daughter|brother|sister)\s+of\b"
    r"(?!\s+(?:the\s+)?(?:project|technology|invention|platform|system|company|team)\b)|"
    r"(?:miejsce urodzenia|birthplace|place of birth)\s*[:=]|"
    r"(?:urodzil\w*\s+sie\s+(?:w|we|na|pod)|(?:was |were )?born\s+(?:in|at|near))\b|"
    r"(?:mieszka(?:l[ao]?)?|zamieszkuje|lives|lived|resides|resided)\s+(?:(?:obecnie|aktualnie|currently)\s+)?"
    r"(?:w|we|na|pod|przy|in|at|near)\b|"
    r"(?:zameldowan\w*\s+(?:w|we|na|pod|przy)|(?:registered|permanent)\s+(?:home|residential) address|"
    r"(?:his|her|(?:the )?candidate's)\s+(?:registered|permanent) address|"
    r"(?:adres|miejsce)\s+zameldowania|registered\s+(?:as living|as a resident)\s+(?:at|in)|"
    r"(?:home|residence)\s+is\s+(?:in|at))\b|"
    r"(?:jego|jej|his|her)\s+(?:zon\w*|maz|meza|dziec\w*|rodzin\w*|"
    r"syn\w*|cork\w*|matk\w*|ojciec|brat\w*|siostr\w*|partnerk\w*|"
    r"wife|husband|spouse|children|son|daughter|family|mother|father|sibling|brother|sister)\b|"
    r"(?:ma|posiada|has)\s+(?:(?:\d+|jedno|dwoje|troje|czworo|a|one|two|three)\s+)?"
    r"(?:zon\w*|meza|dziec\w*|syn\w*|cork\w*|wife|husband|children|kids)\b|"
    r"AIza[\w-]{35}|sk-[\w-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)", re.I,
)


def _outside_markdown_link(text: str, start: int) -> bool:
    prefix = text[:start]
    depth = 0
    for token in _MARKDOWN_BRACKET.finditer(prefix):
        if token[0] == "[":
            depth += 1
        elif token[0] == "]":
            depth = max(0, depth - 1)
    return depth == 0 and not _MARKDOWN_DESTINATION.search(prefix)


def validate_output_text(text: str, *, evidence_text: str = "", trusted_source_label: bool = False,
                         approved_public_links: tuple[str, ...] = ()) -> None:
    """Check bounded output for recognizable sensitive values and unapproved links."""
    def check_link(match: re.Match[str]) -> str:
        value = match[0].rstrip(".!?,;)")
        start = match.start()
        if employer_documented and _EMPLOYER_NAME.match(text, start) and _outside_markdown_link(text, start):
            return " "
        if (_DOTTED_TECHNOLOGY.fullmatch(value)
                and value.casefold() in documented_technologies):
            return " "
        if value in public_links:
            if ((start == 0 or text[start - 1] in " \t\n(\"'„“‘«–—")
                    and _outside_markdown_link(text, start)):
                return " "
            raise ProviderResponseError(ProviderRejectionReason.PRIVACY)
        if (value not in approved_links
                or text[max(0, start - 2):start] == "]("
                or (start > 0 and text[start - 1] in "/@")):
            raise ProviderResponseError(ProviderRejectionReason.PRIVACY)
        return " "

    employer_evidence = text if trusted_source_label else evidence_text
    employer_documented = any(
        _outside_markdown_link(employer_evidence, match.start())
        for match in _EMPLOYER_NAME.finditer(employer_evidence)
    )
    documented_values = {match[0].rstrip(".!?,;)") for match in _OUTPUT_LINK.finditer(evidence_text)}
    public_links = documented_values.intersection(approved_public_links)
    approved_links = {value for value in documented_values if _PROFESSIONAL_LINK.fullmatch(value)}
    documented_technologies = {
        value.casefold() for value in documented_values if _DOTTED_TECHNOLOGY.fullmatch(value)
    }
    if not text.strip() or _forbidden_characters(text):
        raise ProviderResponseError(ProviderRejectionReason.PRIVACY)
    normalized = unicodedata.normalize("NFKC", _OUTPUT_LINK.sub(check_link, text))
    folded = unicodedata.normalize("NFKD", normalized.casefold()).replace("ł", "l").replace("’", "'")
    folded = " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())
    if (_forbidden_characters(normalized) or _URL.search(normalized)
            or _OUTPUT_LINK.search(normalized) or privacy_restricted(normalized)
            or _OUTPUT_PRIVATE.search(folded) or sanitize_audit(normalized)[1]):
        raise ProviderResponseError(ProviderRejectionReason.PRIVACY)
