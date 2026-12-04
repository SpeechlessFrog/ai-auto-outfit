# -*- coding: utf-8 -*-
"""Build the wardrobe review PDF: one page per item (photo + recognized fields).

Usage:  python scripts/build_review_pdf.py
Output: data/wardrobe_review.pdf
"""
import base64
import html
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "wardrobe.json")
PHOTOS = os.path.join(ROOT, "raw_photos")
OUT_PDF = os.path.join(ROOT, "data", "wardrobe_review.pdf")
CACHE = os.path.join(ROOT, ".tmp_preview", "pdf_img")

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

CAT_ORDER = {"外套": 0, "上衣": 1, "裤子": 2, "鞋子": 3, "配饰": 4}


def prepare_image(src_name):
    from PIL import Image, ImageOps

    os.makedirs(CACHE, exist_ok=True)
    base = os.path.splitext(src_name)[0]
    dst = os.path.join(CACHE, base + ".jpg")
    if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(os.path.join(PHOTOS, src_name)):
        return dst
    im = Image.open(os.path.join(PHOTOS, src_name))
    im = ImageOps.exif_transpose(im)
    im.thumbnail((1000, 1000), Image.LANCZOS)
    im.convert("RGB").save(dst, "JPEG", quality=82, optimize=True)
    return dst


def b64(path):
    with open(path, "rb") as f:
        return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()


CSS = """
@page { size: A4 portrait; margin: 0; }
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #1c1c1e; }
.page {
  width: 210mm; height: 297mm; padding: 13mm 15mm 10mm 15mm;
  page-break-after: always; position: relative; overflow: hidden;
  display: flex; flex-direction: column;
}
.page:last-child { page-break-after: auto; }

/* ---------- item page ---------- */
.head { display: flex; align-items: flex-end; justify-content: space-between;
        border-bottom: 2px solid #1c1c1e; padding-bottom: 3mm; }
.head .name { font-size: 21pt; font-weight: 700; letter-spacing: .3px; line-height: 1.15; }
.head .sub { font-size: 9pt; color: #8a8a8e; margin-top: 1.6mm; letter-spacing: .4px; }
.idchip { font-size: 9.5pt; font-weight: 700; letter-spacing: .6px;
          background: #1c1c1e; color: #fff; padding: 1.6mm 3.4mm; border-radius: 1.4mm;
          font-family: "Consolas", monospace; white-space: nowrap; }

.figure { margin-top: 5mm; height: 168mm; background: #f4f4f2; border-radius: 2mm;
          display: flex; align-items: center; justify-content: center; overflow: hidden; }
.figure img { max-width: 100%; max-height: 100%; object-fit: contain; }

.grid { margin-top: 5mm; border-top: 1px solid #e0e0de; }
.row { display: flex; border-bottom: 1px solid #e0e0de; }
.cell { flex: 1; display: flex; align-items: center; padding: 2.3mm 0; min-height: 10mm; }
.cell + .cell { border-left: 1px solid #e0e0de; padding-left: 4mm; }
.k { width: 20mm; flex: none; font-size: 8.6pt; color: #8a8a8e; letter-spacing: .5px; }
.v { font-size: 11pt; font-weight: 600; }
.v.mono { font-family: "Consolas", monospace; font-size: 10pt; font-weight: 500; }
.tags { display: flex; gap: 2mm; flex-wrap: wrap; }
.tag { font-size: 9pt; background: #f0f0ee; border-radius: 1mm; padding: 1mm 2.6mm; font-weight: 600; }
.bool-t { color: #c0392b; font-weight: 700; }
.bool-f { color: #9a9a9a; font-weight: 600; }
.temp { font-size: 12pt; font-weight: 700; letter-spacing: .5px; }
.temp small { font-size: 8.5pt; font-weight: 400; color: #8a8a8e; letter-spacing: 0; }

.foot { position: absolute; left: 15mm; right: 15mm; bottom: 7mm;
        display: flex; justify-content: space-between; font-size: 8pt; color: #b0b0ae;
        letter-spacing: .4px; }

/* ---------- cover ---------- */
.cover { justify-content: flex-start; }
.cover h1 { font-size: 34pt; font-weight: 800; letter-spacing: -1px; line-height: 1.1; }
.ver { display: inline-block; vertical-align: middle; font-size: 11pt; font-weight: 700;
       letter-spacing: 1px; background: #1c1c1e; color: #fff; padding: 1.6mm 3.6mm;
       border-radius: 1.4mm; margin-left: 3mm; transform: translateY(-4mm); }
.cover .lede { font-size: 11pt; color: #6b6b6f; margin-top: 4mm; line-height: 1.7; }
.stats { display: flex; gap: 4mm; margin-top: 12mm; }
.stat { flex: 1; border: 1px solid #dcdcda; border-radius: 2mm; padding: 5mm 4mm; }
.stat .n { font-size: 26pt; font-weight: 800; line-height: 1; }
.stat .l { font-size: 8.6pt; color: #8a8a8e; margin-top: 2.4mm; letter-spacing: .6px; }
.sec { margin-top: 11mm; }
.sec h2 { font-size: 11pt; font-weight: 700; letter-spacing: .8px;
          padding-bottom: 2mm; border-bottom: 1.5px solid #1c1c1e; }
.sec ul { list-style: none; margin-top: 3mm; }
.sec li { font-size: 9.4pt; line-height: 1.62; padding-left: 5mm; position: relative; margin-bottom: 1.6mm; }
.sec li:before { content: ""; position: absolute; left: 0; top: 2.3mm;
                 width: 1.6mm; height: 1.6mm; background: #1c1c1e; border-radius: 50%; }
.sec li .f { font-family: "Consolas", monospace; font-size: 8.8pt; color: #6b6b6f; }
.warn li:before { background: #d08a00; }
.fixes { columns: 2; column-gap: 7mm; margin-top: 3mm; }
.fixes li { font-size: 8.3pt; line-height: 1.5; margin-bottom: 1.4mm; break-inside: avoid;
            padding-left: 4mm; }
.fixes li:before { top: 1.9mm; width: 1.3mm; height: 1.3mm; }
.toc { margin-top: 3mm; font-size: 9pt; color: #6b6b6f; line-height: 1.9; }
"""


def esc(s):
    return html.escape(str(s))


def cell(k, v_html, mono=False, cls=""):
    return f'<div class="cell"><div class="k">{k}</div><div class="v {cls}">{v_html}</div></div>'


def item_page(it, page_no, total):
    img = b64(prepare_image(it["source_file"]))
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in it["style"])
    lo, hi = it["temp_range"]
    wf = '<span class="bool-t">是</span>' if it["windproof"] else '<span class="bool-f">否</span>'
    wp = '<span class="bool-t">是</span>' if it["waterproof"] else '<span class="bool-f">否</span>'

    rows = f"""
    <div class="row">
      {cell("类别", esc(it["category"]))}
      {cell("层级", esc(it["layer"]))}
    </div>
    <div class="row">
      {cell("主色调", esc(it["color"]))}
      {cell("版型", esc(it["fit"]))}
    </div>
    <div class="row">
      <div class="cell"><div class="k">风格</div><div class="v"><div class="tags">{tags}</div></div></div>
    </div>
    <div class="row">
      <div class="cell"><div class="k">适宜温度</div>
        <div class="v temp">{lo}℃ ~ {hi}℃ <small>&nbsp;（面料厚薄估算）</small></div></div>
    </div>
    <div class="row">
      {cell("防风", wf)}
      {cell("防水", wp)}
    </div>
    <div class="row">
      {cell("原始文件", esc(it["source_file"]), mono=True)}
    </div>
    """

    return f"""
<div class="page">
  <div class="head">
    <div>
      <div class="name">{esc(it["name"])}</div>
      <div class="sub">{esc(it["category"])} · {esc(it["layer"])} · {esc(it["color"])}</div>
    </div>
    <div class="idchip">{esc(it["id"])}</div>
  </div>
  <div class="figure"><img src="{img}" alt=""></div>
  <div class="grid">{rows}</div>
  <div class="foot"><span>wardrobe.json · 识别核对表</span><span>{page_no} / {total}</span></div>
</div>"""


def cover_page(items, report, total):
    from collections import Counter

    cats = Counter(i["category"] for i in items)
    cat_line = " · ".join(f"{k} {v}" for k, v in sorted(cats.items(), key=lambda x: CAT_ORDER.get(x[0], 9)))

    version = report.get("version", 1)
    badge = f'<span class="ver">第 {version} 版</span>' if version > 1 else ""

    fixes = report.get("corrections", [])
    fixes_html = "".join(
        f'<li><span class="f">{esc(c["id"])}</span> · <span class="f">{esc(c["file"])}</span> — {esc(c["change"])}</li>'
        for c in fixes
    )
    fix_sec = (
        f'<div class="sec"><h2>本版改了什么（{len(fixes)} 处）</h2><ul class="fixes">{fixes_html}</ul></div>'
        if fixes else ""
    )

    moves = report.get("id_changes", [])
    moves_html = "，".join(
        f'<span class="f">{esc(m["from"])}→{esc(m["to"])}</span>' for m in moves
    )
    move_sec = (
        f'<div class="sec"><h2>编号变更</h2><div class="toc">{moves_html}'
        f'<br>未变动的单品保留原编号，因此编号有断号，属正常。</div></div>'
        if moves else ""
    )

    skipped = "".join(
        f'<li><span class="f">{esc(s["file"])}</span> — {esc(s["reason"])}</li>' for s in report["skipped"]
    )
    dups = "".join(
        f'<li><span class="f">{esc(s["file"])}</span> — 与 <span class="f">{esc(s["same_as"])}</span> 判为同一件，已合并</li>'
        for s in report["duplicates"]
    )
    missing = "".join(f"<li>{esc(s)}</li>" for s in report["not_found"])

    return f"""
<div class="page cover">
  <h1>衣橱识别<br>核对表 {badge}</h1>
  <div class="lede">
    扫描 <b>raw_photos/</b> 下全部 {report["total_files"]} 张照片，逐张识别后写入 <b>data/wardrobe.json</b>。<br>
    每件单品一页：上方照片为原始素材，下方字段为识别结果。
  </div>

  <div class="stats">
    <div class="stat"><div class="n">{report["total_files"]}</div><div class="l">原始照片</div></div>
    <div class="stat"><div class="n">{len(items)}</div><div class="l">识别单品</div></div>
    <div class="stat"><div class="n">{len(report["skipped"]) + len(report["duplicates"])}</div><div class="l">未计入</div></div>
  </div>

  <div class="sec">
    <h2>分类构成</h2>
    <div class="toc">{esc(cat_line)}</div>
  </div>

  {fix_sec}
  {move_sec}

  <div class="sec">
    <h2>没认出来的 / 没归进去的</h2>
    <ul>{skipped}{dups}{missing}</ul>
  </div>

  <div class="foot"><span>wardrobe.json · 识别核对表</span><span>1 / {total}</span></div>
</div>"""


def main():
    with open(DATA, encoding="utf-8") as f:
        doc = json.load(f)

    items = sorted(doc["items"], key=lambda i: (CAT_ORDER.get(i["category"], 9), i["id"]))
    total = len(items) + 1

    pages = [cover_page(items, doc["scan_report"], total)]
    for n, it in enumerate(items, start=2):
        pages.append(item_page(it, n, total))

    html_doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>衣橱识别核对表</title><style>{CSS}</style></head><body>{''.join(pages)}</body></html>"""

    tmp_dir = tempfile.mkdtemp(prefix="wardrobe_")
    html_path = os.path.join(tmp_dir, "review.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)

    exe = EDGE if os.path.exists(EDGE) else CHROME
    if not os.path.exists(exe):
        sys.exit("No Edge/Chrome found for PDF printing.")

    os.makedirs(os.path.dirname(OUT_PDF), exist_ok=True)
    if os.path.exists(OUT_PDF):
        os.remove(OUT_PDF)

    cmd = [
        exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}", "--no-margins",
        "file:///" + html_path.replace("\\", "/"),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if not os.path.exists(OUT_PDF):
        print(r.stdout[-2000:], r.stderr[-2000:])
        sys.exit("PDF generation failed")

    size = os.path.getsize(OUT_PDF) / 1024 / 1024
    print(f"OK  {OUT_PDF}  ({size:.2f} MB, {total} pages)")


if __name__ == "__main__":
    main()
