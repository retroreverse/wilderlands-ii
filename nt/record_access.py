"""Replace the mixed raw shard views with explicit shared record members."""
import re
import typed_data
from pathlib import Path
HERE=Path(__file__).resolve().parent

def apply(text):
    if 'p01_PART01_VIEW' in text:
        text=re.sub(r'typedef union p01_PART01_VIEW \{[^{}]*\} p01_PART01_VIEW;',
                    'typedef union wld_record_view p01_PART01_VIEW;',text)
        db=typed_data.TypeDB(int_size=4,default_pack=1); db.read((HERE/'WLDREC.H').read_text())
        offsets={}
        for name in ('wld_player','wld_room','wld_item_record','wld_user'):
            offsets[name]={off:member for off,member,kind in typed_data.layout(db.structs[name][-1],1)[0]}
        offsets['wld_room'][0xb4]='exit_requirements[0]'
        def category(expr):
            if '4353f0' in expr: return 'user','wld_user'
            if '41d6c8' in expr: return 'item','wld_item_record'
            if '41d6a8' in expr or expr=='r': return 'room','wld_room'
            return 'player','wld_player'
        def scalar(m):
            expr=m[1]; kind,record=category(expr); off=int(m[2],0)
            return '('+expr+')->'+kind+'.'+(offsets[record].get(off) or ('exit_requirements[%d]'%((off-0xb4)//4) if record=='wld_room' and 0xb4<=off<=0xc8 else None))
        # FIELD expansions have a deliberately parenthesized pointer expression.
        text=re.sub(r'\(([^()]+|\*p01_g_4353f0)\)->d\[\((0x[0-9a-f]+|\d+)\)/4\]',scalar,text)
        # A cast is needed only for the generic argument used by the visibility test.
        text=re.sub(r'\(\(p01_PART01_VIEW \*\)record\)->d\[\((0x[0-9a-f]+)\)/4\]',
                    lambda m:'((struct wld_player *)record)->'+offsets['wld_player'][int(m[1],16)],text)
        # Array subscript expressions contain nested FIELD expansions, so balance brackets.
        pattern=re.compile(r'\b(p01_g_\w+|r)->d\[(0x[0-9a-f]+)/4\s*\+')
        while True:
            m=pattern.search(text)
            if not m: break
            start=m.end(); end=start; depth=1
            while depth:
                if text[end]=='[': depth+=1
                if text[end]==']': depth-=1
                end+=1
            expr=m[1]; off=int(m[2],16); kind,record=category(expr)
            field={('player',0x90):'items',('room',0x48):'monsters',('room',0x60):'health',('room',0x80):'items',('room',0x98):'charges'}[kind,off]
            text=text[:m.start()]+expr+'->'+kind+'.'+field+'['+text[start:end]+text[end:]
        # Character operations remain explicit byte views; their ABI is unchanged.
        text=re.sub(r'->c\b','->text',text)
    if 'p02_RECORD' in text:
        text=re.sub(r'typedef struct p02_RECORD \{[^{}]*\} p02_RECORD;',
                    'typedef union wld_record_view p02_RECORD;',text)
        # The shard used the room's +0x64 slot as the player's hit-point slot.
        text=text.replace('p->values[1]','p->player.hits')
        fields={'items':'monsters','values':'health','count':'monster_count','other_count':'item_count','other':'items','other_values':'charges'}
        text=re.sub(r'\b(p|room|p02_g_41d6a8|p02_g_41d6ac|p02_g_41d6b0)->('+ '|'.join(fields)+r')\b',
                    lambda m:m[1]+'->room.'+fields[m[2]],text)
    if 'p10_P10_ROOM' in text:
        text=re.sub(r'typedef struct p10_P10_ROOM \{[^{}]*\} p10_P10_ROOM;',
                    'typedef struct wld_room p10_P10_ROOM;',text)
        text=text.replace('(*room)->count','(*room)->monster_count')
    return text
