import io
import logging
import math
import os
import re
import shutil
import signal
import struct
import subprocess  # nosec B404
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring as safe_fromstring

from django.conf import settings

logger = logging.getLogger("security")

PAGES_TAG = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"

MAIN_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"

MAX_ENTRIES = 2000
MAX_UNPACKED_BYTES = 150 * 1024 * 1024
MAX_PART_BYTES = 60 * 1024 * 1024
MAX_RATIO = 200

SAFE_EMBEDDING_EXTENSIONS = {".xlsx", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf", ".svg"}

O = "{urn:schemas-microsoft-com:office:office}"
CFB_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
MATHTYPE_CLSID = "0002CE03-0000-0000-C000-000000000046"
MATHTYPE_PROGID = "Equation.DSMT4"
EQUATION_EDITOR_3_CLSID = "0002CE02-0000-0000-C000-000000000046"
OLE_MESSAGE = (
    "Файл содержит встроенные объекты (OLE), например вставленные файлы или программы. "
    "Разрешены только формулы MathType и встроенный редактор формул Word. Удалите такие объекты и загрузите снова."
)
EQUATION3_MESSAGE = (
    "Файл содержит формулы старого редактора Microsoft Equation 3.0. Microsoft удалила его из Office "
    "из-за уязвимостей. Пересоздайте эти формулы в редакторе формул Word или в MathType."
)
DANGEROUS_FIELDS = {"DDE", "DDEAUTO", "INCLUDETEXT", "INCLUDEPICTURE", "IMPORT", "LINK", "INCLUDE"}
SAFE_LINK_SCHEMES = ("http://", "https://", "mailto:")


class NotDocx(Exception):
    pass


class UnsafeDocx(Exception):
    pass



def _declared_pages(archive):
    try:
        data = archive.read("docProps/app.xml")
    except KeyError:
        return None
    root = _parse_xml(data)
    if root is None:
        return None
    pages = root.find(PAGES_TAG)
    if pages is None or not (pages.text or "").strip().isdigit():
        return None
    return int(pages.text) or None


def count_pages(file):
    try:
        with zipfile.ZipFile(file) as archive:
            if "word/document.xml" not in archive.namelist():
                raise NotDocx
            return _declared_pages(archive)
    except zipfile.BadZipFile:
        raise NotDocx
    except UnsafeDocx:
        return None
    finally:
        if hasattr(file, "seek"):
            file.seek(0)



def _parse_xml(data):
    try:
        return safe_fromstring(data, forbid_dtd=True)
    except DefusedXmlException:
        raise UnsafeDocx("Файл содержит недопустимую XML-разметку. Пересохраните его в Word как «Документ Word (*.docx)».")
    except ParseError:
        return None


def _read(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_PART_BYTES:
        raise UnsafeDocx("Файл слишком большой или повреждён.")
    return archive.read(info)


def ole_root_clsid(data):
    if len(data) < 512 or data[:8] != CFB_MAGIC:
        return None
    sector_shift = struct.unpack_from("<H", data, 0x1E)[0]
    if sector_shift not in (9, 12):
        return None
    sector_size = 1 << sector_shift
    first_directory_sector = struct.unpack_from("<I", data, 0x30)[0]
    if first_directory_sector >= 0xFFFFFFFA:
        return None
    offset = (first_directory_sector + 1) * sector_size
    entry = data[offset:offset + 128]
    if len(entry) < 128 or entry[0x42] != 5:
        return None
    return str(uuid.UUID(bytes_le=bytes(entry[0x50:0x60]))).upper()


def _check_embedding(archive, name):
    suffix = Path(name.lower()).suffix
    data = _read(archive, name)
    if suffix in SAFE_EMBEDDING_EXTENSIONS and not data.startswith(CFB_MAGIC):
        return
    if suffix != ".bin":
        raise UnsafeDocx(OLE_MESSAGE)
    _check_ole(data)


def _is_ole(archive, info):
    with archive.open(info) as part:
        return part.read(len(CFB_MAGIC)) == CFB_MAGIC


def _check_ole(data):
    clsid = ole_root_clsid(data)
    if clsid == MATHTYPE_CLSID:
        return
    if clsid == EQUATION_EDITOR_3_CLSID:
        raise UnsafeDocx(EQUATION3_MESSAGE)
    raise UnsafeDocx(OLE_MESSAGE)


def check_package(archive):
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UnsafeDocx("Файл повреждён или содержит слишком много частей.")
    if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
        raise UnsafeDocx("Файл слишком большой после распаковки.")

    names = set()
    for info in infos:
        name = info.filename
        lower = name.lower()
        names.add(name)
        if info.flag_bits & 0x1:
            raise UnsafeDocx("Файл защищён паролем. Снимите пароль и загрузите снова.")
        if info.compress_size and info.file_size > 1024 * 1024 and info.file_size / info.compress_size > MAX_RATIO:
            raise UnsafeDocx("Файл повреждён или подозрительно сжат.")
        if lower.endswith("vbaproject.bin") or lower.endswith("vbadata.xml"):
            raise UnsafeDocx("Файл содержит макросы. Сохраните его как обычный «Документ Word (*.docx)» без макросов.")
        if lower.startswith("word/activex/"):
            raise UnsafeDocx("Файл содержит элементы ActiveX. Удалите их и загрузите снова.")
        if lower.endswith("/"):
            continue
        if lower.startswith("word/embeddings/"):
            _check_embedding(archive, name)
        elif _is_ole(archive, info):
            _check_ole(_read(archive, name))

    if "[Content_Types].xml" not in names or "word/document.xml" not in names:
        raise NotDocx

    content_types = _read(archive, "[Content_Types].xml")
    if b"macroenabled" in content_types.lower():
        raise UnsafeDocx("Файл содержит макросы. Сохраните его как обычный «Документ Word (*.docx)» без макросов.")
    root = _parse_xml(content_types)
    if root is None or not any(o.get("ContentType") == MAIN_CONTENT_TYPE for o in root.iter(CT + "Override")):
        raise NotDocx

    for name in names:
        lower = name.lower()
        if lower.endswith(".rels"):
            _check_relationships(_read(archive, name))
        elif lower.endswith(XML_SUFFIXES):
            root = _parse_xml(_read(archive, name))
            if root is not None and lower.startswith("word/"):
                _check_fields(root)


def _check_relationships(data):
    root = _parse_xml(data)
    if root is None:
        raise NotDocx
    for rel in root.iter(REL + "Relationship"):
        if rel.get("TargetMode") != "External":
            continue
        kind = (rel.get("Type") or "").rsplit("/", 1)[-1]
        target = (rel.get("Target") or "").strip().lower()
        if kind == "hyperlink":
            if not target.startswith(SAFE_LINK_SCHEMES) and not target.startswith("#"):
                raise UnsafeDocx("Файл содержит ссылку недопустимого вида (разрешены только http, https и mailto).")
            continue
        if kind == "attachedTemplate" and _is_local_path(target):
            continue
        raise UnsafeDocx(
            "Файл подгружает внешние данные из интернета или с другого компьютера "
            "(шаблон, рисунок или объект по ссылке). Встройте их в документ и загрузите снова."
        )


LOCAL_PATH = re.compile(r"^(file:///(?![/\\])|[a-z]:[\\/])", re.IGNORECASE)
XML_SUFFIXES = (".xml", ".vml")


def _is_local_path(target):
    return bool(LOCAL_PATH.match(target.strip()))


def _check_fields(root):
    if root.find(f".//{W}altChunk") is not None or root.find(f".//{W}subDoc") is not None:
        raise UnsafeDocx("Файл содержит вложенные документы. Вставьте их текст прямо в статью.")
    for ole in root.iter(O + "OLEObject"):
        if ole.get("Type", "Embed") != "Embed":
            raise UnsafeDocx("Файл содержит объект, связанный с внешним файлом. Встройте его в документ или удалите.")
        _check_progid(ole.get("ProgID"))
    if root.find(f".//{W}objectLink") is not None:
        raise UnsafeDocx("Файл содержит объект, связанный с внешним файлом. Встройте его в документ или удалите.")
    for embed in root.iter(W + "objectEmbed"):
        _check_progid(embed.get(W + "progId"))
    codes = [el.text or "" for el in root.iter(W + "instrText")]
    codes += [el.get(W + "instr") or "" for el in root.iter(W + "fldSimple")]
    for code in codes:
        words = code.strip().split()
        if words and words[0].upper() == "EMBED" and len(words) > 1:
            _check_progid(words[1])
        if words and words[0].upper() in DANGEROUS_FIELDS:
            raise UnsafeDocx(f"Файл содержит поле Word «{words[0].upper()}», которое подгружает внешние данные. Удалите его.")


def _check_progid(progid):
    progid = (progid or "").strip()
    if progid == MATHTYPE_PROGID:
        return
    if progid.lower().startswith("equation.3") or progid.lower() == "equation":
        raise UnsafeDocx(EQUATION3_MESSAGE)
    raise UnsafeDocx(OLE_MESSAGE)



WINDOWS_SOFFICE = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)
MAC_SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"


def find_soffice():
    choice = getattr(settings, "DOCX_RENDERER", "auto")
    if not choice or choice == "off":
        return None
    if choice != "auto":
        return choice if (os.path.exists(choice) or shutil.which(choice)) else None
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    for path in (*WINDOWS_SOFFICE, MAC_SOFFICE):
        if os.path.exists(path):
            return path
    return None


def count_pdf_pages(data):
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def render_pages(data):
    soffice = find_soffice()
    if not soffice:
        return None
    timeout = getattr(settings, "DOCX_RENDER_TIMEOUT", 60)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        source = tmp / "article.docx"
        source.write_bytes(data)
        command = [
            soffice,
            f"-env:UserInstallation={(tmp / 'profile').as_uri()}",
            "--headless", "--norestore", "--nolockcheck", "--nodefault",
            "--convert-to", "pdf", "--outdir", str(tmp), str(source),
        ]
        popen_args = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "posix":
            popen_args["start_new_session"] = True
        try:
            process = subprocess.Popen(command, **popen_args)  # nosec B603
        except OSError:
            logger.warning("LibreOffice не запустился: %s", soffice)
            return None
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
            logger.warning("LibreOffice не успел сверстать файл за %s с", timeout)
            return None
        pdf = tmp / "article.pdf"
        if not pdf.exists():
            return None
        try:
            return count_pdf_pages(pdf.read_bytes()) or None
        except Exception:
            logger.warning("Не удалось прочитать PDF после LibreOffice", exc_info=True)
            return None



FONT_METRICS = {
    "times new roman": (0.455, 1.15),
    "liberation serif": (0.455, 1.15),
    "cambria": (0.49, 1.17),
    "georgia": (0.52, 1.14),
    "calibri": (0.47, 1.22),
    "carlito": (0.47, 1.22),
    "arial": (0.52, 1.15),
    "liberation sans": (0.52, 1.15),
    "helvetica": (0.52, 1.15),
    "verdana": (0.6, 1.22),
    "tahoma": (0.53, 1.21),
    "courier new": (0.6, 1.13),
}
DEFAULT_METRICS = (0.5, 1.17)
TAB_CHARS = 4
FILL = 0.95
SKIP_TAGS = {W + "del", W + "moveFrom", W + "instrText", W + "delText", W + "pPr", W + "rPr", W + "fldData", W + "sectPr"}
CELL_PADDING_PT = 11.0


def _twips(value, default=0.0):
    try:
        return int(float(value)) / 20.0
    except (TypeError, ValueError):
        return default


def _attr(el, name):
    return None if el is None else el.get(W + name)


def _on(el):
    if el is None:
        return False
    return _attr(el, "val") not in ("0", "false", "off")


CSS_UNITS = {"pt": 1.0, "in": 72.0, "cm": 28.3465, "mm": 2.83465, "px": 0.75, "pc": 12.0, "": 0.75}
CSS_SIZE = re.compile(r"(width|height)\s*:\s*([\d.]+)\s*(pt|in|cm|mm|px|pc)?", re.IGNORECASE)


def _object_size(element):
    for extent in element.iter(WP + "extent"):
        try:
            return int(extent.get("cx", "0")) / 12700.0, int(extent.get("cy", "0")) / 12700.0
        except ValueError:
            break
    for node in element.iter():
        style = node.get("style")
        if not style:
            continue
        found = {}
        for name, value, unit in CSS_SIZE.findall(style):
            try:
                found[name.lower()] = float(value) * CSS_UNITS[(unit or "").lower()]
            except ValueError:
                pass
        if "height" in found:
            return found.get("width", 0.0), found["height"]
    return 0.0, 0.0


class _Styles:
    PARA_KEYS = ("line", "rule", "before", "after", "ind_left", "ind_right", "ind_first", "break_before")

    def __init__(self, root):
        self.base = {"size": 10.0, "font": "", "line": 240, "rule": "auto", "before": 0.0, "after": 0.0,
                     "ind_left": 0.0, "ind_right": 0.0, "ind_first": 0.0, "break_before": False}
        self.styles = {}
        self.default_para = None
        self._cache = {}
        if root is None:
            return
        defaults = root.find(f"{W}docDefaults")
        if defaults is not None:
            self._apply_run(self.base, defaults.find(f"{W}rPrDefault/{W}rPr"))
            self._apply_para(self.base, defaults.find(f"{W}pPrDefault/{W}pPr"))
        for style in root.iter(W + "style"):
            style_id = _attr(style, "styleId")
            if not style_id:
                continue
            self.styles[style_id] = style
            if _attr(style, "type") == "paragraph" and _attr(style, "default") == "1":
                self.default_para = style_id

    @staticmethod
    def _apply_run(props, rpr):
        if rpr is None:
            return
        size = rpr.find(f"{W}sz")
        if size is not None and _attr(size, "val"):
            try:
                props["size"] = int(_attr(size, "val")) / 2.0
            except ValueError:
                pass
        fonts = rpr.find(f"{W}rFonts")
        if fonts is not None:
            name = _attr(fonts, "hAnsi") or _attr(fonts, "ascii") or _attr(fonts, "cs")
            if name:
                props["font"] = name.lower()

    @staticmethod
    def _apply_para(props, ppr):
        if ppr is None:
            return
        spacing = ppr.find(f"{W}spacing")
        if spacing is not None:
            if _attr(spacing, "line"):
                try:
                    props["line"] = int(_attr(spacing, "line"))
                except ValueError:
                    pass
            if _attr(spacing, "lineRule"):
                props["rule"] = _attr(spacing, "lineRule")
            if _attr(spacing, "before") is not None and _attr(spacing, "beforeAutospacing") not in ("1", "true"):
                props["before"] = _twips(_attr(spacing, "before"))
            if _attr(spacing, "after") is not None and _attr(spacing, "afterAutospacing") not in ("1", "true"):
                props["after"] = _twips(_attr(spacing, "after"))
        ind = ppr.find(f"{W}ind")
        if ind is not None:
            left = _attr(ind, "left") or _attr(ind, "start")
            right = _attr(ind, "right") or _attr(ind, "end")
            if left is not None:
                props["ind_left"] = _twips(left)
            if right is not None:
                props["ind_right"] = _twips(right)
            if _attr(ind, "firstLine") is not None:
                props["ind_first"] = _twips(_attr(ind, "firstLine"))
            if _attr(ind, "hanging") is not None:
                props["ind_first"] = -_twips(_attr(ind, "hanging"))
        if ppr.find(f"{W}pageBreakBefore") is not None:
            props["break_before"] = _on(ppr.find(f"{W}pageBreakBefore"))

    def resolve(self, style_id):
        if style_id in self._cache:
            return self._cache[style_id]
        chain = []
        current = style_id
        while current and current in self.styles and current not in chain and len(chain) < 20:
            chain.append(current)
            current = _attr(self.styles[current].find(f"{W}basedOn"), "val")
        props = dict(self.base)
        for sid in reversed(chain):
            style = self.styles[sid]
            self._apply_para(props, style.find(f"{W}pPr"))
            self._apply_run(props, style.find(f"{W}rPr"))
        self._cache[style_id] = props
        return props

    def run_props(self, style_id):
        props = {"size": None, "font": None}
        chain = []
        current = style_id
        while current and current in self.styles and current not in chain and len(chain) < 20:
            chain.append(current)
            current = _attr(self.styles[current].find(f"{W}basedOn"), "val")
        tmp = {}
        for sid in reversed(chain):
            self._apply_run(tmp, self.styles[sid].find(f"{W}rPr"))
        props["size"] = tmp.get("size")
        props["font"] = tmp.get("font")
        return props


@dataclass
class _Section:
    width: float
    height: float
    starts_new_page: bool


def _section(sect_pr):
    width, height = 595.3, 841.9
    top = bottom = 56.7
    left, right = 85.05, 42.5
    new_page = True
    columns, space = 1, 0.0
    if sect_pr is not None:
        size = sect_pr.find(f"{W}pgSz")
        if size is not None:
            width = _twips(_attr(size, "w"), width)
            height = _twips(_attr(size, "h"), height)
        margins = sect_pr.find(f"{W}pgMar")
        if margins is not None:
            top = abs(_twips(_attr(margins, "top"), top))
            bottom = abs(_twips(_attr(margins, "bottom"), bottom))
            left = _twips(_attr(margins, "left"), left)
            right = _twips(_attr(margins, "right"), right)
        kind = _attr(sect_pr.find(f"{W}type"), "val")
        new_page = kind != "continuous"
        cols = sect_pr.find(f"{W}cols")
        if cols is not None:
            try:
                columns = max(1, min(int(_attr(cols, "num") or 1), 10))
            except ValueError:
                columns = 1
            space = _twips(_attr(cols, "space"), 36.0)
    text_width = max(width - left - right, 72.0)
    text_height = max(height - top - bottom, 72.0)
    column_width = max((text_width - space * (columns - 1)) / columns, 36.0)
    return _Section(column_width, text_height * columns, new_page)


class _Estimator:
    def __init__(self, styles):
        self.styles = styles
        self.pages = 1
        self.y = 0.0
        self.height = 0.0

    def add(self, h):
        if h <= 0:
            return
        while self.y + h > self.height + 0.01:
            h -= self.height - self.y
            self.pages += 1
            self.y = 0.0
        self.y += h

    def page_break(self):
        self.pages += 1
        self.y = 0.0

    def result(self):
        return self.pages - 1 + self.y / self.height

    def paragraph(self, p, width, events):
        ppr = p.find(f"{W}pPr")
        style_id = _attr(ppr.find(f"{W}pStyle") if ppr is not None else None, "val") or self.styles.default_para
        props = dict(self.styles.resolve(style_id))
        self.styles._apply_para(props, ppr)
        mark = dict(props)
        if ppr is not None:
            self.styles._apply_run(mark, ppr.find(f"{W}rPr"))
        mark_metrics = FONT_METRICS.get(mark["font"], DEFAULT_METRICS)

        if props["break_before"]:
            events.append(("page", 0))

        state = {"segments": [], "lines": [], "line": [0.0, 0.0, None], "extra": 0.0}

        def end_line():
            state["lines"].append(state["line"])
            state["line"] = [0.0, 0.0, None]

        def end_segment():
            end_line()
            state["segments"].append((state["lines"], state["extra"]))
            state["lines"], state["extra"] = [], 0.0

        def add_text(text, rp):
            if not text:
                return
            size = rp["size"] or 10.0
            metrics = FONT_METRICS.get(rp["font"] or "", DEFAULT_METRICS)
            line = state["line"]
            line[0] += len(text) * metrics[0] * size
            line[1] = max(line[1], size)
            line[2] = line[2] or metrics

        def run_child(child, rp):
            tag = child.tag
            if tag == W + "t":
                add_text(child.text or "", rp)
            elif tag == W + "tab":
                add_text(" " * TAB_CHARS, rp)
            elif tag in (W + "br", W + "cr"):
                if _attr(child, "type") == "page":
                    end_segment()
                else:
                    end_line()
            elif tag in (W + "drawing", W + "pict", W + "object"):
                width, height = _object_size(child)
                size = rp["size"] or 10.0
                if width and height and height <= size * 2.5:
                    line = state["line"]
                    line[0] += width
                    line[1] = max(line[1], size)
                    line[2] = line[2] or FONT_METRICS.get(rp["font"] or "", DEFAULT_METRICS)
                else:
                    state["extra"] += min(height or 100.0, self.height or 700.0)

        def walk(el):
            tag = el.tag
            if tag in SKIP_TAGS:
                return
            if tag == W + "r":
                rpr = el.find(f"{W}rPr")
                if rpr is not None and _on(rpr.find(f"{W}vanish")):
                    return
                rp = {"size": props["size"], "font": props["font"]}
                char_style = _attr(rpr.find(f"{W}rStyle") if rpr is not None else None, "val")
                if char_style:
                    cp = self.styles.run_props(char_style)
                    rp["size"] = cp["size"] or rp["size"]
                    rp["font"] = cp["font"] or rp["font"]
                self.styles._apply_run(rp, rpr)
                for child in el:
                    run_child(child, rp)
                return
            if tag == M + "t":
                add_text(el.text or "", {"size": props["size"], "font": props["font"]})
                return
            for child in el:
                walk(child)

        for child in p:
            walk(child)
        end_segment()

        avail = max(width - props["ind_left"] - props["ind_right"], 36.0)
        count = len(state["segments"])
        for index, (lines, extra) in enumerate(state["segments"]):
            total = extra
            for number, (text_width, size, metrics) in enumerate(lines):
                size = size or mark["size"]
                metrics = metrics or mark_metrics
                first = max(props["ind_first"], 0.0) if (index == 0 and number == 0) else 0.0
                n = max(1, math.ceil((text_width + first) / (avail * FILL))) if text_width else 1
                if not text_width and extra and len(lines) == 1:
                    n = 0
                total += n * self.line_height(props, size, metrics[1])
            if index == 0:
                total += props["before"]
            if index == count - 1:
                total += props["after"]
            if index > 0:
                events.append(("page", 0))
            events.append(("h", total))
        return props

    @staticmethod
    def line_height(props, size, factor):
        natural = size * factor
        rule = props["rule"]
        if rule == "exact":
            return props["line"] / 20.0
        if rule == "atLeast":
            return max(props["line"] / 20.0, natural)
        return natural * props["line"] / 240.0

    def table_height(self, tbl, width):
        grid = []
        for col in tbl.findall(f"{W}tblGrid/{W}gridCol"):
            grid.append(_twips(_attr(col, "w"), 0.0))
        rows = []
        for tr in tbl.findall(f"{W}tr"):
            cells = tr.findall(f"{W}tc")
            if not cells:
                continue
            row_height = 0.0
            col = 0
            for tc in cells:
                span = 1
                tcpr = tc.find(f"{W}tcPr")
                if tcpr is not None and _attr(tcpr.find(f"{W}gridSpan"), "val"):
                    try:
                        span = max(1, int(_attr(tcpr.find(f"{W}gridSpan"), "val")))
                    except ValueError:
                        span = 1
                if grid and col + span <= len(grid) and sum(grid[col:col + span]) > 0:
                    cell_width = sum(grid[col:col + span])
                else:
                    cell_width = width * span / max(len(cells), 1)
                col += span
                cell_width = max(cell_width - CELL_PADDING_PT, 24.0)
                row_height = max(row_height, self.container_height(tc, cell_width))
            trpr = tr.find(f"{W}trPr")
            if trpr is not None and trpr.find(f"{W}trHeight") is not None:
                row_height = max(row_height, _twips(_attr(trpr.find(f"{W}trHeight"), "val")))
            rows.append(row_height)
        return rows

    def container_height(self, container, width):
        total = 0.0
        for child in container:
            if child.tag == W + "p":
                events = []
                self.paragraph(child, width, events)
                total += sum(h for kind, h in events if kind == "h")
            elif child.tag == W + "tbl":
                total += sum(self.table_height(child, width))
            elif child.tag == W + "sdt":
                content = child.find(f"{W}sdtContent")
                if content is not None:
                    total += self.container_height(content, width)
        return total

    def body_blocks(self, body):
        sections = []
        current = []

        def visit(container):
            for child in container:
                if child.tag == W + "sdt":
                    content = child.find(f"{W}sdtContent")
                    if content is not None:
                        visit(content)
                    continue
                if child.tag == W + "sectPr":
                    continue
                current.append(child)
                if child.tag == W + "p":
                    sect = child.find(f"{W}pPr/{W}sectPr")
                    if sect is not None:
                        sections.append((current[:], sect))
                        current.clear()

        visit(body)
        sections.append((current[:], body.find(f"{W}sectPr")))
        return sections

    def estimate(self, document_root, extra_roots=()):
        body = document_root.find(f"{W}body")
        if body is None:
            return None
        sections = self.body_blocks(body)
        first_width = None
        for index, (blocks, sect_pr) in enumerate(sections):
            section = _section(sect_pr)
            if index > 0 and section.starts_new_page and (blocks or index < len(sections) - 1):
                self.page_break()
            self.height = section.height
            first_width = first_width or section.width
            for block in blocks:
                if block.tag == W + "p":
                    events = []
                    self.paragraph(block, section.width, events)
                    for kind, value in events:
                        if kind == "h":
                            self.add(value)
                        elif kind == "page":
                            self.page_break()
                elif block.tag == W + "tbl":
                    for row in self.table_height(block, section.width):
                        self.add(row)
        for root in extra_roots:
            for note in list(root):
                if _attr(note, "type") in ("separator", "continuationSeparator", "continuationNotice"):
                    continue
                self.add(self.container_height(note, first_width or 450.0))
        return self.result()


def estimate_pages(archive):
    document = _parse_xml(_read(archive, "word/document.xml"))
    if document is None:
        return None
    names = set(archive.namelist())
    styles = _parse_xml(_read(archive, "word/styles.xml")) if "word/styles.xml" in names else None
    extra = []
    for part in ("word/footnotes.xml", "word/endnotes.xml"):
        if part in names:
            root = _parse_xml(_read(archive, part))
            if root is not None:
                extra.append(root)
    try:
        return _Estimator(_Styles(styles)).estimate(document, extra)
    except Exception:
        logger.warning("Не удалось оценить число страниц по содержимому", exc_info=True)
        return None



ESTIMATE_LOW = 0.8
ESTIMATE_HIGH = 1.25


def estimate_band(estimated):
    return (
        max(1, math.floor(estimated * ESTIMATE_LOW - 0.5)),
        math.ceil(estimated * ESTIMATE_HIGH + 0.5),
    )


def approx_pages(estimated):
    return max(1, math.ceil(estimated - 0.05))


@dataclass
class PageCheck:
    declared: int | None
    rendered: int | None
    estimated: float | None
    pages: int | None
    method: str
    warning: str

    @property
    def estimated_display(self):
        return None if self.estimated is None else approx_pages(self.estimated)


def decide(declared, rendered, estimated, min_pages, max_pages):
    if rendered:
        if declared is not None and abs(declared - rendered) <= 1:
            return declared, "render", ""
        warning = ""
        if declared is not None:
            warning = f"в свойствах файла указано {declared} стр., а при вёрстке файла получилось {rendered} стр."
        return rendered, "render", warning

    if estimated is None:
        return declared, "metadata", ""

    approx = approx_pages(estimated)
    low, high = estimate_band(estimated)
    if declared is not None:
        if low <= declared <= high:
            return declared, "metadata", ""
        return None, "estimate", f"в свойствах файла указано {declared} стр., а по содержимому получается примерно {approx} стр."
    if high < min_pages or low > max_pages:
        return None, "estimate", f"в файле нет данных о числе страниц, а по содержимому получается примерно {approx} стр."
    return None, "estimate", ""


def inspect(file, min_pages, max_pages):
    try:
        data = file.read()
    finally:
        if hasattr(file, "seek"):
            file.seek(0)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise NotDocx
    with archive:
        check_package(archive)
        declared = _declared_pages(archive)
        estimated = estimate_pages(archive)
    rendered = render_pages(data)
    pages, method, warning = decide(declared, rendered, estimated, min_pages, max_pages)
    if warning:
        logger.warning("Подозрение на подделку числа страниц: %s", warning)
    return PageCheck(declared, rendered, estimated, pages, method, warning)
