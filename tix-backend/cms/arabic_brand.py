"""Shared Arabic display-brand normalization; preserves URLs and English-only text."""
import re

BRAND = 'وان بوكس أوفيس'
# وان / ون / 1 / ١ + بوكس + اوفيس / أوفيس / اوفس / أوفس — but not the correct spelling itself.
VARIANT = re.compile(r'(?:وان|ون|1|١)\s*بوكس\s*(?:اوفيس|أوفيس|اوفس|أوفس)')

# The Latin name inside Arabic prose ("لماذا يثق المشجعون في 1BoxOffice"); never in a domain, email
# or URL (www.1boxoffice.com, support@1boxoffice.com, /1boxoffice/).
LATIN = re.compile(r'(?<![\w./@-])1\s?Box\s?Office(?![\w@/-])(?!\.[A-Za-z])', re.IGNORECASE)
ARABIC = re.compile(r'[\u0600-\u06FF]')


def fixed(text):
    text = VARIANT.sub(lambda m: BRAND if m.group(0) != BRAND else m.group(0), text or '')
    # Legacy event titles sometimes already contain the generated ticket prefix.
    text = re.sub(r'(?<!\w)تذاكر(?:\s+تذاكر)+(?!\w)', 'تذاكر', text)
    return LATIN.sub(BRAND, text) if ARABIC.search(text) else text

