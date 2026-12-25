import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from dayone_field_parsing import parse_field
from form_configured_ocr import needs_specialist

class PartialDateReviewTests(unittest.TestCase):
    def test_preserves_missing_year_and_ambiguous_century(self):
        anchor={'field_id':'consultation_date','schema_rule':{'type':'date'}}
        for text,issue in [('12/3','INCOMPLETE_DATE_REQUIRES_REVIEW'),('12/3/24','AMBIGUOUS_CENTURY_REQUIRES_REVIEW')]:
            self.assertEqual(parse_field(text,anchor),(text,[issue]))
            self.assertFalse(needs_specialist([issue]))

    def test_typographic_digit_spacing_and_invalid_calendar_date(self):
        anchor={'field_id':'consultation_date','schema_rule':{'type':'date'}}
        self.assertEqual(parse_field('01/02/20 25',anchor),('2025-02-01',[]))
        self.assertEqual(parse_field('31/2/25',anchor)[1],['INVALID_OR_AMBIGUOUS_DATE'])

if __name__=='__main__':unittest.main()
