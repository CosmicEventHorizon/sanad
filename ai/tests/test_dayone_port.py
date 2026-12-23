import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ai/scripts'))
from dayone_field_parsing import apply_parsing,parse_field

class DayOnePortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets=ROOT/'app/src/main/assets'
        cls.bundles=json.loads((ROOT/'ai/model_packs/dayone_port.json').read_text())['forms']
        names=['RecordDetails','MotherHistory','Pregnancy','Delivery','MotherEarlyPP','NeonateEarlyPN','MotherLatePP','NeonateLatePN']
        cls.aliases={b['form_id']:n for b,n in zip(cls.bundles,names)}
        cls.bundles=[dict(b,form_id=n) for b,n in zip(cls.bundles,names)]

    def test_all_eight_forms_keep_every_detector_class_and_schema_field(self):
        self.assertEqual(8,len(self.bundles))
        for bundle in self.bundles:
            anchors=json.loads((self.assets/f'forms/{bundle["form_id"]}/anchors.json').read_text())['classes']
            source=json.loads((ROOT/f'ai/model_packs/dayone/forms_config/{bundle["source_form"]}/spec.json').read_text())
            self.assertEqual(set(range(len(source['classes']))),{a['class_id'] for a in anchors})
            expected=json.loads((self.assets/f'forms/{bundle["form_id"]}/template.json').read_text())['sections'][0]['fields']
            supported={f['id'] for f in expected if f.get('capture_supported') and 'fixed_value' not in f}
            captured={a['field_id'] for a in anchors if a['field_type']!='geometry'}
            self.assertTrue(supported <= captured)
            ids=[a['field_id'] for a in anchors if a['field_type']!='geometry']
            self.assertEqual(len(ids),len(set(ids)))

    def test_capture_coordinates_match_schema_capture_map(self):
        capture=json.loads((ROOT/'schema/capture_map.json').read_text())
        for bundle in self.bundles:
            anchors=json.loads((self.assets/f'forms/{bundle["form_id"]}/anchors.json').read_text())['classes']
            for anchor in anchors:
                if anchor['field_type']=='geometry':continue
                expected=capture[bundle['form_id']][anchor['field_id']]
                self.assertTrue(any(item['class_id']==anchor['class_id'] and np.allclose(anchor['relative_crop'],item['relative_crop'],atol=1e-4) for item in expected),anchor['field_id'])

    def rule(self,form,key):
        form=self.aliases.get(form,form)
        key=key.replace('visits[','PregnancyVisit[')
        return next(a for a in json.loads((self.assets/f'forms/{form}/anchors.json').read_text())['classes'] if a['field_id']==key)

    def test_units_and_arabic_digits_are_parsed_without_digit_repair(self):
        weight=self.rule('early_postnatal_newborn','weight_g')
        self.assertEqual(('3485',[]),parse_field('٣٤٨٥ g',weight))
        self.assertEqual(('3485',[]),parse_field('3.485 kg',weight))
        value,issues=parse_field('51789',weight)
        self.assertEqual('51789',value);self.assertTrue(issues)
        value,issues=parse_field('3485 mg',weight)
        self.assertEqual('3485 mg',value);self.assertTrue(issues)

    def test_date_specialist_output_gets_unambiguous_iso_date(self):
        anchor=self.rule('early_postnatal_newborn','consultation_date')
        self.assertEqual(('2026-04-19',[]),parse_field('١٩/٠٤/٢٠٢٦',anchor))
        value,issues=parse_field('31/02/2026',anchor)
        self.assertEqual('31/02/2026',value);self.assertTrue(issues)

    def test_only_an_explicit_pressure_pair_supplies_a_missing_component(self):
        anchors=[self.rule('current_pregnancy',f'visits[1].{side}_bp_mmhg') for side in ['systolic','diastolic']]
        report={'fields':[dict(field_id=anchors[0]['field_id'],value='104/74',confidence=.9,ocr_route='numeric'),dict(field_id=anchors[1]['field_id'],value='',confidence=0)]}
        apply_parsing(report,anchors)
        self.assertEqual(['104','74'],[f['value'] for f in report['fields']])
        apply_parsing(report,anchors)
        self.assertEqual(['104','74'],[f['value'] for f in report['fields']])

    def test_narrative_has_no_expected_answer_replacements(self):
        anchor=self.rule('pregnancy_monitoring','province')
        self.assertEqual(('keinitra',[]),parse_field('keinitra',anchor))

if __name__=='__main__':unittest.main()
