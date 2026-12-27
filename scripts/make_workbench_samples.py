"""Build the fictional single-lot workbench fixtures. No real bid or bidder data."""
from pathlib import Path
from openpyxl import Workbook
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont

OUT=Path(__file__).resolve().parents[1]/"samples"/"workbench"

def document(name,title,lines):
    c=Canvas(str(OUT/name),pagesize=A4,invariant=1)
    c.setTitle(title)
    c.setFont("STSong-Light",18)
    c.drawString(50,780,title)
    c.setFont("STSong-Light",12)
    for i,line in enumerate(lines):
        c.drawString(50,725-i*32,line)
    c.drawString(50,48,"虚构演练标段，仅用于演示与软件验收。")
    c.save()

def boq(name,qty,offer=False):
    wb=Workbook()
    sheet=wb.active
    sheet.title="安装清单"
    sheet.append(["分部","项目编码","项目名称","项目特征","计量单位","工程量"]+(["综合单价","合价"] if offer else []))
    for section,code,item,spec,count,price in [
        ("一号楼","001","配电箱","落地式",2,1400),
        ("二号楼","001","配电箱","壁挂式",3,1200),
        ("室外安装","002","电缆桥架","热镀锌",qty,75)]:
        sheet.append([section,code,item,spec,"米" if code=="002" else "台",count]+([price,count*price] if offer else []))
    wb.save(OUT/name)

def general_samples():
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document("通用采购要求.pdf","虚构采购 / 校园网络运维服务",[
        "项目编号：FW-2026-013。最高限价：120000元。",
        "服务期限：365日历天。投标人须提供有效的营业执照。",
        "投标人须提交授权委托书。须提供类似项目业绩证明。",
        "评分标准：服务方案满分30分，项目经验满分20分。",
        "服务响应时间不超过2小时。"])
    document("通用商务响应.pdf","虚构采购 / 校园网络运维投标函",[
        "项目编号：FW-2026-013。投标报价：116000元。",
        "服务期限：365日历天。附件含营业执照及授权委托书。"])
    document("通用服务方案.pdf","虚构采购 / 运维服务方案",[
        "服务期限：365日历天。故障响应时间2小时。",
        "驻场人员按工作日巡检网络设备。"])
    document("通用澄清.pdf","虚构采购 / 服务范围澄清",[
        "服务范围补充网络设备年度巡检报告。其他服务要求按原文件。",
        "投标截止时间调整至2027年01月12日09时00分。"])
    for filename,is_offer in [("通用采购清单.xlsx",False),("通用分项报价.xlsx",True)]:
        wb=Workbook()
        ws=wb.active
        ws.title="服务分项"
        ws.append(["分部","项目编码","项目名称","单位","工程量"]+(["综合单价","合价"] if is_offer else []))
        for code,name,qty,price in [("S01","驻场服务",12,9000),("S02","季度巡检报告",4,2000)]:
            ws.append(["运维服务",code,name,"项",qty]+([price,qty*price] if is_offer else []))
        wb.save(OUT/filename)

if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document("招标要求.pdf","模拟安装工程 / 招标要求",["合同工期：180日历天。","投标人须提供有效的营业执照。","投标人须提交品牌型号承诺书。"])
    document("响应函.pdf","模拟安装工程 / 投标函",["承诺工期：195日历天。","附件：营业执照复印件见后附资料。"])
    document("响应函修订.pdf","模拟安装工程 / 修订投标函",["承诺工期：180日历天。","附件：营业执照复印件见后附资料。"])
    document("技术响应.pdf","模拟安装工程 / 技术标",["施工工期：180日历天。","主要施工工序详见计划表。"])
    document("补充通知.pdf","模拟安装工程 / 第一次补遗",["原工程量清单作废，以随附的新版清单为准。","投标截止时间调整至2026年12月28日09时00分。","其他条款保持原约定。"])
    boq("原清单.xlsx",228)
    boq("报价清单.xlsx",282,True)
    boq("新版清单.xlsx",260)
    general_samples()
