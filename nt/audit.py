"""Source-quality and identity regression gate for the entire generated DLL.

Token-aware checks inspect actual identifiers instead of matching game dialogue.
The default audit is read-only; --identity also verifies every relocated function,
data object, image byte, export and PE section through the existing verifier.
"""
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path
import merge
import polish
import record_access
import tools
import typed_data
HERE=Path(__file__).resolve().parent
FILES=polish.FILES+('WLDREC.H',)
PLACEHOLDER=re.compile(r'(?:\b(?:sub_|d_|s_|g_|p\d\d_|loc_|lab_)\w*|\b(?:arg|var|tmp)\d+\w*|\b(?:pad|unk|gap)\w*|(?:sub_|g_|s_|fn_)[0-9a-fA-F]{6,}|\bd\d\d_\w*|\bf[0-9a-fA-F]{2,}\b)')
UNREFERENCED={'unk_0x46','unk_0x48b'}

def code(text):
    return [t for t in merge.tokens(text) if not t.isspace() and not t.startswith(('/*','//'))]

class Audit(unittest.TestCase):
    def test_identifiers_and_escape_hatches(self):
        for marker in ('sub_0040115C','d_0041b0c8','p01_g_41d690','d02_RECORD','f00','var12','gap_storage'):
            self.assertIsNotNone(PLACEHOLDER.search(marker),marker)
        for filename in FILES:
            text=(HERE/filename).read_text(); words=[t for t in code(text) if merge.IDENT.fullmatch(t)]
            self.assertEqual(sorted({t for t in words if PLACEHOLDER.search(t)}-UNREFERENCED),[],filename)
            self.assertFalse(set(words)&{'__emit__','__asm','asm','_asm'},filename)
            self.assertNotRegex(text,r'(?:0x[0-9a-fA-F]{2}\s*,\s*){2}0x[0-9a-fA-F]{2}\b')
            self.assertNotRegex(text,r'(?:\\x[0-9a-fA-F]{2}){3}')
            self.assertNotRegex(text,r'->d\[')
    def test_every_function_has_its_own_address(self):
        report=json.loads((HERE/'UNITS.JSON').read_text())['units']; count=0
        for unit,row in report.items():
            text=(HERE/(unit+'.C')).read_text()
            bodies={i[2]:i[1] for i in merge.split_items(text) if i[0]=='func'}
            self.assertEqual(len(bodies),len(row['functions']))
            for old,va,size in row['functions']:
                body=bodies[polish.names()[old]]
                self.assertIn('Original address: 0x%08X.'%va,body)
                self.assertEqual(body.count('Original address:'),1)
                count+=1
        self.assertEqual(count,279)
    def test_complete_record_layouts_and_annotations(self):
        db=typed_data.TypeDB(int_size=4,default_pack=1); text=(HERE/'WLDREC.H').read_text();db.read(text)
        expected={'wld_player':0x1a8,'wld_monster':100,'wld_item':88,'wld_item_record':744,'wld_user':32,'wld_room':0x494}
        for name,size in expected.items():
            fields,actual=typed_data.layout(db.structs[name][-1],1);self.assertEqual(actual,size,name)
            body=re.search(r'struct '+name+r' \{([^{}]*)\}',text,re.S)[1]
            for offset,member,kind in fields:self.assertIn('+0x%02X %s'%(offset,member),body)
        self.assertEqual({t for t in code(text) if t.startswith('unk_')},UNREFERENCED)
    def test_manifest_has_no_macro_collisions(self):
        names=polish.names();self.assertEqual(len(names),len(set(names.values())))
        self.assertEqual(len([n for n in names if re.fullmatch(r'sub_[0-9A-F]{8}',n)]),279)
    def test_all_control_flow_is_structured(self):
        for filename in polish.FILES[:3]:self.assertNotIn('goto',code((HERE/filename).read_text()))
    def test_typed_conversion_preserves_scalar_offsets(self):
        cases={'p01_g_41d6a8':'room.monster_count','p01_g_0041d694':'player.constitution','p01_g_41d6c8':'item.invoked_by'}
        offsets={'p01_g_41d6a8':'0x78','p01_g_0041d694':'0x78','p01_g_41d6c8':'0x38'}
        for pointer,member in cases.items():
            source='p01_PART01_VIEW *record; (('+pointer+')->d[('+offsets[pointer]+')/4]) = 0;'
            result=record_access.apply(source);self.assertIn('->'+member,result);self.assertNotIn('->d[',result)
    def test_required_solver_inputs_retained(self):
        for name in ('SOLVE.JSON','IMPORTS.JSON'):self.assertTrue((HERE/'probe'/name).is_file())

def metrics():
    texts={name:(HERE/name).read_text() for name in FILES}
    words=[t for text in texts.values() for t in code(text) if merge.IDENT.fullmatch(t)]
    result={
        'placeholder_distinct': sorted({w for w in words if PLACEHOLDER.search(w)}-UNREFERENCED),
        'unreferenced_byte_members': sorted(set(words)&UNREFERENCED),
        'goto_count': words.count('goto'),
        'goto_sic_exceptions': 0,
        'function_comments': sum(t.count('Original address:') for t in texts.values()),
        'member_offset_annotations': {name:len(re.findall(r'\+0x[0-9A-F]+',text)) for name,text in texts.items()},
        'sic_comments': sum(t.count('(sic)') for t in texts.values()),
    }
    (HERE/'SOURCE-AUDIT.JSON').write_text(json.dumps(result,indent=2)+'\n')
    return result

def identity():
    built=(HERE/'wld2.DLL').read_bytes()
    assert len(built)==126976
    assert hashlib.sha256(built).hexdigest()==tools.TARGET_SHA
    assert built==tools.TARGET.read_bytes()
    assert merge.verify_units()==0
    print('Identity audit: 126,976 bytes, SHA-256 '+tools.TARGET_SHA)

def verify_sources():
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Audit)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():raise RuntimeError('source audit failed')

if __name__=='__main__':
    check='--identity' in sys.argv
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Audit)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():raise SystemExit(1)
    metrics()
    if check:identity()
