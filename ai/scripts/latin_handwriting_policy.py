"""Conservative second-reader selection, shared by evaluation and production parity."""
import re,unicodedata

def coherent_latin(text):
 return any(c.isalpha() for c in text) and all('LATIN' in unicodedata.name(c,'') for c in text if c.isalpha()) and '\ufffd' not in text

def attempt(text,confidence):return confidence<.85 and len(text)>=2 and coherent_latin(text)

def accept(original,confidence,candidate,candidate_confidence):
 return candidate!=original and attempt(original,confidence) and candidate_confidence>=.95 and candidate_confidence>=confidence+.1 and coherent_latin(candidate) and sum(c.isalpha() for c in candidate)>=2 and len(original)*.6<=len(candidate)<=len(original)*1.6 and re.findall(r'\d+',original)==re.findall(r'\d+',candidate)
