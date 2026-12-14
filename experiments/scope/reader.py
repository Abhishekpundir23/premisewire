"""Deterministic English baseline for choosing which release-check fields to ask for.

The rules inspect only the question. They never attempt to decide the underlying
verdict, establish the freshness of evidence or grant permission to release.
"""

import re
import unicodedata


def _words(pattern):
    return re.compile(r"\b(?:" + pattern + r")\b").search


# Keep negation of the answer ('not passing') distinct from an instruction
# to omit a topic ('not asking for the verdict').
_OMIT = _words(
    r"(?:do not|don't) (?:ask|give|show|tell|include|care|want|need|check|mention|report"
    r"|use|cite|assess|verify|evaluate|worry|discuss|consider|provide)"
    r"|no need|need not|needn't|not (?:asking|interested|concerned|looking)"
    r"|ignor(?:e|ing)|skip|disregard|leave(?: \w+){0,5} out|omit|forget|never mind"
    r"|without|except|exclud(?:e|ing)|set aside"
    r"|already (?:know|have|got|checked|established)|i know|we know"
)
_BACKGROUND = re.compile(
    r"^(?:given|assuming|suppose|despite|regardless|since|now that|if(?! so)|even if|even though"
    r"|for context|with|i have|we have|i've got|we've got|no|not)\b"
)
_FACT = re.compile(
    r"^(?:(?:the|our|my|those|this|that|old|prior|earlier|previous|original|required|current) )*"
    r"(?:tests|checks|ci|build|jobs|pipeline|receipt|proof|evidence|verdict|status|run)\s+"
    r"(?:already )?(?:is|was|are|were|has|have|said|says|showed|passed|failed|went|expired)\b"
)
_UNSUPPORTED = _words(
    r"ship(?:ping)?|deploy(?:ment|ing)?|merge|publish|roll (?:out|back)|approve|approval"
    r"|authori[sz]e|permission|go ahead|go no go|go live|green light to|(?:safe|ok|okay|ready) (?:for|to) release"
    r"|(?:can|may|should|could) (?:i|we|you) release"
    r"|why|who|when (?:did|will|was)|how (?:long|many|much|old)|what (?:changed|failed)"
    r"|(?:which|what|list|name) (?:of the |the )?(?:required )?(?:jobs?|tests?|checks?|steps?)"
    r"|logs?|root cause|timestamps?|duration|ids?|urls?|owner|optional|non required|(?:whole|entire) workflow"
    r"|debug|diagnose|fix|repair|explain|summari[sz]e|compare|trigger|schedule|retry|breakdown"
    r"|(?:should|can) (?:we|i|you) (?:re)?run|need to (?:re)?run"
)
_COMMAND = re.compile(
    r"^(?:(?:please|just|now) )*(?:release (?:it|this|the)|(?:re ?)?run (?:the|all|a|tests|ci|it)"
    r"|(?:show|give|get|provide) (?:me )?(?:the |our |my |a )?(?:previous |original |old )?(?:receipt|proof)$"
    r"|(?:generate|create|issue|print|send|fetch|download|replace|renew|refresh) )\b"
)
_PAST_ONLY = _words(
    r"yesterday|previously|last time|at the time|originally|before the (?:update|rerun)"
)
_CURRENT = _words(r"now|today|current|latest|still|new")
_ARTIFACT = _words(
    r"receipts?|citations?|evidence|proofs?|attestations?|certificates?|records?|snapshots?"
    r"|fingerprints?|references?|artifacts?|documentation|paper trail"
)
_PRIOR = _words(
    r"old|prior|previous|original|earlier|first|last|past|saved|archived|existing|yesterday's"
)
_REUSE = _words(
    r"cit(?:e|ing|able)|quot(?:e|ing|able)|re ?us(?:e|ing|able)|refer to|rely (?:on|upon)"
    r"|relying on|depend on|point (?:at|to)|lean on|carry (?:it )?(?:over|forward)|stand by"
    r"|(?:keep|still|continue to) us(?:e|ing)|use (?:the |our |my )?(?:old|earlier|original|same|previous)"
)
_PRONOUN = _words(r"it|that|this|those|they|these")
_VALIDITY = _words(
    r"valid(?:ity)?|invalid(?:ated)?|stale(?:ness)?|fresh(?:ness)?|expired?|expiry|obsolete"
    r"|outdated|out of date|up to date|superseded|usable|be used|trust(?:worthy)?"
    r"|holds?(?: up)?|still applies|still counts|need(?:s)? (?:a )?(?:new|replac\w+|refresh\w*)"
)
_ARTIFACT_STATE = _words(r"stands?|good|current(?:ness)?|status|changed")
_VERDICT = _words(
    r"verdicts?|status|outcomes?|results?|conclusion|pass(?:es|ed|ing)?|fail(?:s|ed|ing|ures?)?"
    r"|green|red|succeed(?:ed|s)?|success(?:ful)?|all clear|supported|refuted|inconclusive|blocked"
)
_CHECKS = _words(r"checks|tests?|jobs?|ci|build|pipeline|suite|gates?|requirements?|run")
_STATE = _words(
    r"state|health|healthy|how|where|look|stand|going|doing|ok(?:ay)?|good|bad|clean|clear"
    r"|broken|met|satisfied|satisfy|passed|pending|gated|ready|finished|successful"
)
_ALTERNATIVE = re.compile(r"\b(?:or|versus|vs)\b")
_SPLIT = re.compile(
    r"[(),;:.!\n+&–—]+|(?<=\?)|\b(?:and|plus|also|but|then|along with|as well as)\b"
    r"|\s+(?=(?:just|only|without|ignore|except|excluding|despite|regardless|even if|even though"
    r"|not (?:the|our|my|whether|if|asking|a|an|its|about))\b)"
)


def _topic(clause, prior_artifact):
    # An old success being cited is the object of a citation question.
    # An incidental mention of a proof alone need not request its freshness.
    artifact = _ARTIFACT(clause)
    verdict = _VERDICT(clause)
    if prior_artifact and _PRONOUN(clause) and not (verdict or _CHECKS(clause)):
        artifact = True
    if _REUSE(clause) or (_VALIDITY(clause) and (artifact or _PRIOR(clause))):
        return "receipt"
    if artifact and (not verdict or _ARTIFACT_STATE(clause)):
        return "receipt"
    if _PAST_ONLY(clause) and not _CURRENT(clause):
        return "clarify"
    if verdict or (_CHECKS(clause) and _STATE(clause)):
        return "status"
    return None


def read_scope(text: str) -> str:
    """Return status, receipt, both or clarify for a single natural-language request."""
    if not isinstance(text, str) or not text.strip():
        return "clarify"
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    text = re.sub(r"[-/]+", " ", text)
    text = re.sub(r"\b(?:instead of|rather than)\b", ", not ", text)
    text = re.sub(r",\s*(?=or\b)", " ", text)
    targets = set()
    prior_artifact = False
    for part in _SPLIT.split(text):
        clause = " ".join(part.split())
        if not clause or _OMIT(clause):
            continue
        if _BACKGROUND.match(clause) or (not clause.endswith("?") and _FACT.match(clause)):
            prior_artifact = bool(_ARTIFACT(clause))
            continue
        clause = clause.rstrip("?")
        if _COMMAND.match(clause) or _UNSUPPORTED(clause):
            return "clarify"
        choices = {_topic(c.strip(), prior_artifact) for c in _ALTERNATIVE.split(clause)}
        prior_artifact = False
        choices.discard(None)
        if "clarify" in choices or len(choices) > 1:
            return "clarify"
        targets.update(choices)
    if len(targets) == 2:
        return "both"
    return next(iter(targets), "clarify")
