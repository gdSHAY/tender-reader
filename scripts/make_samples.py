"""Fictional redacted procurement fixtures; contains no real identities."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.lib.utils import ImageReader
from reportlab.lib.pagesizes import A4
from tender.parser import render

ROOT = Path(__file__).resolve().parents[1]
pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))

PAGES = [
    ("一、项目概况与关键日期", [
        "项目名称：某市公共服务中心设备采购项目（虚构脱敏）",
        "项目编号：TEST-2026-001",
        "招标人：某公共服务中心（虚构单位）",
        "预算金额：人民币120万元",
        "最高限价：人民币110万元",
        "工期：合同签订后60日内完成交付。",
        "文件获取时间：2026年10月08日09:00至2026年10月12日17:00",
        "投标截止时间：2026年10月20日09:00",
        "开标时间：2026年10月20日09:30",
        "本样本不提供代理机构、项目地点、答疑及保证金截止时间。",
        "所有名称、编号、日期及金额均为虚构，仅用于软件验收。",
    ]),
    ("二、资格条件", [
        "1. 投标人须持有有效的营业执照，并具有独立承担民事责任的能力。",
        "2. 投标人须具有电子与智能化工程专业承包二级及以上资质。",
        "3. 本项目不接受联合体投标。",
        "4. 投标人未被列入失信被执行人名单，并提供相应查询截图。",
        "5. 投标人应提供依法缴纳税收和社会保障资金的证明材料。",
    ]),
    ("三、评分标准", []),
    ("四、否决投标条款", [
        "1. 投标文件未按要求签字或者盖章的，否决其投标。",
        "2. 投标报价超过最高限价的，投标无效。",
        "3. 投标人不满足资格条件的，不通过资格审查并否决其投标。",
        "4. 逾期送达的投标文件不予受理。",
    ]),
    ("五、补充通知（故意保留日期冲突）", [
        "投标截止时间：2026年10月22日09:00",
        "本页与第1页的投标截止时间存在冲突，用于验证“需核对”。",
        "软件不得自行判断哪一处日期有效，应保留两处原文及页码。",
        "本文件为虚构测试材料，不可用于实际投标。",
    ]),
]


def footer(c, number):
    c.setFont("STSong-Light", 9)
    c.setFillColorRGB(.42, .48, .44)
    c.drawString(45, 35, "虚构脱敏验收样本 / 非真实采购文件")
    c.drawRightString(A4[0]-45, 35, f"第 {number} 页")


def make():
    folder = ROOT / "samples"
    folder.mkdir(exist_ok=True)
    c = canvas.Canvas(str(folder / "fictional-tender.pdf"), pagesize=A4)
    c.setTitle("虚构脱敏招标验收样本")
    for number, (heading, lines) in enumerate(PAGES, 1):
        c.setFillColorRGB(.10, .29, .22)
        c.setFont("STSong-Light", 18)
        c.drawString(45, 790, heading)
        c.setFillColorRGB(.15, .18, .16)
        c.setFont("STSong-Light", 11)
        y = 745
        for line in lines:
            c.drawString(45, y, line)
            y -= 34
        if number == 3:
            table = [
                ["评分项", "分值", "评分规则"],
                ["价格分", "30分", "满足要求的最低报价为基准价，价格分满分30分。"],
                ["技术方案", "50分", "按方案完整性、可行性评分，最高得50分。"],
                ["同类业绩", "20分", "每提供一项有效业绩得5分，最高得20分。"],
            ]
            xs = [45, 140, 195, 550]
            top = 730
            for row, values in enumerate(table):
                for col, value in enumerate(values):
                    c.drawString(xs[col]+8, top-row*45-27, value)
            c.setStrokeColorRGB(.6, .68, .62)
            for x in xs:
                c.line(x, top, x, top-45*len(table))
            for row in range(len(table)+1):
                c.line(xs[0], top-row*45, xs[-1], top-row*45)
        footer(c, number)
        c.showPage()
    c.save()
    # Scan-like image-only PDF, with no hidden OCR text layer.
    image = render(folder / "fictional-tender.pdf", 2, scale=2)
    c = canvas.Canvas(str(folder / "fictional-scan.pdf"), pagesize=A4)
    c.setTitle("虚构扫描页验收样本")
    c.drawImage(ImageReader(image), 0, 0, width=A4[0], height=A4[1])
    c.save()
    print("Created samples/fictional-tender.pdf (5 pages), fictional-scan.pdf (1 image-only page)")


if __name__ == "__main__":
    make()
