"""Final source presentation pass, driven by the checked-in naming manifest.

The object reader restores provenance names for the existing relocation verifier.
No object code or linked image is rewritten.
"""
import json
import re
from pathlib import Path
import merge
import typed_data
HERE=Path(__file__).resolve().parent
FILES=('W2A.C','W2B.C','W2C.C','WDATA.C','WDATA.H')

def names():
    table=json.loads((HERE/'names.json').read_text())
    assert len(table)==len(set(table.values())), 'identifier collision in names.json'
    return table

def original_object(obj):
    reverse={'_'+v:'_'+k for k,v in names().items()}
    obj['publics']={reverse.get(k,k):v for k,v in obj['publics'].items()}
    for f in obj['fixups']:
        if f['target_method']==2:
            f['target']=reverse.get(f['target'],f['target'])
    return obj

def annotate_fields(text):
    db=typed_data.TypeDB(int_size=4,default_pack=1)
    db.read(text)
    def fields(m):
        st=db.structs[m[1]][-1]
        layout,_=typed_data.layout(st,st.pack)
        offsets={name:offset for offset,name,kind in layout}
        rows=[]
        for decl in m[2].split(';'):
            decl=re.sub(r'/\*.*?\*/','',decl,flags=re.S).strip()
            if not decl: continue
            members=[w for w in re.findall(r'\b\w+\b',decl) if w in offsets]
            rows.append('  /* '+', '.join('+0x%02X %s'%(offsets[w],w) for w in members)+' */ '+decl+';')
        return 'struct '+m[1]+' {\n'+'\n'.join(rows)+'\n};'
    return re.sub(r'struct (\w+)\s*\{([^{}]*)\};',fields,text)

def apply():
    table=names()
    functions={n:va for r in json.loads((HERE/'UNITS.JSON').read_text())['units'].values() for n,va,_ in r['functions']}
    for filename in FILES:
        path=HERE/filename
        import record_access
        text=record_access.apply(path.read_text())
        if filename.startswith('W2'):
            parsed={i[2]:i for i in merge.split_items(text) if i[0]=='func'}
            def comment(m):
                va=int(m[1],16); fn=next(n for n,a in functions.items() if a==va)
                purpose=table[fn].replace('_',' ').capitalize()+'.'
                # Parameter names and observed actions come from the verified body.
                item=parsed[fn]
                body=item[1]; signature=item[3]
                params=signature[signature.index('(')+1:signature.rfind(')')].strip()
                params=merge.rename(params,table)
                detail='Uses the current session context.' if params=='void' else 'Parameters: '+params+'.'
                effects=[]
                if re.search(r'(?:prfmsg|print_message|(?:sub_0041A01C|fn_41a01c))\(',body): effects.append('queues game messages')
                if re.search(r'(?:sub_0041A02E|fn_41a02e)\(',body): effects.append('flushes terminal output')
                if re.search(r'(?:sub_00419FE6|fn_419fe6)\(',body): effects.append('writes the selected database record')
                if fn in ('sub_0040CAF7','sub_00413703'):
                    detail+='\n * (sic) Tests the old wisdom before adding; the result can exceed 18.'
                return '/*\n * '+purpose+'\n * '+detail+('\n * '+', '.join(effects).capitalize()+'.' if effects else '')+'\n * Original address: 0x%08X.\n */'%va
            text=re.sub(r'/\* 0x([0-9a-f]+), part\d+ \*/',comment,text)
        text=merge.rename(text,table)
        text=text.replace('/* Borland reference counts select the target register allocation. */', '/* (sic) Repeated self-assignments preserve BCC32 reference counts and register allocation. */')
        text=text.replace('/* Preserve the observed stack local without imposing volatile reads. */','/* (sic) Taking the address keeps the comparison on the BCC32 stack without volatile loads. */')
        text=text.replace('/* These target routines retain an EBP frame under the calibrated flags. */','/* (sic) BCC32 -k keeps the original EBP frame for these routines. */')
        text=text.replace("Names prefixed pNN_ are a shard's own view of a",'Domain-prefixed aliases preserve each recovered ABI view of a')
        text=text.replace('Each object is named for its address.','Names and address provenance are recorded in names.json.')
        if filename=='WDATA.H':
            def descriptor(m):
                fields={'key':'name_words_1','handler':'name_words_2','access_level':'name_words_3','status_text':'name_words_4','detail_text':'name_words_5','help_text':'name_words_6','state_code':'name_word_7'}
                return 'struct module_descriptor_t {'+merge.rename(m[1],fields)+'};'
            text=re.sub(r'struct module_descriptor_t \{([^{}]*)\};',descriptor,text)
            text=annotate_fields(text)
        path.write_text(text)
