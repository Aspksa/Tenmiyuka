"""Read a deliberately small, passive subset of text PDFs. No tools, JS, OCR or network.

Only referenced page contents in the single classic xref revision are inspected.
We refuse complex fonts/filters, non-page content and encryption, rather than
guessing how an unfamiliar glyph maps to text. Compatible with portable Python.
"""
import base64
import re
import zlib
from cloudru import ChatError

_LIMIT=512*1024
_UNSUPPORTED="Этот PDF нельзя надёжно прочитать встроенным режимом. Поддерживаются простые текстовые страницы, не сканы, шифрование или сложное шрифтовое кодирование."
_REF=rb'(\d{1,6})\s+0\s+R'
_STRING=rb'\((?:\\(?>[0-7]{1,3}|\r\n|[\s\S])|[^()\\])*+\)'
_TOKEN=re.compile(rb'%[^\r\n]*|'+_STRING+rb'|<(?:(?:[a-fA-F0-9]|\s){2,})>|/[^\s/<>\[\](){%}]+|\[|\]|[^\s\[\]()/<>%]+')
_NUM=re.compile(rb'[+\-]?(?:\d+(?:\.\d*)?|\.\d+)\Z')
def _reject():raise ChatError(_UNSUPPORTED,422)
def _stream(st):
    sm=re.fullmatch(rb'(<<.{1,4096}?>>)[ \t\r\n]*stream\r?\n(.*)\r?\n?endstream',st,re.S)
    if not sm:_reject()
    props,stream=sm[1],sm[2];lm=re.search(rb'/Length\s+(\d+)\b',props)
    if not lm or b'#' in props or b'/DecodeParms' in props or b'/F ' in props:_reject()
    size=int(lm[1]);stream=stream[:size] if len(stream)>=size and not stream[size:].strip() else None
    if stream is None:_reject()
    fm=re.search(rb'/Filter\s*(\[[^\]]{1,100}\]|/\w+)',props)
    if b'/Filter' in props and not fm:_reject()
    for filt in re.findall(rb'/([A-Za-z0-9]+)',fm[1]) if fm else []:
        if filt==b'ASCII85Decode':stream=base64.a85decode(stream,adobe=True)
        elif filt==b'FlateDecode':
            z=zlib.decompressobj();stream=z.decompress(stream,256*1024+1)
            if len(stream)>256*1024 or not z.eof or z.unused_data:_reject()
        else:_reject()
    if len(stream)>256*1024:_reject()
    return stream

def _unicode_map(st):
    # Read only fixed-width, explicit bfchar tables in a PDF's ToUnicode
    # stream, not executable CMap procedures, glyph programs or remote maps.
    cmap=_stream(st)
    if len(cmap)>100000 or any(t in cmap for t in (b'usecmap',b'beginbfrange',b'beginnotdef')):_reject()
    spans=re.findall(rb'(?m)^\s*1\s+begincodespacerange\s*<([a-fA-F0-9]{2,4})>\s*<([a-fA-F0-9]{2,4})>\s*endcodespacerange',cmap)
    if len(spans)!=1 or len(spans[0][0]) not in (2,4) or len(spans[0][0])!=len(spans[0][1]):_reject()
    width=len(spans[0][0])//2;mapping={}
    for count,group in re.findall(rb'(\d{1,4})\s+beginbfchar(.*?)endbfchar',cmap,re.S):
        pat=rb'<([a-fA-F0-9]{2,4})>\s*<([a-fA-F0-9]{4,16})>'
        pairs=re.findall(pat,group)
        if len(pairs)!=int(count) or re.sub(pat,b'',group).strip() or len(mapping)+len(pairs)>4096:_reject()
        for code,value in pairs:
            k=bytes.fromhex(code.decode());v=bytes.fromhex(value.decode()).decode('utf-16-be')
            if len(k)!=width or k in mapping:_reject()
            mapping[k]=v
    if not mapping:_reject()
    return width,mapping

def _extract(raw):
    if not isinstance(raw,bytes) or not 40<=len(raw)<=_LIMIT or not raw.startswith(b'%PDF-'):_reject()
    m=re.search(rb'startxref\s+(\d{1,8})\s+%%EOF\s*\Z',raw[-160:]);start=int(m[1]) if m else -1
    if not 0<start<len(raw):_reject()
    trailer=raw[start:];m=re.fullmatch(rb'xref\s+0\s+(\d{1,4})[ \t]*[\r\n]+(.*?)trailer\s*(<<.*?>>)\s*startxref\s+\d+\s+%%EOF\s*',trailer,re.S)
    if not m or int(m[1])>1024 or any(x in m[3] for x in (b'/Encrypt',b'/Prev',b'/XRefStm',b'#')):_reject()
    entries=m[2].splitlines()
    if len(entries)!=int(m[1]):_reject()
    offsets={}
    for i,line in enumerate(entries):
        ent=re.fullmatch(rb'(\d{10}) (\d{5}) ([nf])\s*',line)
        if not ent:_reject()
        if ent[3]==b'n':
            off=int(ent[1])
            if not 0<off<start or int(ent[2])!=0 or off in offsets:_reject()
            offsets[off]=i
    objects={};previous=start
    for off in sorted(offsets,reverse=True):
        i=offsets[off];part=raw[off:previous].strip();previous=off
        hdr=re.match(str(i).encode()+rb'\s+0\s+obj\s+',part)
        if not hdr or not part.endswith(b'endobj'):_reject()
        objects[i]=part[hdr.end():-6].strip()
    def ref(pat,b):
        match=re.search(pat+rb'\s*'+_REF,b)
        if not match or int(match[1]) not in objects:_reject()
        return int(match[1])
    root=objects[ref(rb'/Root',m[3])]
    if not re.search(rb'/Type\s*/Catalog\b',root) or b'#' in root:_reject()
    pages=[];visited=set()
    def walk(i):
        if i in visited or len(visited)>128:_reject()
        visited.add(i);b=objects[i]
        if b'#' in b or len(b)>10000:_reject()
        if re.search(rb'/Type\s*/Pages\b',b):
            kids=re.search(rb'/Kids\s*\[([^\]]{1,3500})\]',b)
            if not kids or re.sub(_REF,b'',kids[1]).strip():_reject()
            for n in re.findall(_REF,kids[1]):
                if int(n) not in objects:_reject()
                if len(pages)<3:walk(int(n))
        elif re.search(rb'/Type\s*/Page\b',b):pages.append(b)
        else:_reject()
    walk(ref(rb'/Pages',root))
    out=[];cmaps={}
    for page in pages:
        rs=re.search(rb'/Resources\s*'+_REF,page);resources=objects.get(int(rs[1]),b'') if rs else page
        if b'/XObject' in resources or b'/Annots' in page or b'/ExtGState' in resources:_reject()
        fr=re.search(rb'/Font\s*'+_REF,resources);fonts=objects.get(int(fr[1]),b'') if fr else (re.search(rb'/Font\s*<<(.*?)>>',resources,re.S) or [None,b''])[1]
        fontnames={}
        for name,n in re.findall(rb'/([A-Za-z0-9_.+-]+)\s*'+_REF,fonts):
            font=objects.get(int(n),b'')
            if b'/ToUnicode' in font:
                cid=ref(rb'/ToUnicode',font)
                if cid not in cmaps:
                    if len(cmaps)>=12:_reject()
                    cmaps[cid]=_unicode_map(objects[cid])
                fontnames[b'/'+name]=cmaps[cid];continue
            if not re.search(rb'/Subtype\s*/Type1\b',font) or not re.search(rb'/BaseFont\s*/(?:Helvetica(?:-BoldOblique|-Bold|-Oblique)?|Courier(?:-BoldOblique|-Bold|-Oblique)?|Times-(?:Roman|BoldItalic|Bold|Italic))(?=\s|/|>)',font) or any(t in font for t in (b'/ToUnicode',b'/Differences',b'#')):_reject()
            if b'/Encoding' in font and not re.search(rb'/Encoding\s*/(?:WinAnsiEncoding|StandardEncoding)\b',font):_reject()
            fontnames[b'/'+name]=b'WinAnsiEncoding' in font
        if not fontnames:_reject()
        st=objects[ref(rb'/Contents',page)]
        stream=_stream(st)
        inside=False;active=None;operands=[];end=0
        while end<len(stream):
            if stream[end] in b' \t\n\r\f':end+=1;continue
            match=_TOKEN.match(stream,end)
            if not match:_reject()
            end=match.end();token=match[0]
            if token.startswith(b'%'):continue
            if token.startswith((b'/',b'(',b'<')) or token in (b'[',b']') or _NUM.fullmatch(token):
                operands.append(token)
                if len(operands)>512:_reject()
                continue
            if token==b'BT':inside=True
            elif token==b'ET':inside=False
            elif token==b'Tf':
                if len(operands)!=2 or operands[0] not in fontnames:_reject()
                active=fontnames[operands[0]]
            elif token==b'Tr':
                if operands!=[b'0']:_reject()
            elif token in (b'Tj',b'TJ',b"'",b'"'):
                if not inside or active is None:_reject()
                strings=[v for v in operands if v.startswith((b'(',b'<'))];bits=[]
                for v in strings:
                    if v.startswith(b'<'):data=bytes.fromhex(v[1:-1].decode('ascii'))
                    else:
                        def unesc(x):
                            t=x[0][1:]
                            if t[:1] in b'01234567':return bytes([int(t,8)&255])
                            return {b'n':b'\n',b'r':b'\r',b't':b'\t',b'b':b'',b'f':b' ',b'\r\n':b'',b'\n':b'',b'\r':b''}.get(t,t)
                        data=re.sub(rb'\\(?:[0-7]{1,3}|\r\n|[\s\S])',unesc,v[1:-1])
                    if isinstance(active,tuple):
                        width,mapping=active
                        if len(data)%width:_reject()
                        bits.append(''.join(mapping[data[i:i+width]] for i in range(0,len(data),width)))
                        continue
                    if not active and any(c>126 for c in data):_reject()
                    bits.append(data.decode('cp1252' if active else 'ascii'))
                out.append(''.join(bits))
            elif token not in (b'q',b'Q',b'cm',b'Tm',b'Td',b'TD',b'T*',b'TL',b'Tc',b'Tw',b'Tz',b'Ts'):_reject()
            operands=[]
        if stream[end:].strip() or inside:_reject()
    text=' '.join(' '.join(out).split())
    if len(text)<30 or any(ord(c)<32 for c in text):_reject()
    return text

def extract_pdf(raw):
    try:return _extract(raw)
    except (ValueError,TypeError,KeyError,OverflowError,zlib.error,UnicodeError,AssertionError):_reject()
