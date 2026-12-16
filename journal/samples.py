import io
import random
import struct
import uuid
import zipfile
from xml.sax.saxutils import escape  # nosec B406

WORDS = (
    "образование педагогика учитель школа развитие методика исследование анализ результаты "
    "студент обучение процесс система подход цифровой инструмент оценивание мотивация "
    "компетенция содержание урок программа качество данные выборка гипотеза вывод"
).split()

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/docProps/app.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
    "{extra}</Types>"
)

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    '<Relationship Id="rId2" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" '
    'Target="docProps/app.xml"/>'
    "</Relationships>"
)

DOCUMENT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    "{extra}</Relationships>"
)

STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    "<w:docDefaults><w:rPrDefault><w:rPr>"
    '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman" w:eastAsia="Times New Roman"/>'
    '<w:sz w:val="28"/><w:lang w:val="ru-RU"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="360" w:lineRule="auto"/>'
    '<w:ind w:firstLine="709"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    "</w:styles>"
)

SECT_PR = (
    '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
    '<w:pgMar w:top="1134" w:right="850" w:bottom="1134" w:left="1701" w:header="709" w:footer="709" w:gutter="0"/>'
    "</w:sectPr>"
)


def _paragraph(text):
    return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def _filler(rng, chars):
    words = []
    while sum(len(w) + 1 for w in words) < chars:
        words.append(rng.choice(WORDS))
    return " ".join(words).capitalize() + "."


def build_docx(pages=9, declared="same", title="Демонстрационная статья", body_extra="",
               document_rels_extra="", content_types_extra="", extra_parts=None, seed=1):
    rng = random.Random(seed)  # nosec B311
    body = [_paragraph(title)]
    for page in range(pages):
        if page:
            body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        for _ in range(4):
            body.append(_paragraph(_filler(rng, 300)))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{''.join(body)}{body_extra}{SECT_PR}</w:body></w:document>"
    )
    if declared == "same":
        declared = pages
    pages_tag = "" if declared is None else f"<Pages>{declared}</Pages>"
    app = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        f"{pages_tag}</Properties>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES.format(extra=content_types_extra))
        archive.writestr("_rels/.rels", ROOT_RELS)
        archive.writestr("word/_rels/document.xml.rels", DOCUMENT_RELS.format(extra=document_rels_extra))
        archive.writestr("word/document.xml", document)
        archive.writestr("word/styles.xml", STYLES)
        archive.writestr("docProps/app.xml", app)
        for name, data in (extra_parts or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()



MATHTYPE_CLSID = "0002CE03-0000-0000-C000-000000000046"
EQUATION3_CLSID = "0002CE02-0000-0000-C000-000000000046"
PACKAGE_CLSID = "0003000C-0000-0000-C000-000000000046"

ENDOFCHAIN, FATSECT, FREESECT, NOSTREAM = 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF, 0xFFFFFFFF


def build_ole(clsid):
    header = bytearray(512)
    header[0:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HHHHH", header, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", header, 0x28, 0, 1, 1, 0, 4096, ENDOFCHAIN, 0, ENDOFCHAIN, 0)
    difat = [0] + [FREESECT] * 108
    struct.pack_into("<109I", header, 0x4C, *difat)
    fat = struct.pack("<128I", FATSECT, ENDOFCHAIN, *([FREESECT] * 126))
    root = bytearray(128)
    name = "Root Entry".encode("utf-16-le")
    root[0:len(name)] = name
    struct.pack_into("<HBB", root, 0x40, len(name) + 2, 5, 1)
    struct.pack_into("<III", root, 0x44, NOSTREAM, NOSTREAM, NOSTREAM)
    root[0x50:0x60] = uuid.UUID(clsid).bytes_le
    struct.pack_into("<IQ", root, 0x74, ENDOFCHAIN, 0)
    empty = bytearray(128)
    struct.pack_into("<III", empty, 0x44, NOSTREAM, NOSTREAM, NOSTREAM)
    directory = bytes(root) + bytes(empty) * 3
    return bytes(header) + fat + directory


def ole_object_xml(progid="Equation.DSMT4", width_pt=40, height_pt=16, kind="Embed", rel_id="rIdOle1", count=1):
    one = (
        '<w:r><w:object w:dxaOrig="800" w:dyaOrig="320">'
        f'<v:shape xmlns:v="urn:schemas-microsoft-com:vml" id="_x0000_i1025" type="#_x0000_t75" '
        f'style="width:{width_pt}pt;height:{height_pt}pt" o:ole="" '
        'xmlns:o="urn:schemas-microsoft-com:office:office"/>'
        f'<o:OLEObject xmlns:o="urn:schemas-microsoft-com:office:office" Type="{kind}" ProgID="{progid}" '
        f'ShapeID="_x0000_i1025" DrawAspect="Content" ObjectID="_1700000001" r:id="{rel_id}"/>'
        "</w:object></w:r>"
    )
    text = '<w:r><w:t xml:space="preserve"> где </w:t></w:r>'
    return "<w:p>" + (one + text) * count + "</w:p>"


def ole_docx_parts(clsid=MATHTYPE_CLSID, progid="Equation.DSMT4", count=1, **object_kwargs):
    rel = (
        '<Relationship Id="rIdOle1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject" '
        'Target="embeddings/oleObject1.bin"/>'
    )
    return {
        "body_extra": ole_object_xml(progid=progid, count=count, **object_kwargs),
        "document_rels_extra": rel,
        "content_types_extra": '<Default Extension="bin" ContentType="application/vnd.openxmlformats-officedocument.oleObject"/>',
        "extra_parts": {"word/embeddings/oleObject1.bin": build_ole(clsid)},
    }
