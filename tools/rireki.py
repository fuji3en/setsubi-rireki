#!/usr/bin/env python3
"""設備・トラブル対応履歴（index.html）の記録を追加・修正・削除する道具。

使い方の例:
  python3 tools/rireki.py list
  python3 tools/rireki.py add --title "..." --category "照明" --location "1階" \
      --date 2026-12-20 --author "佐藤正樹" --body "..." --tags "照明,配電盤" \
      --image a.jpg --image b.jpg --pdf 手順書.pdf
  python3 tools/rireki.py edit item-1796860910287 --body "..." [--add-image c.jpg]
  python3 tools/rireki.py delete item-1796860910287
  python3 tools/rireki.py note "更新履歴に出す一行"

写真はページと同じ規則（長辺1100px・JPEG品質82）で縮小して埋め込みます。
"""
import argparse, base64, io, json, random, re, sys, time
from pathlib import Path

HTML = Path(__file__).resolve().parent.parent / "index.html"
ITEMS_RE = re.compile(r'(<script id="embeddedItemsScript">\s*const DATA_VERSION = )("[^"]*")(;\s*const INITIAL_ITEMS = )(\[.*?\])(;\s*</script>)', re.S)
MAX_FILES = 3


def load():
    s = HTML.read_text(encoding="utf-8")
    m = ITEMS_RE.search(s)
    if not m:
        sys.exit("index.html の記録データが見つかりません")
    return s, m, json.loads(m.group(4))


def save(s, m, items):
    ver = json.dumps(str(int(time.time() * 1000)))
    data = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    s = s[:m.start()] + m.group(1) + ver + m.group(3) + data + m.group(5) + s[m.end():]
    HTML.write_text(s, encoding="utf-8")
    return s


def image_data_url(path):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((1100, 1100))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def pdf_data_url(path):
    return "data:application/pdf;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def add_assets(s, ts, images, pdfs, start=0):
    """画像・PDFを window.IMG_... として埋め込み、(s, 画像参照, PDF参照) を返す。"""
    lines, img_refs, pdf_refs = [], [], []
    for i, p in enumerate(images, start):
        ref = f"IMG_CUSTOM_{ts}_{i}_{random.randint(0, 999)}"
        lines.append(f'window.{ref} = "{image_data_url(p)}";')
        img_refs.append(ref)
    for i, p in enumerate(pdfs, start):
        ref = f"IMG_PDF_{ts}_{i}_{random.randint(0, 999)}"
        lines.append(f'window.{ref} = "{pdf_data_url(p)}";')
        pdf_refs.append({"ref": ref, "name": Path(p).name})
    if lines:
        anchor = s.find('<script id="embeddedItemsScript">')
        close = s.rfind("</script>", 0, anchor)
        s = s[:close] + "\n".join(lines) + "\n" + s[close:]
    return s, img_refs, pdf_refs


def remove_assets(s, refs):
    for r in refs:
        s = re.sub(r'window\.' + re.escape(r) + r' = "[^"]*";\n', "", s)
    return s


def tags(v):
    return [t.strip() for t in re.split(r"[,、，]", v or "") if t.strip()]


def find(items, item_id):
    for it in items:
        if it["id"] == item_id:
            return it
    sys.exit(f"{item_id} が見つかりません（list で確認してください）")


def cmd_list(a):
    _, _, items = load()
    for it in sorted(items, key=lambda x: x.get("date") or "", reverse=True):
        n = len(it.get("images") or []), len(it.get("pdfs") or [])
        print(f'{it["id"]}  {it.get("date","")}  [{it["category"]}/{it["location"]}]  {it["title"]}  写真{n[0]} PDF{n[1]}')
    print(f"計 {len(items)} 件")


def cmd_add(a):
    if len(a.image) > MAX_FILES or len(a.pdf) > MAX_FILES:
        sys.exit("写真・PDFはそれぞれ3つまでです")
    s, m, items = load()
    ts = int(time.time() * 1000)
    s, img_refs, pdf_refs = add_assets(s, ts, a.image, a.pdf)
    m = ITEMS_RE.search(s)
    item = {"id": f"item-{ts}", "category": a.category, "location": a.location, "title": a.title,
            "date": a.date, "author": a.author, "body": a.body, "tags": tags(a.tags),
            "images": img_refs, "pdfs": pdf_refs, "image": None, "imageName": None,
            "pdf": None, "pdfName": None, "order": -ts}
    items.insert(0, item)
    save(s, m, items)
    print(f'追加しました: {item["id"]} {a.title}（写真{len(img_refs)} PDF{len(pdf_refs)}）')


def cmd_edit(a):
    s, m, items = load()
    it = find(items, a.id)
    for f in ["title", "category", "location", "date", "author", "body"]:
        v = getattr(a, f)
        if v is not None:
            it[f] = v
    if a.tags is not None:
        it["tags"] = tags(a.tags)
    if a.remove_files:
        old = list(it.get("images") or []) + [p["ref"] for p in it.get("pdfs") or []]
        s = remove_assets(s, old)
        it["images"], it["pdfs"] = [], []
    if a.add_image or a.add_pdf:
        imgs, pdfs = it.get("images") or [], it.get("pdfs") or []
        if len(imgs) + len(a.add_image) > MAX_FILES or len(pdfs) + len(a.add_pdf) > MAX_FILES:
            sys.exit("写真・PDFはそれぞれ3つまでです")
        ts = it["id"].split("-")[-1]
        s, ir, pr = add_assets(s, ts, a.add_image, a.add_pdf, start=len(imgs) + len(pdfs))
        it["images"], it["pdfs"] = imgs + ir, pdfs + pr
    m = ITEMS_RE.search(s)
    save(s, m, items)
    print(f'修正しました: {it["id"]} {it["title"]}')


def cmd_delete(a):
    s, m, items = load()
    it = find(items, a.id)
    refs = list(it.get("images") or []) + [p["ref"] for p in it.get("pdfs") or []]
    if it.get("image"): refs.append(it["image"])
    if it.get("pdf"): refs.append(it["pdf"])
    items.remove(it)
    s = remove_assets(s, refs)
    m = ITEMS_RE.search(s)
    save(s, m, items)
    print(f'削除しました: {a.id} {it["title"]}')


def cmd_note(a):
    s = HTML.read_text(encoding="utf-8")
    d = time.strftime("%Y/%m/%d", time.localtime())
    marker = "<h4>最新の更新</h4>\n        <ul>\n"
    i = s.find(marker)
    if i < 0:
        sys.exit("更新履歴の欄が見つかりません")
    j = i + len(marker)
    s = s[:j] + f'          <li><span class="upd-date">{d}</span> {a.text}</li>\n' + s[j:]
    HTML.write_text(s, encoding="utf-8")
    print("更新履歴に追加しました")


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("list").set_defaults(f=cmd_list)
    ad = sp.add_parser("add"); ad.set_defaults(f=cmd_add)
    for f in ["title", "category", "location", "body"]:
        ad.add_argument("--" + f, required=True)
    ad.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    ad.add_argument("--author", default="佐藤正樹")
    ad.add_argument("--tags", default="")
    ad.add_argument("--image", action="append", default=[])
    ad.add_argument("--pdf", action="append", default=[])
    ed = sp.add_parser("edit"); ed.set_defaults(f=cmd_edit)
    ed.add_argument("id")
    for f in ["title", "category", "location", "date", "author", "body", "tags"]:
        ed.add_argument("--" + f)
    ed.add_argument("--add-image", action="append", default=[])
    ed.add_argument("--add-pdf", action="append", default=[])
    ed.add_argument("--remove-files", action="store_true", help="今の写真・PDFをすべて外す")
    de = sp.add_parser("delete"); de.set_defaults(f=cmd_delete); de.add_argument("id")
    no = sp.add_parser("note"); no.set_defaults(f=cmd_note); no.add_argument("text")
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
