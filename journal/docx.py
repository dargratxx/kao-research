import zipfile
from xml.etree import ElementTree

PAGES_TAG = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages"


class NotDocx(Exception):
    pass


def count_pages(file):
    try:
        with zipfile.ZipFile(file) as archive:
            if "word/document.xml" not in archive.namelist():
                raise NotDocx
            try:
                data = archive.read("docProps/app.xml")
            except KeyError:
                return None
    except zipfile.BadZipFile:
        raise NotDocx
    finally:
        if hasattr(file, "seek"):
            file.seek(0)

    try:
        pages = ElementTree.fromstring(data).find(PAGES_TAG)
    except ElementTree.ParseError:
        return None
    if pages is None or not (pages.text or "").strip().isdigit():
        return None
    return int(pages.text) or None
