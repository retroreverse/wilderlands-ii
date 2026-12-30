"""Write recovered data as typed C definitions instead of byte arrays.

A generator describes named objects of a target image (address range, the
names the sources give them, relocated pointer cells).  This module decides
how each object is best written in C:

  * NUL-terminated text            char name[] = "...";
  * objects the sources declare    short tab[9] = {...};  struct x t[4] = {...};
  * relocated cells                char *menu[5] = {a, b, ...};  void (*f)() = fn;
  * tables with a regular shape    struct name_row { char *f00; long f04; } name[N]
  * zero storage                   unsigned char name[N] = {0};
  * anything else                  unsigned char name[N] = { 0x.., ... };

Every definition states exactly the bytes of the image; nothing is guessed
about values.  The module never prints the image's text.
"""
import bisect
import re
import struct


class Misfit(Exception):
    """A declared type does not describe the bytes of an object."""


class ParseError(Exception):
    pass


# ---------------------------------------------------------------- C text

SIMPLE = {7: '\\a', 8: '\\b', 9: '\\t', 10: '\\n', 12: '\\f', 13: '\\r',
          0x22: '\\"', 0x5c: '\\\\'}
TEXT_BYTES = frozenset(range(0x20, 0x7f)) | {7, 8, 9, 10, 12, 13, 27}


def is_text(blob, declared=False):
    """Printable text, ANSI escapes and code-page line art.  declared: the sources say the
    storage is characters, so any terminated run of mostly printable bytes is text."""
    if not blob:
        return False
    plain = high = 0
    for byte in blob:
        if byte in TEXT_BYTES:
            plain += 1
        elif byte >= 0x80:
            high += 1
        elif byte == 0 or not declared:
            return False
    if declared:
        return (plain + high) * 2 >= len(blob) or len(blob) <= 2
    return plain * 2 >= len(blob)


def c_chunks(body, width=72):
    """The pieces of one C string literal (adjacent literals), unquoted."""
    out, cur = [], ''
    for i, byte in enumerate(body):
        if byte in SIMPLE:
            piece = SIMPLE[byte]
        elif byte == 0x3f and i and body[i - 1] == 0x3f:
            piece = '\\?'                    # never spell a trigraph
        elif 0x20 <= byte < 0x7f:
            piece = chr(byte)
        else:
            piece = '\\%03o' % byte          # three digits: nothing can follow into it
        cur += piece
        if (byte == 10 and i + 1 < len(body)) or len(cur) >= width:
            out.append(cur)
            cur = ''
    if cur or not out:
        out.append(cur)
    return out


def c_string(body, indent='    '):
    chunks = c_chunks(body)
    if len(chunks) == 1:
        return '"' + chunks[0] + '"'
    return '\n' + '\n'.join(indent + '"' + chunk + '"' for chunk in chunks)


def c_bytes(blob, indent='  '):
    rows = [', '.join('0x%02x' % byte for byte in blob[i:i + 16])
            for i in range(0, len(blob), 16)]
    if len(rows) == 1:
        return '{ ' + rows[0] + ' }'
    return '{\n' + ',\n'.join(indent + row for row in rows) + '\n}'


def c_int(value, size, signed):
    if signed and value >= 1 << (8 * size - 1):
        value -= 1 << (8 * size)
    if signed or value < 65536:
        text = str(value)
    else:
        text = '0x%x' % value
    if size == 4 and not -32768 <= value < 32768:
        text += 'L' if signed or value < 0x80000000 else 'UL'
    return text


def c_float(blob):
    fmt = '<f' if len(blob) == 4 else '<d'
    value = struct.unpack(fmt, blob)[0]
    if value != value or value in (float('inf'), float('-inf')) or (value == 0 and any(blob)):
        raise Misfit('not a plain finite number')
    for digits in range(1, 18):
        text = repr(float('%.*g' % (digits, value)))      # shortest form that gives these bytes
        if struct.pack(fmt, float(text)) == blob:
            break
    else:
        raise Misfit('no decimal form')
    if 'e' in text or 'E' in text:
        mantissa, exponent = text.lower().split('e')
        text = '%se%d' % (mantissa if '.' in mantissa else mantissa + '.0', int(exponent))
    return text + ('f' if len(blob) == 4 else '')


# ---------------------------------------------------------------- C types

class Struct:
    def __init__(self, tag, members, pack, union=False):
        self.tag, self.members, self.pack, self.union = tag, members, pack, union
        self.typedef = None

    @property
    def ref(self):
        return self.typedef or ('struct ' + self.tag if self.tag else None)


BUILTIN = {'signed', 'unsigned', 'char', 'short', 'int', 'long', 'float', 'double', 'void'}
SKIP_WORDS = {'const', 'volatile', 'far', '_far', '__far', 'huge', 'cdecl', '_cdecl', '__cdecl',
              'pascal', '_export', '__export', 'register', 'auto', '_loadds', '__loadds'}
STORAGE = {'extern', 'static', 'typedef'}
TOKEN = re.compile(r'\s*(?:(@pack -?\d+)|([A-Za-z_]\w*)|(0[xX][0-9a-fA-F]+[uUlL]*|\d+[uUlL]*)|'
                   r'("(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\')|(\.\.\.|\S))')


def builtin(words, int_size):
    words = [w for w in words]
    unsigned = 'unsigned' in words
    if 'void' in words:
        return ('void',)
    if 'char' in words:
        return ('int', 'unsigned char' if unsigned else 'signed char' if 'signed' in words else 'char', 1, not unsigned)
    if 'float' in words:
        return ('flt', 'float', 4)
    if 'double' in words:
        if 'long' in words:
            raise ParseError('long double')
        return ('flt', 'double', 8)
    if 'short' in words:
        return ('int', 'unsigned short' if unsigned else 'short', 2, not unsigned)
    if 'long' in words:
        return ('int', 'unsigned long' if unsigned else 'long', 4, not unsigned)
    return ('int', 'unsigned' if unsigned else 'int', int_size, not unsigned)


class TypeDB:
    """Declarations read from C sources: extern objects, structures, typedefs."""

    def __init__(self, int_size=4, default_pack=1):
        self.int_size, self.default_pack = int_size, default_pack
        self.typedefs = {}
        self.structs = {}
        self.decls = {}

    def read(self, text):
        text = re.sub(r'/\*.*?\*/', ' ', text, flags=re.S)
        text = re.sub(r'//[^\n]*', ' ', text)
        text = text.replace('\\\n', ' ')
        lines = []
        stack, pack = [], self.default_pack
        for line in text.split('\n'):
            s = line.strip()
            if not s.startswith('#'):
                lines.append(line)
                continue
            m = re.match(r'#\s*pragma\s+pack\s*\(\s*(push\s*,\s*)?(\d*|pop)\s*\)', s)
            if m:
                if m.group(1):
                    stack.append(pack)
                if m.group(2) == 'pop':
                    pack = stack.pop() if stack else self.default_pack
                else:
                    pack = int(m.group(2)) if m.group(2) else self.default_pack
                lines.append('@pack %d' % pack)
                continue
            m = re.match(r'#\s*pragma\s+option\b.*?\s-a(\d|-)?(?=\s|$)', s)
            if m:
                pack = 1 if m.group(1) == '-' else int(m.group(1) or 2)
                lines.append('@pack %d' % pack)
        toks = [next(g for g in m.groups() if g is not None) for m in TOKEN.finditer('\n'.join(lines))]
        self.toks, self.i, self.pack = toks, 0, self.default_pack
        while self.i < len(toks):
            start = self.i
            try:
                self.statement()
            except (ParseError, IndexError):
                self.i = start
                self.skip_statement()

    # -- token helpers
    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else ''

    def take(self, expect=None):
        tok = self.peek()
        if expect is not None and tok != expect:
            raise ParseError('expected %s, found %s' % (expect, tok))
        self.i += 1
        return tok

    def balanced(self, open_, close):
        depth = 0
        while True:
            tok = self.take()
            if tok == '':
                raise ParseError('unbalanced')
            if tok == open_:
                depth += 1
            elif tok == close:
                depth -= 1
                if depth == 0:
                    return

    def skip_statement(self):
        depth = 0
        while self.i < len(self.toks):
            tok = self.take()
            if tok.startswith('@pack'):
                self.pack = int(tok.split()[1])
            elif tok == '{':
                depth += 1
            elif tok == '}':
                depth -= 1
                if depth <= 0:
                    if self.peek() == ';':
                        self.take()
                    return
            elif tok == ';' and depth <= 0:
                return

    # -- grammar
    def statement(self):
        tok = self.peek()
        if tok.startswith('@pack'):
            self.pack = int(self.take().split()[1])
            return
        if tok == ';':
            self.take()
            return
        storage = set()
        while self.peek() in STORAGE or self.peek() in SKIP_WORDS:
            storage.add(self.take())
        base = self.specifiers('extern' in storage)
        if self.peek() == ';':
            self.take()
            return
        while True:
            name, kind, func = self.declarator(base)
            if self.peek() == '{':
                self.balanced('{', '}')
                return
            if self.peek() == '=':
                depth = 0
                while not (depth == 0 and self.peek() in (',', ';')):
                    tok = self.take()
                    if tok == '':
                        raise ParseError('initializer')
                    depth += tok in '{([' and len(tok) == 1
                    depth -= tok in '})]' and len(tok) == 1
            if name and not func:
                if 'typedef' in storage:
                    self.typedefs[name] = kind
                    if kind[0] == 'struct' and kind[1].typedef is None and not kind[1].tag:
                        kind[1].typedef = name
                else:
                    self.decls.setdefault(name, [])
                    if kind not in self.decls[name]:
                        self.decls[name].append(kind)
            if self.take() == ';':
                return
            if self.toks[self.i - 1] != ',':
                raise ParseError('declarator list')

    def specifiers(self, unknown=False):
        """unknown: a name that is no type here still names one (a library's), in an extern."""
        words = []
        result = None
        while True:
            tok = self.peek()
            nxt = self.toks[self.i + 1] if self.i + 1 < len(self.toks) else ''
            if unknown and result is None and not words and tok not in self.typedefs \
                    and tok not in BUILTIN and tok not in SKIP_WORDS and tok not in STORAGE \
                    and tok not in ('struct', 'union', 'enum', '__declspec', 'near', '_near', '__near') \
                    and re.fullmatch(r'[A-Za-z_]\w*', tok) and (nxt == '*' or re.fullmatch(r'[A-Za-z_]\w*', nxt)):
                self.take()
                result = ('opaque', tok)
                continue
            if tok in SKIP_WORDS or tok in STORAGE:
                self.take()
            elif tok == '__declspec':
                self.take()
                self.balanced('(', ')')
            elif tok in ('struct', 'union'):
                self.take()
                tag = None
                if re.match(r'[A-Za-z_]', self.peek()) and self.peek() not in ('{',):
                    tag = self.take()
                if self.peek() == '{':
                    members = self.members()
                    result = ('struct', Struct(tag, members, self.pack, tok == 'union'))
                    if tag:
                        self.structs.setdefault(tag, [])
                        self.structs[tag].append(result[1])
                elif tag in self.structs:
                    result = ('struct', self.structs[tag][-1])
                else:
                    result = ('opaque', 'struct ' + tag)
            elif tok in BUILTIN:
                words.append(self.take())
            elif tok in ('near', '_near', '__near'):
                self.take()
                self.near = True
            elif result is None and not words and tok in self.typedefs:
                self.take()
                result = self.typedefs[tok]
            else:
                break
        if words:
            if result is not None:
                raise ParseError('mixed specifiers')
            result = builtin(words, self.int_size)
        if result is None:
            raise ParseError('no type at ' + self.peek())
        return result

    def members(self):
        self.take('{')
        out = []
        while self.peek() != '}':
            if self.peek().startswith('@pack'):
                self.take()
                continue
            base = self.specifiers()
            while True:
                name, kind, func = self.declarator(base)
                if func or self.peek() == ':' or not name:
                    raise ParseError('member')
                out.append((name, kind))
                if self.take() == ';':
                    break
                if self.toks[self.i - 1] != ',':
                    raise ParseError('member list')
        self.take('}')
        return out

    def pointee(self, kind):
        if kind[0] in ('int', 'flt'):
            return kind[1]
        if kind == ('void',):
            return 'void'
        if kind[0] == 'struct' and kind[1].tag:
            return 'struct ' + kind[1].tag
        if kind[0] == 'opaque' and kind[1].startswith('struct '):
            return kind[1]
        if kind[0] == 'ptr' and not kind[3]:
            return kind[1] + ' *'
        return 'void'

    def stars(self, kind):
        """Pointer levels.  A `near` binds to what follows it: before a `*` it makes that
        pointer near (two bytes: not handled), before the name it only places the object."""
        while self.peek() == '*' or self.peek() in SKIP_WORDS or self.peek() in ('near', '_near', '__near'):
            tok = self.take()
            if tok == '*':
                if self.near:
                    raise ParseError('near pointer')
                kind = ('ptr', self.pointee(kind), 4, False)
            elif tok in ('near', '_near', '__near'):
                self.near = True
        self.near = False
        return kind

    def dims(self):
        out = []
        while self.peek() == '[':
            self.take()
            expr = ''
            while self.peek() != ']':
                tok = self.take()
                if not re.fullmatch(r'0[xX][0-9a-fA-F]+[uUlL]*|\d+[uUlL]*|[-+*/()]', tok):
                    raise ParseError('array bound')
                expr += re.sub(r'[uUlL]+$', '', tok) if tok[0].isdigit() else tok
            self.take(']')
            out.append(int(eval(expr.replace('/', '//'), {'__builtins__': {}})) if expr else None)
        return out

    near = False

    def declarator(self, base):
        kind = self.stars(base)
        func = False
        name = None
        if self.peek() == '(':
            self.take()
            inner_stars = 0
            while self.peek() == '*' or self.peek() in SKIP_WORDS or self.peek() in ('near', '_near', '__near'):
                inner_stars += self.take() == '*'
            name = self.take()
            if not re.fullmatch(r'[A-Za-z_]\w*', name):
                raise ParseError('declarator name')
            dims = self.dims()
            self.take(')')
            if self.peek() != '(' or inner_stars != 1:
                raise ParseError('declarator shape')
            self.balanced('(', ')')
            kind = ('ptr', 'void', 4, True)
        else:
            name = self.take()
            if not re.fullmatch(r'[A-Za-z_]\w*', name) or name in BUILTIN:
                raise ParseError('declarator name ' + name)
            dims = self.dims()
            if self.peek() == '(':
                self.balanced('(', ')')
                func = True
        for n in reversed(dims):
            kind = ('arr', kind, n)
        return name, kind, func


def natural_align(kind, int_size=4):
    if kind[0] == 'int':
        return kind[2]
    if kind[0] == 'flt':
        return kind[2]
    if kind[0] == 'ptr':
        return kind[2]
    if kind[0] == 'arr':
        return natural_align(kind[1])
    if kind[0] == 'struct':
        return max([natural_align(t) for _, t in kind[1].members] or [1])
    raise Misfit('no layout for ' + kind[0])


def align_of(kind, pack):
    if kind[0] == 'struct':
        return min(pack, max([align_of(t, pack) for _, t in kind[1].members] or [1]))
    if kind[0] == 'arr':
        return align_of(kind[1], pack)
    return min(pack, natural_align(kind))


def size_of(kind, pack):
    if kind[0] in ('int', 'flt', 'ptr'):
        return kind[2]
    if kind[0] == 'arr':
        if kind[2] is None:
            raise Misfit('unsized array')
        return kind[2] * size_of(kind[1], pack)
    if kind[0] == 'struct':
        return layout(kind[1], pack)[1]
    raise Misfit('no size for ' + kind[0])


def layout(st, pack):
    """[(offset, name, type)], size of a structure under a packing."""
    out, pos, widest = [], 0, 1
    for name, kind in st.members:
        a = align_of(kind, pack)
        n = size_of(kind, pack)
        widest = max(widest, a)
        if st.union:
            out.append((0, name, kind))
            pos = max(pos, n)
            continue
        pos = (pos + a - 1) // a * a
        out.append((pos, name, kind))
        pos += n
    if st.union:
        raise Misfit('union')
    return out, (pos + widest - 1) // widest * widest


def declare(kind, name, far=''):
    if kind[0] in ('int', 'flt'):
        return kind[1] + ' ' + name
    if kind[0] == 'ptr':
        if kind[3]:
            return 'void (%s*%s)()' % (far, name)
        return '%s%s%s*%s' % (kind[1], '' if kind[1].endswith('*') else ' ', far, name)
    if kind[0] == 'arr':
        return declare(kind[1], '%s[%s]' % (name, '' if kind[2] is None else kind[2]), far)
    if kind[0] == 'struct':
        return kind[1].ref + ' ' + name
    raise Misfit('cannot declare ' + kind[0])


def element(kind):
    while kind[0] == 'arr':
        kind = kind[1]
    return kind


VAGUE = re.compile(r'^(unk|unknown|pad|reserved|field|gap|opaque|prefix|_)|_[0-9a-f]{2,}$|[0-9a-f]{2,}$')


def vague_members(st):
    """How many members of a structure have a placeholder name."""
    count = 0
    for name, kind in st.members:
        base = element(kind)
        if base[0] == 'struct':
            count += vague_members(base[1])
        elif VAGUE.search(name):
            count += 1
    return count


def order_hints(kinds):
    """Declared types of one object, the most telling first: a structure or a number
    describes more than character storage does."""
    def rank(kind):
        base = element(kind)
        if base[0] == 'struct':
            return 0
        if base[0] in ('ptr', 'flt'):
            return 1
        if base[0] == 'int':
            return 3 if base[2] == 1 else 2
        return 9
    return sorted(kinds, key=rank)


# ---------------------------------------------------------------- atoms

CHAR = ('int', 'char', 1, True)
UNKNOWN_PTR = ('ptr', None, 4, None)     # a relocated cell whose pointer type the targets decide


class Atom:
    """One C definition: [addr, addr+size) of the image."""
    align = 1
    pad = False          # zero bytes the compiler may produce itself before an aligned object
    is_array = True
    is_char = False      # the name is a char pointer in an expression
    category = 'raw'

    def __init__(self, name, addr, size):
        self.name, self.addr, self.size = name, addr, size

    def extern(self, unit):
        return 'extern unsigned char %s[];' % self.name

    def forward(self, unit):
        """The object's declaration with its size, for a unit that names before it defines."""
        return self.extern(unit).replace('[]', '[%d]' % self.size, 1) if self.is_array and not isinstance(self, (Typed, Bss)) \
            else self.extern(unit)


class Text(Atom):
    category = 'string'
    is_char = True

    def __init__(self, name, addr, size, body):
        Atom.__init__(self, name, addr, size)
        self.body = body

    def extern(self, unit):
        return 'extern char %s[];' % self.name

    def define(self, unit):
        bound = '' if self.size == len(self.body) + 1 else str(self.size)
        return 'char %s[%s] = %s;' % (self.name, bound, c_string(self.body))


class Zero(Atom):
    category = 'zero'

    def __init__(self, name, addr, size, char=False):
        Atom.__init__(self, name, addr, size)
        self.is_char = char

    def extern(self, unit):
        return 'extern %s %s[];' % ('char' if self.is_char else 'unsigned char', self.name)

    def define(self, unit):
        if self.is_char and self.size == 1:
            return 'char %s[] = "";' % self.name
        return '%s %s[%d] = {0};' % ('char' if self.is_char else 'unsigned char', self.name, self.size)


class Raw(Atom):
    def define(self, unit):
        return 'unsigned char %s[%d] = %s;' % (self.name, self.size,
                                               c_bytes(unit.get(self.addr, self.addr + self.size)))


class Typed(Atom):
    """An object written with a type of its own (scalar, array, structure, pointers)."""

    def __init__(self, name, addr, size, kind, category, pack=1):
        Atom.__init__(self, name, addr, size)
        self.category, self.pack = category, pack
        self.retype(kind)

    def retype(self, kind):
        self.kind = kind
        self.is_array = kind[0] == 'arr'
        self.is_char = kind[0] == 'arr' and kind[1][:2] == CHAR[:2]

    def extern(self, unit):
        return 'extern ' + unit.decl(self.kind, self.name) + ';'

    def define(self, unit):
        return unit.decl(self.kind, self.name) + ' = ' + unit.value(self.kind, self.addr, self.pack, top=True) + ';'


class Bss(Atom):
    category = 'bss'

    def __init__(self, name, addr, size, kind=None):
        Atom.__init__(self, name, addr, size)
        self.kind = kind
        self.is_array = kind is None or kind[0] == 'arr'
        self.is_char = kind is not None and kind[0] == 'arr' and kind[1][:2] == CHAR[:2]
        if kind is not None:
            self.category = 'bss typed'

    def text(self, unit):
        if self.kind is None:
            return 'unsigned char %s[%d]' % (self.name, self.size)
        return unit.decl(self.kind, self.name)

    def extern(self, unit):
        return 'extern ' + self.text(unit) + ';'

    def define(self, unit):
        return self.text(unit) + ';'


class Target:
    """What a relocated cell points at: ('code', C expression, declaration), ('data', address),
    or ('lazy', function giving (C expression, it is a char pointer) when the unit is written)."""

    def __init__(self, kind, value, decl=None):
        self.kind, self.value, self.decl = kind, value, decl


class Program:
    """All units of one image: atoms are shared, so pointers name their targets."""

    def __init__(self, get, relocs, autoname, external=None, far='', aligned=True, word=4):
        self.get, self.relocs, self.autoname, self.external = get, relocs, autoname, external
        self.far, self.aligned, self.word = far, aligned, word
        self.plain_pointers = False      # write `void *` for a pointer to a structure no unit defines
        self.atoms = {}
        self.starts = None
        self.stats = {}
        self.items = {}

    def register(self, atom):
        self.atoms[atom.addr] = atom
        self.starts = None

    def find(self, addr):
        if self.starts is None:
            self.starts = sorted(self.atoms)
        i = bisect.bisect_right(self.starts, addr) - 1
        if i >= 0:
            atom = self.atoms[self.starts[i]]
            if atom.addr <= addr < atom.addr + max(atom.size, 1):
                return atom
        return None


def paren(expr):
    return '(' + expr + ')' if ' ' in expr else expr


class Unit:
    """One translation unit of data definitions."""

    def __init__(self, program, pack=1, known_types=(), pack_option=None):
        self.p = program
        self.pack_option = pack_option or (lambda n: '#pragma option -a%d' % n)
        self.get, self.far = program.get, program.far
        self.pack = pack                 # the structure packing the unit is compiled with
        self.atoms = []
        self.known_types = set(known_types)
        self.type_text = []
        self.type_names = {}
        self.inferred = []
        self.externs = []
        self.notes = []

    def decl(self, kind, name):
        """A declaration in this unit.  A compiler that warns about a structure it is only
        shown a pointer to gets a plain pointer instead (Program.plain_pointers)."""
        return declare(self.plain(kind), name, self.far)

    def plain(self, kind):
        if not self.p.plain_pointers:
            return kind
        if kind[0] == 'arr':
            return ('arr', self.plain(kind[1]), kind[2])
        if kind[0] == 'ptr' and kind[1] and kind[1].startswith('struct ') and kind[1].rstrip(' *') not in self.type_names:
            return ('ptr', 'void' + kind[1][len(kind[1].rstrip(' *')):], kind[2], kind[3])
        return kind

    # ------------------------------------------------ classification
    def relocs_in(self, a, b):
        relocs = self.p.relocs
        return [r for r in range(a, b) if r in relocs]

    def keep(self, made):
        for atom in made:
            self.atoms.append(atom)
            self.p.register(atom)
        return made

    def add(self, name, start, end, hints=(), char=None):
        """A named initialised object [start, end).  hints: types the sources declare for it."""
        made = None
        # of the structures that describe the bytes, the one that names most of its members
        best = None
        for kind in hints:
            if element(kind)[0] != 'struct':
                continue
            for pack in self.packs(kind):
                try:
                    self.typed(name, start, end, kind, pack, commit=False)
                except Misfit as why:
                    self.notes.append('%s: %s' % (name, why))
                    continue
                score = vague_members(element(kind)[1])
                if best is None or score < best[0]:
                    best = (score, kind, pack)
                break
        if best:
            made = self.typed(name, start, end, best[1], best[2])
        for kind in hints:
            if made or element(kind)[0] == 'struct':
                continue
            try:
                made = self.typed(name, start, end, kind, 1)
            except Misfit as why:
                self.notes.append('%s: %s' % (name, why))
        if made is None:
            if char is None:
                char = any(element(k)[:2] == CHAR[:2] for k in hints)
            made = self.heuristic(name, start, end, char)
        return self.keep(made)

    def add_bss(self, name, start, end, hints=()):
        """Uninitialised storage."""
        made = None
        for kind in hints:
            try:
                made = self.bss_typed(name, start, end, kind)
                break
            except Misfit as why:
                self.notes.append('%s: %s' % (name, why))
        if made is None:
            made = [Bss(name, start, end - start)]
        return self.keep(made)

    def packs(self, kind):
        base = element(kind)
        if base[0] != 'struct':
            return [1]
        first = base[1].pack
        return [first] + [p for p in (4, 1, 2) if p != first]

    def object_align(self, kind, pack):
        """Where this compiler puts an object of the type: a scalar on its size, a
        structure on what its packing gives; character storage anywhere."""
        if not self.p.aligned:
            return 1
        base = element(kind)
        if base[0] == 'struct':
            return align_of(base, pack)
        return natural_align(base)

    def fit(self, kind, n, pack, split=False):
        """(type to define, bytes it covers) for an object of n bytes.  split: bytes that
        follow a declared object are another object, not more elements of it."""
        base = kind
        dims = []
        while base[0] == 'arr':
            dims.append(base[2])
            base = base[1]
        if base[0] not in ('int', 'flt', 'ptr', 'struct'):
            raise Misfit('no layout for the declared type')
        one = size_of(base, pack)
        if not dims:
            if one == n or (one < n and (split or n - one < 4)):
                return kind, one
            if n % one == 0:
                return ('arr', base, n // one), n          # declared as one, stored as several
            raise Misfit('%d bytes declared, %d stored' % (one, n))
        inner = one
        for d in dims[1:]:
            if d is None:
                raise Misfit('unsized inner array')
            inner *= d
        if dims[0] is not None and dims[0] * inner <= n and (split or n - dims[0] * inner < 4):
            count = dims[0]
        elif len(dims) == 1 or dims[0] is None:
            count = n // inner
            if count < 1 or n - count * inner >= 4:
                raise Misfit('%d bytes do not hold elements of %d' % (n, inner))
        else:
            raise Misfit('%d bytes declared, %d stored' % (dims[0] * inner, n))
        sized = base
        for d in reversed(dims[1:]):
            sized = ('arr', sized, d)
        return ('arr', sized, count), count * inner

    def typed(self, name, start, end, kind, pack, commit=True):
        n = end - start
        base = element(kind)
        if base[0] == 'int' and base[2] == 1:
            if not (kind[0] == 'arr' and kind[1][0] == 'arr' and kind[1][1][0] != 'arr'
                    and None not in (kind[2], kind[1][2]) and base[1] == 'char'):
                raise Misfit('character storage: written from its bytes')
        kind, used = self.fit(kind, n, pack, split=True)
        align = self.object_align(kind, pack)
        if start % align:
            raise Misfit('address %x is not aligned to %d' % (start, align))
        self.value(kind, start, pack, top=True, dry=True)          # raises Misfit
        if base[0] == 'struct':
            unnamed = self.unnamed_bytes(kind, start, pack)
            if unnamed * 4 > used:
                raise Misfit('the structure leaves %d of %d bytes unnamed' % (unnamed, used))
            if not commit:
                return None
            self.need_struct(base[1], pack)
        category = ('struct' if base[0] == 'struct' else 'pointer' if base[0] == 'ptr'
                    else 'string' if base[2] == 1 else 'scalar')
        atom = Typed(name, start, used, kind, category, pack)
        atom.align = align
        atoms = [atom]
        if used < n:
            if n - used < 4 and not any(self.get(start + used, end)):
                tail = Zero(self.p.autoname(start + used), start + used, n - used)
                tail.pad = True
                atoms.append(tail)
            else:
                # the declared object ends here; what follows has no name of its own
                atoms += self.heuristic(self.p.autoname(start + used), start + used, end)
        return atoms

    def unnamed_bytes(self, kind, addr, pack):
        """Bytes of character-array members that hold no text: a structure that is mostly
        such members says little about the object."""
        if kind[0] == 'arr':
            one = size_of(kind[1], pack)
            if kind[1][0] == 'int' and kind[1][2] == 1:
                body = bytes(self.get(addr, addr + kind[2])).rstrip(b'\0')
                return 0 if (not body or is_text(body)) and kind[2] <= 4 or (body and is_text(body)) else kind[2]
            return sum(self.unnamed_bytes(kind[1], addr + i * one, pack) for i in range(kind[2]))
        if kind[0] == 'struct':
            return sum(self.unnamed_bytes(member, addr + offset, pack)
                       for offset, _, member in layout(kind[1], pack)[0])
        return 0

    def bss_typed(self, name, start, end, kind):
        n = end - start
        base = element(kind)
        if base[0] == 'struct':
            raise Misfit('structure storage')
        kind, used = self.fit(kind, n, 1)
        align = self.object_align(kind, 1)
        if start % align:
            raise Misfit('address %x is not aligned to %d' % (start, align))
        atom = Bss(name, start, used, kind)
        atom.align = align
        atoms = [atom]
        if used < n:
            tail = Bss(self.p.autoname(start + used), start + used, n - used)
            tail.pad = True
            atoms.append(tail)
        return atoms

    def heuristic(self, name, start, end, char=False):
        """Text, zero storage, pointers and bytes of an object the sources give no fitting type."""
        if self.relocs_in(start, end):
            return self.record(name, start, end)
        atoms = []
        for what, a, b, body in self.pieces(start, end, char):
            n = name if a == start else self.p.autoname(a)
            if what == 'text':
                atoms.append(Text(n, a, b - a, body))
            elif what == 'zero':
                atoms.append(Zero(n, a, b - a, char or (b - a == 1 and b < end)))
            else:
                atoms.append(Raw(n, a, b - a))
        return atoms

    def pieces(self, start, end, declared=False):
        """Split bytes without pointers into text (with its zero fill), zero runs and other bytes."""
        blob = bytes(self.get(start, end))
        n = len(blob)
        out = []
        i = 0
        while i < n:
            if blob[i] == 0:
                j = i
                while j < n and blob[j] == 0:
                    j += 1
                if out and out[-1][0] == 'text':
                    out[-1][2] = start + j               # fill after text belongs to its array
                else:
                    out.append(['zero', start + i, start + j, None])
                i = j
                continue
            j = blob.find(b'\0', i)
            stop = n if j < 0 else j
            body = blob[i:stop]
            if is_text(body, declared):
                out.append(['text', start + i, start + (stop if j < 0 else stop + 1), body])
                i = stop if j < 0 else stop + 1
                continue
            # other bytes: up to the next run that reads as text, or a long zero run
            k = stop
            while k < n:
                if blob[k] == 0:
                    z = k
                    while z < n and blob[z] == 0:
                        z += 1
                    if z - k >= 8:
                        break
                    k = z
                    continue
                e = blob.find(b'\0', k)
                e = n if e < 0 else e
                if e - k >= 4 and e < n and is_text(blob[k:e], declared):
                    break
                k = e
            if out and out[-1][0] == 'raw':
                out[-1][2] = start + k
            else:
                out.append(['raw', start + i, start + k, None])
            i = k
        return out

    def record(self, name, start, end):
        """An object with relocated cells and no declared type: a pointer array, a table of
        records when the cells repeat at a fixed stride, one record otherwise."""
        n = end - start
        cells = [r - start for r in self.relocs_in(start, end)]
        if any(c + 4 > n for c in cells) or any(b - a < 4 for a, b in zip(cells, cells[1:])):
            raise ValueError('%s: overlapping pointer cells' % name)
        stride, count = n, 1
        for s in range(4, n // 2 + 1, 4 if self.p.word == 4 else 1):
            if n % s:
                continue
            pattern = [c for c in cells if c < s]
            if pattern and cells == [c + k * s for k in range(n // s) for c in pattern]:
                stride, count = s, n // s
                break
        pattern = [c for c in cells if c < stride]
        if pattern == list(range(0, stride, 4)) and (not self.p.aligned or start % 4 == 0):
            kind = ('arr', UNKNOWN_PTR, n // 4) if n > 4 else UNKNOWN_PTR
            atom = Typed(name, start, n, kind, 'pointer')
            atom.align = 4 if self.p.aligned else 1
            self.inferred.append(atom)
            return [atom]
        members = []
        pos = 0
        rows = [start + k * stride for k in range(count)]
        for cell in pattern + [stride]:
            if cell > pos:
                members += self.gap_members(rows, pos, cell)
            if cell < stride:
                members.append(('f%02x' % cell, UNKNOWN_PTR))
            pos = cell + 4
        st = Struct(name + ('_row' if count > 1 else '_t'), members, 1)
        kind = ('struct', st) if count == 1 else ('arr', ('struct', st), count)
        atom = Typed(name, start, n, kind, 'struct', 1)
        self.inferred.append(atom)
        return [atom]

    def gap_members(self, rows, a, b):
        """Members for the bytes [a, b) of every record of a table."""
        blobs = [bytes(self.get(r + a, r + b)) for r in rows]
        texts = [x.rstrip(b'\0') for x in blobs]
        if b - a >= 2 and all((not t or is_text(t)) and b'\0' not in t for t in texts) \
                and any(len(t) >= 2 for t in texts):
            return [('f%02x' % a, ('arr', CHAR, b - a))]
        out = []
        pos = a
        byte = ('int', 'unsigned char', 1, False)
        while pos < b:
            if self.p.word == 2:
                # a 16-bit record: words, wherever they lie
                if b - pos >= 2:
                    out.append(('f%02x' % pos, ('int', 'int', 2, True)))
                    pos += 2
                else:
                    out.append(('f%02x' % pos, byte))
                    pos += 1
            elif pos % 4 == 0 and b - pos >= 4:
                values = [int.from_bytes(self.get(r + pos, r + pos + 4), 'little') for r in rows]
                signed = all(v < 0x1000000 or v >= 0xff000000 for v in values)
                out.append(('f%02x' % pos, ('int', 'long' if signed else 'unsigned long', 4, signed)))
                pos += 4
            elif pos % 2 == 0 and (b - pos == 2 or (b - pos > 2 and pos % 4 == 2)):
                out.append(('f%02x' % pos, ('int', 'short', 2, True)))
                pos += 2
            else:
                stop = min(b, (pos // 4 + 1) * 4)
                out.append(('f%02x' % pos, ('arr', byte, stop - pos) if stop - pos > 1 else byte))
                pos = stop
        return out

    # ------------------------------------------------ structure definitions
    def need_struct(self, st, pack):
        if st.ref is None:
            raise Misfit('unnamed structure')
        if st.ref in self.known_types:
            return
        text = self.struct_text(st, True)
        if st.ref in self.type_names:
            if self.type_names[st.ref] != (pack, text):
                raise Misfit('two definitions of ' + st.ref)
            return
        for _, kind in st.members:
            base = element(kind)
            if base[0] == 'struct' and base[1].ref:
                self.need_struct(base[1], pack)
        self.type_names[st.ref] = (pack, text)
        self.type_text.append((pack, text))

    def struct_text(self, st, top):
        fields = []
        for name, kind in st.members:
            base = element(kind)
            if base[0] == 'struct' and not base[1].ref:
                inner = self.struct_text(base[1], False)
                fields.append(self.decl(self.rebase(kind, ('int', '@', 0, 0)), name).replace('@', inner) + ';')
            else:
                fields.append(self.decl(kind, name) + ';')
        body = '{ ' + ' '.join(fields) + ' }'
        if not top:
            return 'struct ' + body
        if st.typedef:
            return 'typedef struct ' + body + ' ' + st.typedef + ';'
        return 'struct ' + st.tag + ' ' + body + ';'

    def rebase(self, kind, base):
        if kind[0] == 'arr':
            return ('arr', self.rebase(kind[1], base), kind[2])
        return base

    # ------------------------------------------------ values
    def pointer(self, addr, want):
        """C expression for the relocated cell at addr; want: 'code', or the pointee's type."""
        target = self.p.relocs[addr]
        far = self.far
        if target.kind == 'code':
            if target.decl and target.decl not in self.externs:
                self.externs.append(target.decl)
            return target.value if want == 'code' else '(%s %s*)%s' % (want, far, target.value)
        expr, is_char = target.value() if target.kind == 'lazy' else self.address(target.value)
        if want == 'code':
            return '(void (%s*)())%s' % (far, paren(expr))
        if want == 'void' or (want == 'char' and is_char):
            return expr
        return '(%s %s*)%s' % (want, far, paren(expr))

    def address(self, where):
        """(C expression, it is a char pointer) for a data address."""
        atom = self.p.find(where)
        if atom is None:
            expr, is_char, decl = self.p.external(where)
            if decl and decl not in self.externs:
                self.externs.append(decl)
            return expr, is_char
        decl = atom.extern(self)
        if decl not in self.externs:
            self.externs.append(decl)
        delta = where - atom.addr
        if delta == 0:
            return (atom.name if atom.is_array else '&' + atom.name), atom.is_char
        if atom.is_char:
            return '%s + %d' % (atom.name, delta), True
        return '(char %s*)%s%s + %d' % (self.far, '' if atom.is_array else '&', atom.name, delta), True

    def target_is(self, addr):
        """'code', 'char' or 'void': what the cell at addr points at."""
        target = self.p.relocs[addr]
        if target.kind == 'code':
            return 'code'
        if target.kind == 'lazy':
            return 'char' if target.value()[1] else 'void'
        atom = self.p.find(target.value)
        if atom is None:
            return 'char' if self.p.external(target.value)[1] else 'void'
        return 'char' if atom.is_char or target.value != atom.addr else 'void'

    def value(self, kind, addr, pack, top=False, dry=False):
        """C initialiser for the bytes at addr as the type; Misfit when they are not one."""
        if kind[0] == 'int':
            if self.relocs_in(addr, addr + kind[2]):
                raise Misfit('a pointer inside a number')
            return c_int(int.from_bytes(self.get(addr, addr + kind[2]), 'little'), kind[2], kind[3])
        if kind[0] == 'flt':
            if self.relocs_in(addr, addr + kind[2]):
                raise Misfit('a pointer inside a number')
            return c_float(bytes(self.get(addr, addr + kind[2])))
        if kind[0] == 'ptr':
            inside = self.relocs_in(addr, addr + 4)
            if inside == [addr]:
                return '' if dry else self.pointer(addr, 'code' if kind[3] else kind[1])
            if inside or any(self.get(addr, addr + 4)):
                raise Misfit('a pointer cell without a relocation')
            return '0'
        if kind[0] == 'arr':
            elem, count = kind[1], kind[2]
            one = size_of(elem, pack)
            blob = bytes(self.get(addr, addr + one * count))
            relocated = self.relocs_in(addr, addr + one * count)
            if elem[:2] == CHAR[:2]:
                if relocated:
                    raise Misfit('a pointer inside text')
                body = blob.rstrip(b'\0')
                if not body:
                    return '""'
                if is_text(body) and b'\0' not in body:
                    return c_string(body, '      ')
            if not any(blob) and not relocated:
                return '{0}'
            values = [self.value(elem, addr + i * one, pack, dry=dry) for i in range(count)]
            if dry:
                return ''
            if elem[0] in ('int', 'flt'):
                if not top or sum(map(len, values)) + 2 * count <= 88:
                    return '{' + ', '.join(values) + '}'
                rows = [', '.join(values[i:i + 12]) for i in range(0, count, 12)]
                return '{\n    ' + ',\n    '.join(rows) + '\n}'
            if top and (elem[0] in ('struct', 'arr') or sum(map(len, values)) + 2 * count > 88):
                return '{\n    ' + ',\n    '.join(values) + '\n}'
            return '{' + ', '.join(values) + '}'
        if kind[0] == 'struct':
            fields, size = layout(kind[1], pack)
            covered = bytearray(size)
            values = []
            for offset, name, member in fields:
                n = size_of(member, pack)
                covered[offset:offset + n] = b'\1' * n
                values.append(self.value(member, addr + offset, pack, dry=dry))
            blob = self.get(addr, addr + size)
            if any(blob[i] for i in range(size) if not covered[i]):
                raise Misfit('padding is not zero')
            if any(not covered[r - addr] for r in self.relocs_in(addr, addr + size)):
                raise Misfit('a pointer in padding')
            return '{' + ', '.join(values) + '}'
        raise Misfit('no value for ' + kind[0])

    # ------------------------------------------------ output
    def resolve(self):
        """Give the relocated cells of undeclared objects a pointer type: all of one array, or
        all of one member of a table, share it."""
        def pointer_type(cells):
            kinds = {self.target_is(a) for a in cells if a in self.p.relocs}
            if kinds == {'code'}:
                return ('ptr', 'void', 4, True)
            return ('ptr', 'char' if kinds == {'char'} else 'void', 4, False)
        for atom in self.inferred:
            base = element(atom.kind)
            if base is UNKNOWN_PTR:
                atom.retype(self.rebase(atom.kind, pointer_type(range(atom.addr, atom.addr + atom.size, 4))))
                continue
            st = base[1]
            fields, size = layout(st, 1)
            count = atom.size // size
            st.members = [(name, pointer_type([atom.addr + k * size + offset for k in range(count)])
                           if member is UNKNOWN_PTR else member) for offset, name, member in fields]
            self.need_struct(st, 1)
        self.inferred = []

    def types(self):
        """The structure definitions the unit's objects need, with their packing."""
        tags = set()

        def walk(kind):
            if kind is None:
                return
            if kind[0] == 'arr':
                walk(kind[1])
            elif kind[0] == 'ptr' and kind[1] and kind[1].startswith('struct '):
                tags.add(kind[1].rstrip(' *'))
            elif kind[0] == 'struct':
                for _, member in kind[1].members:
                    walk(member)
        for atom in self.atoms:
            if not self.p.plain_pointers:
                walk(getattr(atom, 'kind', None))
        # structures the unit only points at
        lines = [tag + ';' for tag in sorted(tags) if tag not in self.type_names and tag not in self.known_types]
        pack = self.pack
        for want, text in self.type_text:
            if want != pack:
                lines.append(self.pack_option(want))
                pack = want
            lines.append(text)
        if pack != self.pack:
            lines.append(self.pack_option(self.pack))
        return lines

    def render(self, header=()):
        """The unit's C text.  Alignment bytes the compiler produces itself are left to it."""
        self.resolve()
        body = []
        atoms = self.atoms
        if self.p.aligned and atoms and atoms[0].addr % 4:
            raise ValueError('the unit does not start on a 4-byte boundary')
        for i, atom in enumerate(atoms):
            if self.p.aligned and atom.align > 1 and atom.addr % atom.align:
                raise ValueError('%s would be moved by the compiler' % atom.name)
            if atom.pad and self.p.aligned and i + 1 < len(atoms):
                nxt = atoms[i + 1]
                up = lambda a: (atom.addr + a - 1) // a * a
                if nxt.align > 1 and nxt.addr == atom.addr + atom.size and up(nxt.align) == nxt.addr \
                        and up(min(nxt.align, 4)) == nxt.addr:
                    self.count('alignment', atom)
                    continue                       # the compiler aligns the next object
            body.append(atom.define(self))
            self.count(atom.category, atom)
        lines = list(header) + self.types()
        lines += self.externs
        if len(lines) > len(header):
            lines.append('')
        return '\n'.join(lines + body) + '\n'

    def count(self, category, atom):
        self.p.stats[category] = self.p.stats.get(category, 0) + atom.size
        self.p.items[category] = self.p.items.get(category, 0) + 1


ORDER = ['string', 'scalar', 'pointer', 'struct', 'zero', 'alignment', 'bss typed', 'bss', 'raw']


def summary(program):
    return ', '.join('%s %d bytes in %d' % (k, program.stats[k], program.items[k])
                     for k in ORDER if k in program.stats)
